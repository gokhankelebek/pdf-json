"""Reading order reconstruction for multi-column layouts."""

from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass
from collections import defaultdict
import statistics

from ..models.elements import Element, BBox


@dataclass
class Column:
    """Represents a detected column in the layout."""
    x_min: float
    x_max: float
    elements: List[Element]
    
    @property
    def center_x(self) -> float:
        """Get center X coordinate of column."""
        return (self.x_min + self.x_max) / 2
    
    @property
    def width(self) -> float:
        """Get column width."""
        return self.x_max - self.x_min
    
    def contains_x(self, x: float, tolerance: float = 5.0) -> bool:
        """Check if X coordinate falls within column bounds."""
        return self.x_min - tolerance <= x <= self.x_max + tolerance


class ReadingOrderReconstructor:
    """Reconstruct logical reading order from layout elements."""
    
    def __init__(
        self,
        column_threshold: float = 50.0,  # Min gap between columns
        line_threshold: float = 10.0,     # Max gap within a line
        min_column_width: float = 100.0,  # Min width to be a column
        merge_columns_threshold: float = 0.8,  # Overlap ratio to merge columns
    ):
        """Initialize reading order reconstructor.
        
        Args:
            column_threshold: Minimum gap between columns in points
            line_threshold: Maximum vertical gap within a text line
            min_column_width: Minimum width for a valid column
            merge_columns_threshold: Overlap ratio threshold for merging columns
        """
        self.column_threshold = column_threshold
        self.line_threshold = line_threshold
        self.min_column_width = min_column_width
        self.merge_columns_threshold = merge_columns_threshold
    
    def reconstruct(self, elements_by_page: Dict[int, List[Element]]) -> List[Element]:
        """Reconstruct reading order across all pages.
        
        Args:
            elements_by_page: Dictionary mapping page numbers to element lists
            
        Returns:
            Ordered list of elements in reading order
        """
        ordered_elements = []
        
        # Process each page
        for page_num in sorted(elements_by_page.keys()):
            page_elements = elements_by_page[page_num]
            if not page_elements:
                continue
            
            # Detect columns on this page
            columns = self._detect_columns(page_elements)
            
            if len(columns) <= 1:
                # Single column or no clear columns - use simple sorting
                ordered = self._simple_order(page_elements)
            else:
                # Multi-column layout - order within columns then merge
                ordered = self._multi_column_order(columns)
            
            ordered_elements.extend(ordered)
        
        return ordered_elements
    
    def _detect_columns(self, elements: List[Element]) -> List[Column]:
        """Detect column structure in page elements.
        
        Args:
            elements: List of elements on a page
            
        Returns:
            List of detected columns
        """
        if not elements:
            return []
        
        # Filter elements with bounding boxes
        bbox_elements = [e for e in elements if e.bbox is not None]
        if not bbox_elements:
            return []
        
        # Cluster elements by X coordinate ranges
        x_clusters = self._cluster_by_x(bbox_elements)
        
        # Convert clusters to columns
        columns = []
        for cluster in x_clusters:
            if not cluster:
                continue
            
            x_min = min(e.bbox.x0 for e in cluster)
            x_max = max(e.bbox.x1 for e in cluster)
            
            # Check if cluster is wide enough to be a column
            if x_max - x_min >= self.min_column_width:
                column = Column(x_min=x_min, x_max=x_max, elements=cluster)
                columns.append(column)
        
        # Merge overlapping columns
        columns = self._merge_overlapping_columns(columns)
        
        # Sort columns left to right
        columns.sort(key=lambda c: c.center_x)
        
        # Handle full-width elements (images, tables spanning columns)
        columns = self._handle_full_width_elements(columns, bbox_elements)
        
        return columns
    
    def _cluster_by_x(self, elements: List[Element]) -> List[List[Element]]:
        """Cluster elements by X coordinate using gap detection."""
        if not elements:
            return []
        
        # Sort by left edge
        sorted_elements = sorted(elements, key=lambda e: e.bbox.x0)
        
        # Find gaps between elements
        gaps = []
        for i in range(len(sorted_elements) - 1):
            curr_right = max(e.bbox.x1 for e in sorted_elements[:i+1] 
                           if e.bbox.x0 <= sorted_elements[i].bbox.x1)
            next_left = sorted_elements[i + 1].bbox.x0
            
            gap = next_left - curr_right
            if gap > self.column_threshold:
                gaps.append((i, gap))
        
        # Split into clusters at gaps
        clusters = []
        start = 0
        
        for gap_idx, _ in gaps:
            cluster = sorted_elements[start:gap_idx + 1]
            if cluster:
                clusters.append(cluster)
            start = gap_idx + 1
        
        # Add final cluster
        if start < len(sorted_elements):
            clusters.append(sorted_elements[start:])
        
        return clusters
    
    def _merge_overlapping_columns(self, columns: List[Column]) -> List[Column]:
        """Merge columns with significant overlap."""
        if len(columns) <= 1:
            return columns
        
        merged = []
        used = set()
        
        for i, col1 in enumerate(columns):
            if i in used:
                continue
                
            # Start with this column
            merged_col = Column(
                x_min=col1.x_min,
                x_max=col1.x_max,
                elements=col1.elements.copy()
            )
            used.add(i)
            
            # Check for overlaps with remaining columns
            for j in range(i + 1, len(columns)):
                if j in used:
                    continue
                    
                col2 = columns[j]
                
                # Calculate overlap
                overlap_start = max(col1.x_min, col2.x_min)
                overlap_end = min(col1.x_max, col2.x_max)
                
                if overlap_start < overlap_end:
                    # There is overlap
                    overlap_width = overlap_end - overlap_start
                    overlap_ratio = overlap_width / min(col1.width, col2.width)
                    
                    if overlap_ratio >= self.merge_columns_threshold:
                        # Merge columns
                        merged_col.x_min = min(merged_col.x_min, col2.x_min)
                        merged_col.x_max = max(merged_col.x_max, col2.x_max)
                        merged_col.elements.extend(col2.elements)
                        used.add(j)
            
            merged.append(merged_col)
        
        return merged
    
    def _handle_full_width_elements(self, columns: List[Column], 
                                   all_elements: List[Element]) -> List[Column]:
        """Handle elements that span multiple columns."""
        if not columns:
            return columns
        
        # Find elements not assigned to any column
        assigned_elements = set()
        for col in columns:
            assigned_elements.update(col.elements)
        
        unassigned = [e for e in all_elements if e not in assigned_elements]
        
        # Check each unassigned element
        for element in unassigned:
            if element.bbox is None:
                continue
            
            # Count how many columns this element spans
            spanning_columns = []
            for col in columns:
                if (element.bbox.x0 <= col.center_x <= element.bbox.x1 or
                    col.x_min <= element.bbox.center[0] <= col.x_max):
                    spanning_columns.append(col)
            
            if len(spanning_columns) > 1:
                # Multi-column element - add to first spanned column
                spanning_columns[0].elements.append(element)
            elif spanning_columns:
                # Single column element
                spanning_columns[0].elements.append(element)
            else:
                # Doesn't fit in any column - add to nearest
                nearest_col = min(columns, 
                                key=lambda c: abs(c.center_x - element.bbox.center[0]))
                nearest_col.elements.append(element)
        
        return columns
    
    def _simple_order(self, elements: List[Element]) -> List[Element]:
        """Simple top-to-bottom, left-to-right ordering."""
        # Sort by Y (top to bottom), then X (left to right)
        def sort_key(element: Element) -> Tuple[float, float]:
            if element.bbox is None:
                return (0, 0)
            # Use negative Y because PDF coordinates are bottom-up
            return (-element.bbox.y1, element.bbox.x0)
        
        return sorted(elements, key=sort_key)
    
    def _multi_column_order(self, columns: List[Column]) -> List[Element]:
        """Order elements in multi-column layout."""
        ordered = []
        
        # Process each column
        for column in columns:
            # Sort elements within column by Y position
            column_ordered = self._order_within_column(column.elements)
            ordered.extend(column_ordered)
        
        return ordered
    
    def _order_within_column(self, elements: List[Element]) -> List[Element]:
        """Order elements within a single column."""
        if not elements:
            return []
        
        # Group into lines based on Y position
        lines = self._group_into_lines(elements)
        
        # Order lines top to bottom
        ordered_lines = sorted(lines, key=lambda line: -self._get_line_y(line))
        
        # Order within each line left to right
        ordered = []
        for line in ordered_lines:
            line_ordered = sorted(line, key=lambda e: e.bbox.x0 if e.bbox else 0)
            ordered.extend(line_ordered)
        
        return ordered
    
    def _group_into_lines(self, elements: List[Element]) -> List[List[Element]]:
        """Group elements into text lines based on Y position."""
        if not elements:
            return []
        
        # Filter elements with bboxes
        bbox_elements = [e for e in elements if e.bbox is not None]
        if not bbox_elements:
            return [[e] for e in elements]  # Each element is its own line
        
        # Sort by Y position
        sorted_elements = sorted(bbox_elements, key=lambda e: -e.bbox.y1)
        
        lines = []
        current_line = [sorted_elements[0]]
        current_y = sorted_elements[0].bbox.y1
        
        for element in sorted_elements[1:]:
            # Check if element is on same line
            if abs(element.bbox.y1 - current_y) <= self.line_threshold:
                current_line.append(element)
            else:
                # Start new line
                lines.append(current_line)
                current_line = [element]
                current_y = element.bbox.y1
        
        if current_line:
            lines.append(current_line)
        
        return lines
    
    def _get_line_y(self, line: List[Element]) -> float:
        """Get representative Y coordinate for a line."""
        y_coords = [e.bbox.y1 for e in line if e.bbox is not None]
        if y_coords:
            return statistics.median(y_coords)
        return 0


def reconstruct_reading_order(
    elements_by_page: Dict[int, List[Element]],
    column_threshold: float = 50.0,
    line_threshold: float = 10.0,
) -> List[Element]:
    """Convenience function to reconstruct reading order.
    
    Args:
        elements_by_page: Dictionary mapping page numbers to element lists
        column_threshold: Minimum gap between columns
        line_threshold: Maximum vertical gap within a line
        
    Returns:
        Ordered list of elements
    """
    reconstructor = ReadingOrderReconstructor(
        column_threshold=column_threshold,
        line_threshold=line_threshold,
    )
    return reconstructor.reconstruct(elements_by_page)