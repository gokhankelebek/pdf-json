"""Base backend interface for PDF element extraction."""

from abc import ABC, abstractmethod
from typing import List, Optional, Dict, Any
from pathlib import Path

from ..models.elements import Element


class ExtractionBackend(ABC):
    """Abstract base class for extraction backends."""
    
    @abstractmethod
    def extract_elements(
        self, 
        pdf_path: Path, 
        page_nums: Optional[List[int]] = None,
        **kwargs
    ) -> Dict[int, List[Element]]:
        """Extract elements from PDF pages.
        
        Args:
            pdf_path: Path to PDF file
            page_nums: Optional list of page numbers to process (1-indexed)
            **kwargs: Backend-specific options
            
        Returns:
            Dictionary mapping page numbers to lists of extracted elements
        """
        pass
    
    @abstractmethod
    def get_capabilities(self) -> Dict[str, bool]:
        """Get backend capabilities.
        
        Returns:
            Dictionary of capability flags, e.g.:
            {
                "text": True,
                "images": True,
                "tables": False,
                "math": False,
                "ocr": False,
            }
        """
        pass
    
    def close(self) -> None:
        """Clean up any resources."""
        pass


class BackendError(Exception):
    """Base exception for backend errors."""
    pass


class ExtractionError(BackendError):
    """Error during element extraction."""
    pass