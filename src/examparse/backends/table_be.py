"""Camelot backend for structured table extraction."""

from typing import List, Dict, Optional, Any
from pathlib import Path
import tempfile

try:
    import camelot
    CAMELOT_AVAILABLE = True
except ImportError:
    CAMELOT_AVAILABLE = False
    print("Warning: camelot-py not available. Table extraction will be limited.")

from ..models.elements import TableElement, BBox


class CamelotTableExtractor:
    """Extract tables using Camelot."""
    
    def __init__(
        self,
        lattice_kwargs: Optional[Dict[str, Any]] = None,
        stream_kwargs: Optional[Dict[str, Any]] = None,
        assets_dir: Optional[Path] = None,
        save_images: bool = True,
    ):
        """Initialize Camelot table extractor.
        
        Args:
            lattice_kwargs: Arguments for lattice mode (tables with lines)
            stream_kwargs: Arguments for stream mode (tables without lines)
            assets_dir: Directory to save table images
            save_images: Whether to save table images
        """
        if not CAMELOT_AVAILABLE:
            raise ImportError(
                "camelot-py is required for table extraction. "
                "Install with: pip install camelot-py[base]"
            )
        
        # Default kwargs for lattice mode (tables with borders)
        self.lattice_kwargs = lattice_kwargs or {
            "line_scale": 15,  # Line detection sensitivity
            "shift_text": [""],  # Shift text in cells
            "split_text": True,  # Split text at line breaks
        }
        
        # Default kwargs for stream mode (tables without borders)
        self.stream_kwargs = stream_kwargs or {
            "edge_tol": 50,  # Tolerance for edge detection
            "row_tol": 2,  # Tolerance for row detection
            "column_tol": 0,  # Tolerance for column detection
        }
        
        self.assets_dir = Path(assets_dir) if assets_dir else Path("assets")
        self.save_images = save_images
    
    def extract_tables(
        self, 
        pdf_path: Path,
        page_nums: Optional[List[int]] = None,
        flavor: str = "lattice",
    ) -> Dict[int, List[TableElement]]:
        """Extract tables from PDF pages.
        
        Args:
            pdf_path: Path to PDF file
            page_nums: List of page numbers to process (1-indexed)
            flavor: "lattice" for bordered tables, "stream" for borderless
            
        Returns:
            Dictionary mapping page numbers to TableElement lists
        """
        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF not found: {pdf_path}")
        
        # Ensure assets directory exists
        if self.save_images:
            self.assets_dir.mkdir(parents=True, exist_ok=True)
        
        # Prepare page string for camelot
        if page_nums:
            pages = ",".join(str(p) for p in page_nums)
        else:
            pages = "all"
        
        # Select appropriate kwargs
        kwargs = self.lattice_kwargs if flavor == "lattice" else self.stream_kwargs
        
        try:
            # Extract tables
            tables = camelot.read_pdf(
                str(pdf_path),
                pages=pages,
                flavor=flavor,
                **kwargs
            )
        except Exception as e:
            print(f"Warning: Camelot extraction failed: {str(e)}")
            return {}
        
        # Group tables by page
        tables_by_page = {}
        
        for table in tables:
            page_num = table.page
            
            if page_num not in tables_by_page:
                tables_by_page[page_num] = []
            
            # Convert to TableElement
            table_element = self._camelot_to_element(table, page_num, len(tables_by_page[page_num]))
            if table_element:
                tables_by_page[page_num].append(table_element)
        
        return tables_by_page
    
    def extract_with_both_flavors(
        self,
        pdf_path: Path,
        page_nums: Optional[List[int]] = None,
    ) -> Dict[int, List[TableElement]]:
        """Try both lattice and stream modes and merge results.
        
        Args:
            pdf_path: Path to PDF file
            page_nums: List of page numbers to process
            
        Returns:
            Dictionary mapping page numbers to TableElement lists
        """
        # Try lattice mode first (more accurate for bordered tables)
        lattice_tables = self.extract_tables(pdf_path, page_nums, flavor="lattice")
        
        # Try stream mode
        stream_tables = self.extract_tables(pdf_path, page_nums, flavor="stream")
        
        # Merge results, preferring lattice when tables overlap
        merged = {}
        
        # Add all lattice tables
        for page, tables in lattice_tables.items():
            merged[page] = tables.copy()
        
        # Add non-overlapping stream tables
        for page, stream_table_list in stream_tables.items():
            if page not in merged:
                merged[page] = []
            
            for stream_table in stream_table_list:
                # Check if this table overlaps with any lattice table
                overlaps = False
                for lattice_table in merged.get(page, []):
                    if self._tables_overlap(stream_table, lattice_table):
                        overlaps = True
                        break
                
                if not overlaps:
                    merged[page].append(stream_table)
        
        return merged
    
    def _camelot_to_element(
        self, 
        table: Any,  # camelot.core.Table
        page_num: int,
        table_idx: int
    ) -> Optional[TableElement]:
        """Convert Camelot table to TableElement."""
        try:
            # Extract data
            data = table.data
            if not data or not any(data):
                return None
            
            # Generate asset ID
            asset_id = f"table_{page_num:03d}_{table_idx:03d}"
            
            # Get bounding box
            bbox = BBox(
                x0=table._bbox[0],
                y0=table._bbox[1],
                x1=table._bbox[2],
                y1=table._bbox[3]
            )
            
            # Convert to markdown
            markdown = self._data_to_markdown(data)
            
            # Save table image if requested
            image_path = None
            if self.save_images:
                try:
                    image_path = self.assets_dir / f"{asset_id}.png"
                    table.to_png(str(image_path))
                except Exception as e:
                    print(f"Warning: Could not save table image: {str(e)}")
            
            # Calculate accuracy/confidence
            accuracy = table.accuracy if hasattr(table, 'accuracy') else 0.7
            
            return TableElement(
                page=page_num,
                asset_id=asset_id,
                rows=data,
                markdown=markdown,
                bbox=bbox,
                path=str(image_path) if image_path else None,
                confidence=accuracy,
            )
            
        except Exception as e:
            print(f"Warning: Could not convert camelot table: {str(e)}")
            return None
    
    def _data_to_markdown(self, data: List[List[str]]) -> str:
        """Convert table data to markdown format."""
        if not data:
            return ""
        
        lines = []
        
        # Ensure all rows have same number of columns
        max_cols = max(len(row) for row in data)
        
        # Process each row
        for i, row in enumerate(data):
            # Pad row if needed
            padded_row = row + [''] * (max_cols - len(row))
            
            # Clean cell values
            cleaned = [str(cell).strip().replace('\n', ' ') for cell in padded_row]
            
            # Add row
            lines.append("| " + " | ".join(cleaned) + " |")
            
            # Add separator after first row
            if i == 0:
                lines.append("| " + " | ".join(["---"] * max_cols) + " |")
        
        return "\n".join(lines)
    
    def _tables_overlap(self, table1: TableElement, table2: TableElement) -> bool:
        """Check if two tables overlap."""
        if not table1.bbox or not table2.bbox:
            return False
        
        if table1.page != table2.page:
            return False
        
        return table1.bbox.overlaps(table2.bbox)


def extract_tables_with_camelot(
    pdf_path: Path,
    page_nums: Optional[List[int]] = None,
    assets_dir: Optional[Path] = None,
    try_both_flavors: bool = True,
) -> Dict[int, List[TableElement]]:
    """Convenience function to extract tables using Camelot.
    
    Args:
        pdf_path: Path to PDF file
        page_nums: List of page numbers to process
        assets_dir: Directory to save table images
        try_both_flavors: Whether to try both lattice and stream modes
        
    Returns:
        Dictionary mapping page numbers to TableElement lists
    """
    if not CAMELOT_AVAILABLE:
        print("Warning: Camelot not available, returning empty tables")
        return {}
    
    extractor = CamelotTableExtractor(assets_dir=assets_dir)
    
    if try_both_flavors:
        return extractor.extract_with_both_flavors(pdf_path, page_nums)
    else:
        return extractor.extract_tables(pdf_path, page_nums)