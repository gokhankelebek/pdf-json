"""Asset attachment logic for associating figures/tables with questions."""

import re
from typing import List, Dict, Tuple, Optional, Set
from dataclasses import dataclass
import statistics

from ..models.elements import Element, ElementType, TextElement, ImageElement, TableElement
from ..models.question import Question, AssetRefBlock, TextBlock
from ..core.question_detect import QuestionSpan


@dataclass
class AssetAttachment:
    """Represents an asset attachment to a question."""
    asset_element: Element
    question_idx: int
    score: float
    reason: str


class AssetAttacher:
    """Attach assets (images/tables) to questions based on proximity and context."""
    
    def __init__(
        self,
        proximity_weight: float = 0.4,
        caption_weight: float = 0.3,
        between_weight: float = 0.2,
        reference_weight: float = 0.1,
        max_distance: float = 200.0,  # Max distance in points
        caption_patterns: Optional[List[str]] = None,
    ):
        """Initialize asset attacher.
        
        Args:
            proximity_weight: Weight for proximity scoring
            caption_weight: Weight for caption matching
            between_weight: Weight for "between questions" rule
            reference_weight: Weight for text references
            max_distance: Maximum distance to consider
            caption_patterns: Patterns to identify captions
        """
        self.proximity_weight = proximity_weight
        self.caption_weight = caption_weight
        self.between_weight = between_weight
        self.reference_weight = reference_weight
        self.max_distance = max_distance
        
        # Default caption patterns
        default_patterns = [
            r'Figure\s*\d+',
            r'Fig\.\s*\d+',
            r'Table\s*\d+',
            r'Diagram\s*\d*',
            r'Chart\s*\d*',
            r'Graph\s*\d*',
            r'Image\s*\d*',
            r'Exhibit\s*[A-Z\d]+',
        ]
        self.caption_patterns = caption_patterns or default_patterns
        
        # Compile patterns
        self.compiled_patterns = [
            re.compile(pattern, re.IGNORECASE) 
            for pattern in self.caption_patterns
        ]
    
    def attach_assets(
        self,
        elements: List[Element],
        question_spans: List[QuestionSpan],
        questions: List[Question]
    ) -> List[Question]:
        """Attach assets to questions.
        
        Args:
            elements: All elements in reading order
            question_spans: Detected question spans
            questions: Question objects to update
            
        Returns:
            Updated questions with asset references
        """
        if not questions or not elements:
            return questions
        
        # Find all asset elements
        asset_elements = self._find_asset_elements(elements)
        if not asset_elements:
            return questions
        
        # Score each asset-question pair
        attachments = self._score_attachments(
            asset_elements, elements, question_spans, questions
        )
        
        # Assign assets to questions
        assigned_assets = set()
        
        for attachment in attachments:
            if attachment.asset_element in assigned_assets:
                continue  # Already assigned
            
            question = questions[attachment.question_idx]
            asset_elem = attachment.asset_element
            
            # Create asset reference block
            asset_ref = AssetRefBlock(
                type="asset_ref",
                asset_id=asset_elem.asset_id
            )
            
            # Insert asset reference in appropriate position
            self._insert_asset_ref(question, asset_ref, asset_elem, elements)
            
            assigned_assets.add(asset_elem)
            
            # Update question metadata
            if "attached_assets" not in question.meta:
                question.meta["attached_assets"] = []
            question.meta["attached_assets"].append({
                "asset_id": asset_elem.asset_id,
                "score": attachment.score,
                "reason": attachment.reason
            })
        
        # Flag unattached assets
        unattached = set(asset_elements) - assigned_assets
        if unattached:
            print(f"Warning: {len(unattached)} assets could not be attached to questions")
        
        return questions
    
    def _find_asset_elements(self, elements: List[Element]) -> List[Element]:
        """Find all asset elements (images and tables)."""
        return [
            elem for elem in elements
            if isinstance(elem, (ImageElement, TableElement))
        ]
    
    def _score_attachments(
        self,
        asset_elements: List[Element],
        all_elements: List[Element],
        question_spans: List[QuestionSpan],
        questions: List[Question]
    ) -> List[AssetAttachment]:
        """Score all possible asset-question attachments."""
        attachments = []
        
        for asset_elem in asset_elements:
            best_attachment = None
            best_score = 0.0
            
            for q_idx, (span, question) in enumerate(zip(question_spans, questions)):
                score, reason = self._score_single_attachment(
                    asset_elem, span, question, all_elements
                )
                
                if score > best_score:
                    best_score = score
                    best_attachment = AssetAttachment(
                        asset_element=asset_elem,
                        question_idx=q_idx,
                        score=score,
                        reason=reason
                    )
            
            if best_attachment and best_score > 0.3:  # Minimum threshold
                attachments.append(best_attachment)
        
        # Sort by score (highest first)
        attachments.sort(key=lambda a: a.score, reverse=True)
        
        return attachments
    
    def _score_single_attachment(
        self,
        asset_elem: Element,
        question_span: QuestionSpan,
        question: Question,
        all_elements: List[Element]
    ) -> Tuple[float, str]:
        """Score a single asset-question attachment.
        
        Returns:
            (score, reason) tuple
        """
        scores = {}
        reasons = []
        
        # 1. Proximity scoring
        if asset_elem.bbox and asset_elem.page in question.pages:
            # Find closest question element
            min_distance = float('inf')
            for idx in range(question_span.start_idx, question_span.end_idx + 1):
                if idx < len(all_elements):
                    elem = all_elements[idx]
                    if elem.bbox and elem.page == asset_elem.page:
                        distance = asset_elem.bbox.distance_to(elem.bbox)
                        min_distance = min(min_distance, distance)
            
            if min_distance < self.max_distance:
                proximity_score = 1.0 - (min_distance / self.max_distance)
                scores['proximity'] = proximity_score * self.proximity_weight
                reasons.append(f"proximity: {min_distance:.1f}pts")
        
        # 2. Caption matching
        caption_score = self._score_caption_match(asset_elem, all_elements)
        if caption_score > 0:
            scores['caption'] = caption_score * self.caption_weight
            reasons.append("has caption")
        
        # 3. Between questions rule
        if self._is_between_questions(asset_elem, question_span, all_elements):
            scores['between'] = self.between_weight
            reasons.append("between question bounds")
        
        # 4. Text reference detection
        ref_score = self._score_text_reference(asset_elem, question, all_elements)
        if ref_score > 0:
            scores['reference'] = ref_score * self.reference_weight
            reasons.append("text reference")
        
        total_score = sum(scores.values())
        reason = "; ".join(reasons) if reasons else "no clear association"
        
        return total_score, reason
    
    def _score_caption_match(self, asset_elem: Element, all_elements: List[Element]) -> float:
        """Score based on caption detection near asset."""
        if not asset_elem.bbox:
            return 0.0
        
        # Look for captions near the asset
        caption_distance = 50.0  # Points
        
        for elem in all_elements:
            if not isinstance(elem, TextElement) or not elem.bbox:
                continue
            
            # Check if element is near asset
            if elem.page == asset_elem.page:
                distance = asset_elem.bbox.distance_to(elem.bbox)
                if distance < caption_distance:
                    # Check if text matches caption patterns
                    text = elem.text.strip()
                    for pattern in self.compiled_patterns:
                        if pattern.search(text):
                            # Closer captions score higher
                            return 1.0 - (distance / caption_distance)
        
        return 0.0
    
    def _is_between_questions(
        self,
        asset_elem: Element,
        question_span: QuestionSpan,
        all_elements: List[Element]
    ) -> bool:
        """Check if asset is between question start and end."""
        # Find asset position in elements list
        asset_idx = None
        for i, elem in enumerate(all_elements):
            if elem is asset_elem:
                asset_idx = i
                break
        
        if asset_idx is None:
            return False
        
        # Check if within span
        return question_span.start_idx <= asset_idx <= question_span.end_idx
    
    def _score_text_reference(
        self,
        asset_elem: Element,
        question: Question,
        all_elements: List[Element]
    ) -> float:
        """Score based on text references to the asset."""
        # Look for references like "see Figure 1", "as shown in Table 2"
        reference_patterns = [
            r'see\s+Figure\s*\d+',
            r'shown\s+in\s+Figure\s*\d+',
            r'refer\s+to\s+Table\s*\d+',
            r'in\s+the\s+diagram',
            r'the\s+graph\s+shows',
            r'from\s+the\s+table',
        ]
        
        # Check question stem text
        stem_text = " ".join(
            block.md for block in question.stem 
            if hasattr(block, 'md')
        )
        
        for pattern in reference_patterns:
            if re.search(pattern, stem_text, re.IGNORECASE):
                return 1.0
        
        return 0.0
    
    def _insert_asset_ref(
        self,
        question: Question,
        asset_ref: AssetRefBlock,
        asset_elem: Element,
        all_elements: List[Element]
    ) -> None:
        """Insert asset reference at appropriate position in question stem."""
        # For now, append at the end of stem
        # TODO: Smarter insertion based on context
        question.stem.append(asset_ref)


def attach_assets_to_questions(
    elements: List[Element],
    question_spans: List[QuestionSpan],
    questions: List[Question],
    proximity_weight: float = 0.4,
    caption_weight: float = 0.3,
) -> List[Question]:
    """Convenience function to attach assets to questions.
    
    Args:
        elements: All elements in reading order
        question_spans: Detected question spans
        questions: Question objects to update
        proximity_weight: Weight for proximity scoring
        caption_weight: Weight for caption matching
        
    Returns:
        Updated questions with asset references
    """
    attacher = AssetAttacher(
        proximity_weight=proximity_weight,
        caption_weight=caption_weight,
    )
    return attacher.attach_assets(elements, question_spans, questions)