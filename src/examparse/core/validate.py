"""Full validation for extracted questions and documents."""

from typing import List, Dict, Any, Optional, Set
from dataclasses import dataclass
from enum import Enum
import re

from ..models.question import Question, QuestionKind, Quality
from ..models.document import DocumentResult
from ..models.adaptive import DifficultyScale, CalibrationStatus


class ValidationLevel(str, Enum):
    """Validation severity levels."""
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass
class ValidationIssue:
    """A validation issue found in the document."""
    level: ValidationLevel
    question_id: Optional[str]
    field: str
    message: str
    details: Optional[Dict[str, Any]] = None


class FullValidator:
    """Full validation for questions and documents with adaptive metadata."""
    
    def __init__(
        self,
        min_mcq_choices: int = 2,
        max_mcq_choices: int = 10,
        required_choice_labels: Optional[List[str]] = None,
        min_stem_length: int = 5,
        validate_adaptive: bool = True,
        skill_taxonomy: Optional[Dict[str, List[str]]] = None,
        difficulty_ranges: Optional[Dict[str, tuple]] = None,
    ):
        """Initialize validator.
        
        Args:
            min_mcq_choices: Minimum choices for MCQ
            max_mcq_choices: Maximum choices for MCQ
            required_choice_labels: Expected choice labels (e.g., ['A', 'B', 'C', 'D'])
            min_stem_length: Minimum stem text length
            validate_adaptive: Whether to validate adaptive metadata
            skill_taxonomy: Valid skill IDs organized by category
            difficulty_ranges: Valid ranges for difficulty scales
        """
        self.min_mcq_choices = min_mcq_choices
        self.max_mcq_choices = max_mcq_choices
        self.required_choice_labels = required_choice_labels
        self.min_stem_length = min_stem_length
        self.validate_adaptive = validate_adaptive
        self.skill_taxonomy = skill_taxonomy or {}
        
        # Default difficulty ranges
        self.difficulty_ranges = difficulty_ranges or {
            DifficultyScale.ZERO_TO_ONE: (0.0, 1.0),
            DifficultyScale.ONE_TO_FIVE: (1.0, 5.0),
        }
    
    def validate_document(self, document: DocumentResult) -> List[ValidationIssue]:
        """Validate entire document.
        
        Args:
            document: DocumentResult to validate
            
        Returns:
            List of validation issues
        """
        issues = []
        
        # Validate document structure
        if not document.questions:
            issues.append(ValidationIssue(
                level=ValidationLevel.WARNING,
                question_id=None,
                field="questions",
                message="No questions found in document"
            ))
        
        # Validate each question
        question_ids = set()
        for question in document.questions:
            # Check for duplicate IDs
            if question.id in question_ids:
                issues.append(ValidationIssue(
                    level=ValidationLevel.ERROR,
                    question_id=question.id,
                    field="id",
                    message=f"Duplicate question ID: {question.id}"
                ))
            question_ids.add(question.id)
            
            # Validate individual question
            question_issues = self.validate_question(question)
            issues.extend(question_issues)
        
        # Validate asset references
        asset_ids = {asset.id for asset in document.assets}
        for question in document.questions:
            for issue in self._validate_asset_refs(question, asset_ids):
                issues.append(issue)
        
        return issues
    
    def validate_question(self, question: Question) -> List[ValidationIssue]:
        """Validate a single question.
        
        Args:
            question: Question to validate
            
        Returns:
            List of validation issues
        """
        issues = []
        
        # Validate stem
        stem_text = self._get_stem_text(question)
        if len(stem_text) < self.min_stem_length:
            issues.append(ValidationIssue(
                level=ValidationLevel.WARNING,
                question_id=question.id,
                field="stem",
                message=f"Stem too short ({len(stem_text)} chars)",
                details={"min_length": self.min_stem_length}
            ))
            question.quality.add_flag("short_stem")
        
        # Validate MCQ choices
        if question.kind == QuestionKind.MCQ:
            if not question.choices:
                issues.append(ValidationIssue(
                    level=ValidationLevel.ERROR,
                    question_id=question.id,
                    field="choices",
                    message="MCQ has no choices",
                ))
                question.quality.add_flag("missing_choices")
                question.quality.needs_review = True
            else:
                # Check choice count
                choice_count = len(question.choices)
                if choice_count < self.min_mcq_choices:
                    issues.append(ValidationIssue(
                        level=ValidationLevel.WARNING,
                        question_id=question.id,
                        field="choices",
                        message=f"Too few choices ({choice_count} < {self.min_mcq_choices})",
                    ))
                    question.quality.add_flag("too_few_choices")
                elif choice_count > self.max_mcq_choices:
                    issues.append(ValidationIssue(
                        level=ValidationLevel.WARNING,
                        question_id=question.id,
                        field="choices",
                        message=f"Too many choices ({choice_count} > {self.max_mcq_choices})",
                    ))
                    question.quality.add_flag("too_many_choices")
                
                # Check choice labels
                labels = [c.label for c in question.choices]
                unique_labels = set(labels)
                if len(unique_labels) != len(labels):
                    issues.append(ValidationIssue(
                        level=ValidationLevel.ERROR,
                        question_id=question.id,
                        field="choices",
                        message="Duplicate choice labels",
                        details={"labels": labels}
                    ))
                    question.quality.add_flag("duplicate_choice_labels")
                    question.quality.needs_review = True
                
                # Check required labels
                if self.required_choice_labels:
                    missing_labels = set(self.required_choice_labels) - unique_labels
                    if missing_labels:
                        issues.append(ValidationIssue(
                            level=ValidationLevel.INFO,
                            question_id=question.id,
                            field="choices",
                            message=f"Missing expected choice labels: {missing_labels}",
                        ))
                
                # Check empty choices
                for choice in question.choices:
                    if not choice.content:
                        issues.append(ValidationIssue(
                            level=ValidationLevel.WARNING,
                            question_id=question.id,
                            field="choices",
                            message=f"Empty choice content for label {choice.label}",
                        ))
                        question.quality.add_flag("empty_choice")
        
        # Validate page range
        if question.page_range[0] > question.page_range[1]:
            issues.append(ValidationIssue(
                level=ValidationLevel.ERROR,
                question_id=question.id,
                field="page_range",
                message="Invalid page range (start > end)",
                details={"page_range": question.page_range}
            ))
            question.quality.needs_review = True
        
        # Validate adaptive metadata if enabled
        if self.validate_adaptive:
            adaptive_issues = self._validate_adaptive_metadata(question)
            issues.extend(adaptive_issues)
        
        # Update confidence based on issues
        if issues:
            error_count = sum(1 for i in issues if i.level == ValidationLevel.ERROR)
            warning_count = sum(1 for i in issues if i.level == ValidationLevel.WARNING)
            
            # Reduce confidence based on issues
            confidence_penalty = (error_count * 0.2) + (warning_count * 0.1)
            question.quality.source_confidence = max(
                0.1,  # Minimum confidence
                question.quality.source_confidence - confidence_penalty
            )
        
        return issues
    
    def _get_stem_text(self, question: Question) -> str:
        """Extract plain text from question stem."""
        text_parts = []
        for block in question.stem:
            if hasattr(block, 'md'):  # TextBlock
                text_parts.append(block.md)
            elif hasattr(block, 'latex'):  # MathBlock
                text_parts.append(f"[math: {block.latex}]")
        return " ".join(text_parts)
    
    def _validate_asset_refs(self, question: Question, 
                            asset_ids: set) -> List[ValidationIssue]:
        """Validate asset references in question."""
        issues = []
        
        # Check stem asset refs
        for block in question.stem:
            if hasattr(block, 'asset_id'):  # AssetRefBlock
                if block.asset_id not in asset_ids:
                    issues.append(ValidationIssue(
                        level=ValidationLevel.ERROR,
                        question_id=question.id,
                        field="stem",
                        message=f"Invalid asset reference: {block.asset_id}",
                    ))
                    question.quality.add_flag("invalid_asset_ref")
                    question.quality.needs_review = True
        
        # Check choice asset refs
        if question.choices:
            for choice in question.choices:
                for block in choice.content:
                    if hasattr(block, 'asset_id'):  # AssetRefBlock
                        if block.asset_id not in asset_ids:
                            issues.append(ValidationIssue(
                                level=ValidationLevel.ERROR,
                                question_id=question.id,
                                field="choices",
                                message=f"Invalid asset reference in choice {choice.label}: {block.asset_id}",
                            ))
                            question.quality.add_flag("invalid_asset_ref")
                            question.quality.needs_review = True
        
        return issues
    
    def _validate_adaptive_metadata(self, question: Question) -> List[ValidationIssue]:
        """Validate adaptive testing metadata."""
        issues = []
        
        # Validate skills
        if question.skills:
            for skill in question.skills:
                # Check skill ID format
                if not re.match(r'^[a-zA-Z0-9._-]+$', skill.id):
                    issues.append(ValidationIssue(
                        level=ValidationLevel.WARNING,
                        question_id=question.id,
                        field="skills",
                        message=f"Invalid skill ID format: {skill.id}",
                    ))
                
                # Check against taxonomy if provided
                if self.skill_taxonomy:
                    valid_skills = set()
                    for category, skills_list in self.skill_taxonomy.items():
                        valid_skills.update(skills_list)
                    
                    if skill.id not in valid_skills:
                        issues.append(ValidationIssue(
                            level=ValidationLevel.INFO,
                            question_id=question.id,
                            field="skills",
                            message=f"Unknown skill ID: {skill.id}",
                        ))
                
                # Check weight
                if not 0 <= skill.weight <= 1:
                    issues.append(ValidationIssue(
                        level=ValidationLevel.ERROR,
                        question_id=question.id,
                        field="skills",
                        message=f"Invalid skill weight: {skill.weight}",
                    ))
        
        # Validate difficulty
        if question.difficulty and question.difficulty.value is not None:
            scale = question.difficulty.scale
            value = question.difficulty.value
            
            if scale in self.difficulty_ranges:
                min_val, max_val = self.difficulty_ranges[scale]
                if not min_val <= value <= max_val:
                    issues.append(ValidationIssue(
                        level=ValidationLevel.ERROR,
                        question_id=question.id,
                        field="difficulty",
                        message=f"Difficulty {value} out of range for scale {scale}",
                        details={"expected_range": (min_val, max_val)}
                    ))
        
        # Validate IRT parameters
        if question.irt:
            # Check discrimination parameter
            if question.irt.a is not None and question.irt.a <= 0:
                issues.append(ValidationIssue(
                    level=ValidationLevel.WARNING,
                    question_id=question.id,
                    field="irt",
                    message="IRT discrimination parameter should be positive",
                ))
            
            # Check guessing parameter
            if question.irt.c is not None:
                if not 0 <= question.irt.c <= 1:
                    issues.append(ValidationIssue(
                        level=ValidationLevel.ERROR,
                        question_id=question.id,
                        field="irt",
                        message=f"IRT guessing parameter {question.irt.c} out of range [0,1]",
                    ))
        
        # Validate constraints
        if question.constraints:
            # Check exposure max
            if question.constraints.exposure_max is not None:
                if not 0 <= question.constraints.exposure_max <= 1:
                    issues.append(ValidationIssue(
                        level=ValidationLevel.ERROR,
                        question_id=question.id,
                        field="constraints",
                        message="Exposure max must be between 0 and 1",
                    ))
            
            # Check enemy items don't include self
            if question.id in question.constraints.enemy_item_ids:
                issues.append(ValidationIssue(
                    level=ValidationLevel.ERROR,
                    question_id=question.id,
                    field="constraints",
                    message="Question cannot be enemy with itself",
                ))
        
        # Validate calibration
        if question.calibration:
            # Check sample size consistency
            if question.calibration.status == CalibrationStatus.CALIBRATED:
                if question.calibration.sample_n < 30:
                    issues.append(ValidationIssue(
                        level=ValidationLevel.WARNING,
                        question_id=question.id,
                        field="calibration",
                        message=f"Low sample size ({question.calibration.sample_n}) for calibrated item",
                    ))
            elif question.calibration.status == CalibrationStatus.UNCALIBRATED:
                if question.calibration.sample_n > 0:
                    issues.append(ValidationIssue(
                        level=ValidationLevel.WARNING,
                        question_id=question.id,
                        field="calibration",
                        message="Uncalibrated item has sample responses",
                    ))
        
        return issues


def validate_document(
    document: DocumentResult,
    min_mcq_choices: int = 2,
    max_mcq_choices: int = 10,
    validate_adaptive: bool = True,
) -> List[ValidationIssue]:
    """Convenience function to validate a document.
    
    Args:
        document: DocumentResult to validate
        min_mcq_choices: Minimum choices for MCQ
        max_mcq_choices: Maximum choices for MCQ
        validate_adaptive: Whether to validate adaptive metadata
        
    Returns:
        List of validation issues
    """
    validator = FullValidator(
        min_mcq_choices=min_mcq_choices,
        max_mcq_choices=max_mcq_choices,
        validate_adaptive=validate_adaptive,
    )
    return validator.validate_document(document)


def validate_cross_document(
    documents: List[DocumentResult],
    check_duplicates: bool = True,
    check_enemy_items: bool = True,
) -> List[ValidationIssue]:
    """Validate across multiple documents.
    
    Args:
        documents: List of documents to validate
        check_duplicates: Check for duplicate question IDs
        check_enemy_items: Validate enemy item references
        
    Returns:
        List of validation issues
    """
    issues = []
    
    # Collect all question IDs
    all_question_ids = set()
    question_map = {}  # id -> (doc_idx, question)
    
    for doc_idx, document in enumerate(documents):
        for question in document.questions:
            if check_duplicates and question.id in all_question_ids:
                issues.append(ValidationIssue(
                    level=ValidationLevel.ERROR,
                    question_id=question.id,
                    field="id",
                    message=f"Duplicate question ID across documents",
                    details={"document": document.source.file}
                ))
            
            all_question_ids.add(question.id)
            question_map[question.id] = (doc_idx, question)
    
    # Validate enemy item references
    if check_enemy_items:
        for doc_idx, document in enumerate(documents):
            for question in document.questions:
                if question.constraints:
                    for enemy_id in question.constraints.enemy_item_ids:
                        if enemy_id not in all_question_ids:
                            issues.append(ValidationIssue(
                                level=ValidationLevel.WARNING,
                                question_id=question.id,
                                field="constraints.enemy_item_ids",
                                message=f"Enemy item {enemy_id} not found",
                                details={"document": document.source.file}
                            ))
                        elif enemy_id in question_map:
                            enemy_doc_idx, enemy_question = question_map[enemy_id]
                            # Check if enemy relationship is mutual
                            if (enemy_question.constraints and 
                                question.id not in enemy_question.constraints.enemy_item_ids):
                                issues.append(ValidationIssue(
                                    level=ValidationLevel.INFO,
                                    question_id=question.id,
                                    field="constraints.enemy_item_ids",
                                    message=f"One-way enemy relationship with {enemy_id}",
                                ))
    
    return issues