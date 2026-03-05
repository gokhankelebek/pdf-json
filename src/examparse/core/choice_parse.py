"""Multiple choice option parser for exam questions."""

import re
from typing import List, Dict, Tuple, Optional, Set
from dataclasses import dataclass
from enum import Enum

from ..models.elements import Element, ElementType, TextElement, ImageElement, TableElement, MathElement
from ..models.question import Choice, ContentBlockUnion, TextBlock, MathBlock, AssetRefBlock


class ChoicePattern(Enum):
    """Common choice label patterns."""
    UPPER_PAREN = r'^([A-Z])\)\s*'          # "A) "
    LOWER_PAREN = r'^([a-z])\)\s*'          # "a) "
    UPPER_DOT = r'^([A-Z])\.\s*'            # "A. "
    LOWER_DOT = r'^([a-z])\.\s*'            # "a. "
    PAREN_UPPER = r'^\(([A-Z])\)\s*'        # "(A) "
    PAREN_LOWER = r'^\(([a-z])\)\s*'        # "(a) "
    ROMAN_UPPER = r'^(I{1,3}|IV|V|VI{1,3}|IX|X)\.\s*'  # "I. ", "II. ", etc.
    ROMAN_LOWER = r'^(i{1,3}|iv|v|vi{1,3}|ix|x)\.\s*'  # "i. ", "ii. ", etc.
    NUMBER_PAREN = r'^(\d+)\)\s*'           # "1) "
    NUMBER_DOT = r'^(\d+)\.\s*'             # "1. "


@dataclass
class ChoiceCandidate:
    """A detected choice candidate."""
    label: str
    pattern: ChoicePattern
    element_idx: int
    start_pos: int  # Position in text where choice content starts
    confidence: float = 1.0


@dataclass
class ChoiceLayout:
    """Detected choice layout information."""
    is_two_column: bool = False
    column_boundary: Optional[float] = None  # X coordinate dividing columns
    choices_per_column: Optional[Dict[int, List[str]]] = None  # Column -> choice labels


class ChoiceParser:
    """Parse multiple choice options from question elements."""
    
    def __init__(
        self,
        patterns: Optional[List[ChoicePattern]] = None,
        min_choices: int = 2,
        max_choices: int = 10,
        two_column_threshold: float = 0.4,  # Min horizontal overlap for two-column
        multiline_indent: float = 20.0,     # Min indent for continuation lines
    ):
        """Initialize choice parser.
        
        Args:
            patterns: List of patterns to use (defaults to common MCQ patterns)
            min_choices: Minimum valid choices for MCQ
            max_choices: Maximum valid choices for MCQ
            two_column_threshold: Threshold for detecting two-column layout
            multiline_indent: Minimum indent for multiline choice continuation
        """
        # Default to common MCQ patterns
        default_patterns = [
            ChoicePattern.UPPER_PAREN,
            ChoicePattern.PAREN_UPPER,
            ChoicePattern.UPPER_DOT,
            ChoicePattern.LOWER_PAREN,
            ChoicePattern.PAREN_LOWER,
        ]
        self.patterns = patterns or default_patterns
        self.min_choices = min_choices
        self.max_choices = max_choices
        self.two_column_threshold = two_column_threshold
        self.multiline_indent = multiline_indent
        
        # Compile regex patterns
        self.compiled_patterns = {
            pattern: re.compile(pattern.value)
            for pattern in self.patterns
        }
        
        # Expected sequences for validation
        self.expected_sequences = {
            'upper': list('ABCDEFGHIJ'),
            'lower': list('abcdefghij'),
            'roman_upper': ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X'],
            'roman_lower': ['i', 'ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x'],
            'number': [str(i) for i in range(1, 11)],
        }
    
    def parse_choices(self, elements: List[Element], 
                     start_idx: int, end_idx: int) -> Tuple[List[Choice], bool]:
        """Parse choices from a range of elements.
        
        Args:
            elements: List of all elements
            start_idx: Start index of question
            end_idx: End index of question
            
        Returns:
            Tuple of (choices list, is_mcq boolean)
        """
        # Extract question elements
        question_elements = elements[start_idx:end_idx + 1]
        if not question_elements:
            return [], False
        
        # Find choice candidates
        candidates = self._find_choice_candidates(question_elements, start_idx)
        if len(candidates) < self.min_choices:
            return [], False
        
        # Detect layout (single vs two-column)
        layout = self._detect_layout(candidates, question_elements)
        
        # Group candidates into choices
        choices = self._group_into_choices(
            candidates, question_elements, elements, start_idx, layout
        )
        
        # Validate choice sequence
        if not self._validate_sequence(choices):
            return [], False
        
        # Check choice count
        is_mcq = self.min_choices <= len(choices) <= self.max_choices
        
        return choices, is_mcq
    
    def _find_choice_candidates(self, elements: List[Element], 
                               base_idx: int) -> List[ChoiceCandidate]:
        """Find potential choice labels in elements."""
        candidates = []
        
        for i, element in enumerate(elements):
            if not isinstance(element, TextElement):
                continue
            
            text = element.text
            if not text:
                continue
            
            # Try each pattern
            for pattern_enum, pattern in self.compiled_patterns.items():
                match = pattern.match(text)
                if match:
                    label = match.group(1)
                    start_pos = match.end()
                    
                    candidate = ChoiceCandidate(
                        label=label,
                        pattern=pattern_enum,
                        element_idx=base_idx + i,
                        start_pos=start_pos,
                        confidence=0.9
                    )
                    candidates.append(candidate)
                    break  # Only match first pattern
        
        return candidates
    
    def _detect_layout(self, candidates: List[ChoiceCandidate], 
                      elements: List[Element]) -> ChoiceLayout:
        """Detect if choices are in two-column layout."""
        if len(candidates) < 4:  # Need at least 4 choices for two columns
            return ChoiceLayout(is_two_column=False)
        
        # Get X coordinates of choice labels
        x_coords = []
        for candidate in candidates:
            elem_idx = candidate.element_idx - candidates[0].element_idx
            if 0 <= elem_idx < len(elements):
                elem = elements[elem_idx]
                if elem.bbox:
                    x_coords.append(elem.bbox.x0)
        
        if len(x_coords) < 4:
            return ChoiceLayout(is_two_column=False)
        
        # Check if there's a clear division in X coordinates
        x_sorted = sorted(x_coords)
        mid_idx = len(x_sorted) // 2
        
        left_max = x_sorted[mid_idx - 1]
        right_min = x_sorted[mid_idx]
        
        # Check if there's a clear gap
        gap = right_min - left_max
        avg_width = (x_sorted[-1] - x_sorted[0]) / len(x_sorted)
        
        if gap > avg_width * self.two_column_threshold:
            # Two-column layout detected
            boundary = (left_max + right_min) / 2
            
            # Assign choices to columns
            choices_per_column = {0: [], 1: []}
            for candidate in candidates:
                elem_idx = candidate.element_idx - candidates[0].element_idx
                if 0 <= elem_idx < len(elements):
                    elem = elements[elem_idx]
                    if elem.bbox:
                        column = 0 if elem.bbox.x0 < boundary else 1
                        choices_per_column[column].append(candidate.label)
            
            return ChoiceLayout(
                is_two_column=True,
                column_boundary=boundary,
                choices_per_column=choices_per_column
            )
        
        return ChoiceLayout(is_two_column=False)
    
    def _group_into_choices(
        self, 
        candidates: List[ChoiceCandidate],
        question_elements: List[Element],
        all_elements: List[Element],
        base_idx: int,
        layout: ChoiceLayout
    ) -> List[Choice]:
        """Group elements into complete choices with multiline handling."""
        choices = []
        
        # Sort candidates by position (respecting layout)
        if layout.is_two_column:
            # Sort by column first, then by position
            sorted_candidates = sorted(
                candidates,
                key=lambda c: (
                    self._get_column_for_candidate(c, question_elements, layout),
                    c.element_idx
                )
            )
        else:
            # Simple position sort
            sorted_candidates = sorted(candidates, key=lambda c: c.element_idx)
        
        # Process each candidate
        for i, candidate in enumerate(sorted_candidates):
            # Find content range for this choice
            content_start_idx = candidate.element_idx
            
            # Find end of this choice
            if i + 1 < len(sorted_candidates):
                content_end_idx = sorted_candidates[i + 1].element_idx - 1
            else:
                # Last choice - extends to end of question
                content_end_idx = base_idx + len(question_elements) - 1
            
            # Extract content blocks
            content_blocks = self._extract_choice_content(
                all_elements,
                candidate,
                content_start_idx,
                content_end_idx,
                layout
            )
            
            if content_blocks:  # Only add if has content
                choice = Choice(
                    label=candidate.label,
                    content=content_blocks
                )
                choices.append(choice)
        
        return choices
    
    def _extract_choice_content(
        self,
        elements: List[Element],
        candidate: ChoiceCandidate,
        start_idx: int,
        end_idx: int,
        layout: ChoiceLayout
    ) -> List[ContentBlockUnion]:
        """Extract content blocks for a choice."""
        content_blocks = []
        
        # Get first element with choice label
        first_elem = elements[start_idx]
        if isinstance(first_elem, TextElement):
            # Extract text after choice label
            remaining_text = first_elem.text[candidate.start_pos:].strip()
            if remaining_text:
                content_blocks.append(TextBlock(type="text", md=remaining_text))
        
        # Process subsequent elements
        choice_column = self._get_column_for_element(first_elem, layout) if layout.is_two_column else None
        
        for idx in range(start_idx + 1, end_idx + 1):
            if idx >= len(elements):
                break
                
            elem = elements[idx]
            
            # Check if element belongs to this choice (column check for two-column)
            if layout.is_two_column:
                elem_column = self._get_column_for_element(elem, layout)
                if elem_column != choice_column:
                    continue
            
            # Check if element is indented (continuation of choice)
            if elem.bbox and first_elem.bbox:
                if elem.bbox.x0 < first_elem.bbox.x0 + self.multiline_indent:
                    # Not indented enough - might be new content
                    if isinstance(elem, TextElement) and elem.text.strip():
                        # Check if it's a new choice label
                        is_new_choice = False
                        for pattern in self.compiled_patterns.values():
                            if pattern.match(elem.text):
                                is_new_choice = True
                                break
                        if is_new_choice:
                            break
            
            # Add element content to choice
            content_block = self._element_to_content_block(elem)
            if content_block:
                content_blocks.append(content_block)
        
        return content_blocks
    
    def _element_to_content_block(self, element: Element) -> Optional[ContentBlockUnion]:
        """Convert an element to a content block."""
        if isinstance(element, TextElement):
            text = element.text.strip()
            if text:
                return TextBlock(type="text", md=text)
        elif isinstance(element, MathElement):
            return MathBlock(
                type="math",
                latex=element.latex,
                display=element.display
            )
        elif isinstance(element, ImageElement):
            return AssetRefBlock(
                type="asset_ref",
                asset_id=element.asset_id
            )
        elif isinstance(element, TableElement):
            return AssetRefBlock(
                type="asset_ref",
                asset_id=element.asset_id
            )
        
        return None
    
    def _validate_sequence(self, choices: List[Choice]) -> bool:
        """Validate that choice labels follow expected sequence."""
        if not choices:
            return False
        
        labels = [c.label for c in choices]
        
        # Determine sequence type from first label
        first_label = labels[0]
        
        if first_label in self.expected_sequences['upper']:
            expected = self.expected_sequences['upper']
        elif first_label in self.expected_sequences['lower']:
            expected = self.expected_sequences['lower']
        elif first_label in self.expected_sequences['roman_upper']:
            expected = self.expected_sequences['roman_upper']
        elif first_label in self.expected_sequences['roman_lower']:
            expected = self.expected_sequences['roman_lower']
        elif first_label.isdigit():
            expected = self.expected_sequences['number']
        else:
            return False  # Unknown sequence type
        
        # Check if labels match expected sequence
        try:
            start_idx = expected.index(first_label)
            for i, label in enumerate(labels):
                if start_idx + i >= len(expected):
                    return False
                if label != expected[start_idx + i]:
                    return False
            return True
        except ValueError:
            return False
    
    def _get_column_for_candidate(
        self, 
        candidate: ChoiceCandidate,
        elements: List[Element],
        layout: ChoiceLayout
    ) -> int:
        """Get column index for a candidate in two-column layout."""
        if not layout.is_two_column:
            return 0
        
        elem_idx = candidate.element_idx - min(c.element_idx for c in [candidate])
        if 0 <= elem_idx < len(elements):
            elem = elements[elem_idx]
            return self._get_column_for_element(elem, layout)
        return 0
    
    def _get_column_for_element(self, element: Element, layout: ChoiceLayout) -> int:
        """Get column index for an element in two-column layout."""
        if not layout.is_two_column or not element.bbox or not layout.column_boundary:
            return 0
        
        return 0 if element.bbox.x0 < layout.column_boundary else 1


def parse_choices(
    elements: List[Element],
    start_idx: int,
    end_idx: int,
    patterns: Optional[List[ChoicePattern]] = None
) -> Tuple[List[Choice], bool]:
    """Convenience function to parse choices.
    
    Args:
        elements: List of all elements
        start_idx: Start index of question
        end_idx: End index of question
        patterns: Optional list of patterns to use
        
    Returns:
        Tuple of (choices list, is_mcq boolean)
    """
    parser = ChoiceParser(patterns=patterns)
    return parser.parse_choices(elements, start_idx, end_idx)