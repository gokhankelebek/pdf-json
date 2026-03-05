"""Question boundary detection for exam PDFs."""

import re
from typing import List, Tuple, Optional, Dict, Any
from dataclasses import dataclass
from enum import Enum

from ..models.elements import Element, ElementType, TextElement


class QuestionPattern(Enum):
    """Common question numbering patterns."""
    DIGIT_DOT = r'^\s*(\d+)\s*\.\s+'          # "1. "
    DIGIT_PAREN = r'^\s*(\d+)\s*\)\s+'        # "1) "
    PAREN_DIGIT = r'^\s*\((\d+)\)\s*'         # "(1)"
    QUESTION_NUM = r'^Question\s+(\d+)\s*:?\s*'  # "Question 1:"
    ITEM_NUM = r'^Item\s+(\d+)\s*:?\s*'       # "Item 1:"
    NUMBER_ONLY = r'^\s*(\d+)\s*$'            # Just "1" on its own line
    

@dataclass
class QuestionSpan:
    """Represents a detected question's span in the element list."""
    start_idx: int          # Index of first element
    end_idx: int           # Index of last element (inclusive)
    page_range: Tuple[int, int]  # (start_page, end_page)
    question_num: Optional[int] = None  # Detected question number
    confidence: float = 1.0  # Detection confidence
    pattern_used: Optional[str] = None  # Which pattern matched
    

@dataclass
class SectionHeader:
    """Represents a detected section header."""
    element_idx: int
    text: str
    header_type: str  # "directions", "stimulus", "section", etc.
    page: int


class QuestionDetector:
    """Detect question boundaries in ordered elements."""
    
    def __init__(
        self,
        patterns: Optional[List[QuestionPattern]] = None,
        min_spacing_factor: float = 1.5,  # Min spacing before question vs normal
        font_size_increase: float = 1.1,   # Min font size increase for headers
        max_question_gap: int = 100,       # Max elements between questions
        continuation_threshold: int = 5,    # Elements at page top to check for continuation
    ):
        """Initialize question detector.
        
        Args:
            patterns: List of patterns to use (defaults to all)
            min_spacing_factor: Minimum spacing factor for question starts
            font_size_increase: Minimum font size increase for headers
            max_question_gap: Maximum elements between questions
            continuation_threshold: Number of elements to check for continuation
        """
        self.patterns = patterns or list(QuestionPattern)
        self.min_spacing_factor = min_spacing_factor
        self.font_size_increase = font_size_increase
        self.max_question_gap = max_question_gap
        self.continuation_threshold = continuation_threshold
        
        # Compile regex patterns
        self.compiled_patterns = {
            pattern: re.compile(pattern.value, re.IGNORECASE)
            for pattern in self.patterns
        }
        
        # Section header patterns
        self.section_patterns = {
            "directions": re.compile(r'^\s*Directions?\s*:?\s*', re.IGNORECASE),
            "stimulus": re.compile(r'Questions?\s+(\d+)\s*[-–—]\s*(\d+)\s+refer', re.IGNORECASE),
            "passage": re.compile(r'^\s*Passage\s+\d*\s*:?\s*', re.IGNORECASE),
            "section": re.compile(r'^\s*Section\s+[IVX\d]+\s*:?\s*', re.IGNORECASE),
            "part": re.compile(r'^\s*Part\s+[A-Z\d]+\s*:?\s*', re.IGNORECASE),
        }
    
    def detect_questions(self, elements: List[Element]) -> List[QuestionSpan]:
        """Detect question boundaries in ordered elements.
        
        Args:
            elements: List of elements in reading order
            
        Returns:
            List of QuestionSpan objects
        """
        if not elements:
            return []
        
        # First pass: find section headers and question starts
        section_headers = self._find_section_headers(elements)
        question_starts = self._find_question_starts(elements)
        
        # Second pass: determine question boundaries
        question_spans = self._determine_boundaries(
            elements, question_starts, section_headers
        )
        
        # Third pass: handle page-break continuations
        question_spans = self._handle_continuations(question_spans, elements)
        
        return question_spans
    
    def _find_section_headers(self, elements: List[Element]) -> List[SectionHeader]:
        """Find section headers in elements."""
        headers = []
        
        for i, element in enumerate(elements):
            if not isinstance(element, TextElement):
                continue
                
            text = element.text.strip()
            if not text:
                continue
            
            # Check each section pattern
            for header_type, pattern in self.section_patterns.items():
                if pattern.match(text):
                    header = SectionHeader(
                        element_idx=i,
                        text=text,
                        header_type=header_type,
                        page=element.page
                    )
                    headers.append(header)
                    break
        
        return headers
    
    def _find_question_starts(self, elements: List[Element]) -> List[Tuple[int, QuestionPattern, int]]:
        """Find potential question start positions.
        
        Returns:
            List of (element_index, pattern, question_number)
        """
        question_starts = []
        prev_element = None
        prev_spacing = None
        
        for i, element in enumerate(elements):
            if not isinstance(element, TextElement):
                continue
            
            text = element.text.strip()
            if not text:
                continue
            
            # Check regex patterns
            for pattern_enum, pattern in self.compiled_patterns.items():
                match = pattern.match(text)
                if match:
                    try:
                        question_num = int(match.group(1))
                        
                        # Verify this is likely a question start using heuristics
                        if self._verify_question_start(
                            element, prev_element, prev_spacing, i, elements
                        ):
                            question_starts.append((i, pattern_enum, question_num))
                            break
                    except (ValueError, IndexError):
                        continue
            
            # Update previous element tracking
            if element.bbox and prev_element and prev_element.bbox:
                prev_spacing = element.bbox.y0 - prev_element.bbox.y1
            prev_element = element
        
        return question_starts
    
    def _verify_question_start(
        self, 
        element: TextElement,
        prev_element: Optional[Element],
        prev_spacing: Optional[float],
        idx: int,
        all_elements: List[Element]
    ) -> bool:
        """Verify if element is likely a question start using heuristics."""
        confidence_score = 0.0
        
        # Check 1: Font characteristics
        if element.font_info:
            # Bold text is more likely to be a question number
            if element.is_likely_header:
                confidence_score += 0.3
            
            # Check font size vs surrounding text
            if idx > 0 and idx < len(all_elements) - 1:
                prev_size = self._get_font_size(all_elements[idx - 1])
                next_size = self._get_font_size(all_elements[idx + 1])
                if prev_size and element.font_info.size:
                    if element.font_info.size >= prev_size * self.font_size_increase:
                        confidence_score += 0.2
        
        # Check 2: Spacing before element
        if prev_spacing is not None and prev_element and prev_element.bbox:
            # Calculate average spacing
            avg_spacing = self._calculate_avg_spacing(all_elements, idx)
            if avg_spacing > 0 and prev_spacing > avg_spacing * self.min_spacing_factor:
                confidence_score += 0.3
        
        # Check 3: Short text (question numbers are usually short)
        if len(element.text.strip()) < 10:
            confidence_score += 0.1
        
        # Check 4: Not inside a sentence
        if idx > 0:
            prev_text = self._get_text(all_elements[idx - 1])
            if prev_text and not prev_text.rstrip().endswith(('.', '!', '?', ':')):
                confidence_score -= 0.2
        
        return confidence_score >= 0.5
    
    def _determine_boundaries(
        self,
        elements: List[Element],
        question_starts: List[Tuple[int, QuestionPattern, int]],
        section_headers: List[SectionHeader]
    ) -> List[QuestionSpan]:
        """Determine question boundaries based on starts and headers."""
        if not question_starts:
            return []
        
        question_spans = []
        
        for i, (start_idx, pattern, q_num) in enumerate(question_starts):
            # Find end of this question
            if i + 1 < len(question_starts):
                # Next question starts before this one ends
                end_idx = question_starts[i + 1][0] - 1
            else:
                # Last question - goes to end of elements or next section
                end_idx = len(elements) - 1
                
                # Check for section headers after this question
                for header in section_headers:
                    if header.element_idx > start_idx:
                        end_idx = min(end_idx, header.element_idx - 1)
                        break
            
            # Get page range
            start_page = elements[start_idx].page
            end_page = elements[end_idx].page
            
            span = QuestionSpan(
                start_idx=start_idx,
                end_idx=end_idx,
                page_range=(start_page, end_page),
                question_num=q_num,
                pattern_used=pattern.value,
                confidence=0.9  # High confidence for pattern matches
            )
            question_spans.append(span)
        
        return question_spans
    
    def _handle_continuations(
        self, 
        question_spans: List[QuestionSpan],
        elements: List[Element]
    ) -> List[QuestionSpan]:
        """Handle questions that continue across page breaks."""
        if not question_spans:
            return question_spans
        
        adjusted_spans = []
        
        for i, span in enumerate(question_spans):
            # Check if question might continue on next page
            if span.page_range[1] < self._get_max_page(elements):
                next_page = span.page_range[1] + 1
                
                # Look for elements at top of next page
                next_page_elements = [
                    (j, e) for j, e in enumerate(elements)
                    if e.page == next_page
                ][:self.continuation_threshold]
                
                # Check if next page starts with a new question
                has_new_question = False
                for j, e in next_page_elements:
                    if isinstance(e, TextElement):
                        for pattern in self.compiled_patterns.values():
                            if pattern.match(e.text.strip()):
                                has_new_question = True
                                break
                    if has_new_question:
                        break
                
                # If no new question found, extend current span
                if not has_new_question and next_page_elements:
                    # Find actual end on next page
                    if i + 1 < len(question_spans):
                        # Stop before next question
                        new_end_idx = question_spans[i + 1].start_idx - 1
                    else:
                        # Extend to end of next page or document
                        next_page_end = max(j for j, e in next_page_elements)
                        new_end_idx = next_page_end
                    
                    # Update span
                    span.end_idx = new_end_idx
                    span.page_range = (span.page_range[0], next_page)
            
            adjusted_spans.append(span)
        
        return adjusted_spans
    
    def _get_font_size(self, element: Element) -> Optional[float]:
        """Get font size from element if available."""
        if isinstance(element, TextElement) and element.font_info:
            return element.font_info.size
        return None
    
    def _get_text(self, element: Element) -> Optional[str]:
        """Get text from element if available."""
        if isinstance(element, TextElement):
            return element.text
        return None
    
    def _calculate_avg_spacing(self, elements: List[Element], around_idx: int) -> float:
        """Calculate average vertical spacing around an index."""
        spacings = []
        window = 5  # Look at 5 elements before and after
        
        start = max(0, around_idx - window)
        end = min(len(elements), around_idx + window)
        
        prev_elem = None
        for i in range(start, end):
            elem = elements[i]
            if prev_elem and elem.bbox and prev_elem.bbox:
                spacing = elem.bbox.y0 - prev_elem.bbox.y1
                if spacing > 0:  # Only positive spacings
                    spacings.append(spacing)
            prev_elem = elem
        
        if spacings:
            return sum(spacings) / len(spacings)
        return 10.0  # Default spacing
    
    def _get_max_page(self, elements: List[Element]) -> int:
        """Get maximum page number from elements."""
        return max(e.page for e in elements)


def detect_questions(
    elements: List[Element],
    patterns: Optional[List[QuestionPattern]] = None,
) -> List[QuestionSpan]:
    """Convenience function to detect questions.
    
    Args:
        elements: List of elements in reading order
        patterns: Optional list of patterns to use
        
    Returns:
        List of QuestionSpan objects
    """
    detector = QuestionDetector(patterns=patterns)
    return detector.detect_questions(elements)