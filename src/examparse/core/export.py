"""Export functionality for different formats with schema validation."""

from typing import Optional, Dict, Any, List
from pathlib import Path
import json
import jsonschema

from ..models.document import DocumentResult
from ..models.schema import get_compact_schema


class ExportError(Exception):
    """Error during export."""
    pass


class DocumentExporter:
    """Export documents to various formats."""
    
    def __init__(
        self,
        validate_schema: bool = True,
        pretty_json: bool = True,
        include_metadata: bool = True,
    ):
        """Initialize exporter.
        
        Args:
            validate_schema: Whether to validate against JSON schema
            pretty_json: Whether to pretty-print JSON
            include_metadata: Whether to include metadata in exports
        """
        self.validate_schema = validate_schema
        self.pretty_json = pretty_json
        self.include_metadata = include_metadata
    
    def export_json(
        self,
        document: DocumentResult,
        output_path: Optional[Path] = None,
        schema_path: Optional[Path] = None,
    ) -> str:
        """Export document to JSON format.
        
        Args:
            document: Document to export
            output_path: Optional output file path
            schema_path: Optional custom schema for validation
            
        Returns:
            JSON string
        """
        # Convert to dict
        data = document.model_dump(exclude_none=False, mode='json')
        
        # Optionally exclude metadata
        if not self.include_metadata:
            data.pop('extraction_metadata', None)
            for question in data.get('questions', []):
                question.pop('meta', None)
        
        # Validate against schema
        if self.validate_schema:
            schema = None
            if schema_path and schema_path.exists():
                with open(schema_path, 'r') as f:
                    schema = json.load(f)
            else:
                schema = get_compact_schema()
            
            try:
                jsonschema.validate(data, schema)
            except jsonschema.ValidationError as e:
                raise ExportError(f"Schema validation failed: {str(e)}")
        
        # Convert to JSON string
        if self.pretty_json:
            json_str = json.dumps(data, indent=2, ensure_ascii=False)
        else:
            json_str = json.dumps(data, ensure_ascii=False)
        
        # Save if path provided
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(json_str)
        
        return json_str
    
    def export_markdown(
        self,
        document: DocumentResult,
        output_path: Optional[Path] = None,
        include_answers: bool = False,
        include_confidence: bool = True,
        include_adaptive: bool = False,
    ) -> str:
        """Export document to Markdown format.
        
        Args:
            document: Document to export
            output_path: Optional output file path
            include_answers: Whether to include answer keys
            include_confidence: Whether to include confidence scores
            include_adaptive: Whether to include adaptive metadata
            
        Returns:
            Markdown string
        """
        lines = []
        
        # Header
        lines.append(f"# {document.source.file}")
        lines.append("")
        
        # Metadata section
        if self.include_metadata:
            lines.append("## Document Information")
            lines.append("")
            lines.append(f"- **Pages**: {document.total_pages}")
            lines.append(f"- **Questions**: {document.total_questions}")
            lines.append(f"- **MCQs**: {document.mcq_count}")
            lines.append(f"- **Assets**: {len(document.assets)}")
            if document.extraction_metadata:
                lines.append(f"- **Extraction Date**: {document.source.created_at.strftime('%Y-%m-%d %H:%M')}")
            lines.append("")
        
        # Stimuli section
        if document.stimuli:
            lines.append("## Shared Stimuli")
            lines.append("")
            for stimulus in document.stimuli:
                lines.append(f"### Stimulus {stimulus.id}")
                lines.append("")
                lines.extend(self._render_content_blocks(stimulus.blocks, document))
                lines.append("")
        
        # Questions section
        lines.append("## Questions")
        lines.append("")
        
        for i, question in enumerate(document.questions, 1):
            # Question header
            lines.append(f"### Question {i}")
            if include_confidence:
                lines.append(f"*ID: {question.id} | Type: {question.kind} | "
                           f"Pages: {question.page_range[0]}-{question.page_range[1]} | "
                           f"Confidence: {question.quality.source_confidence:.2f}*")
            else:
                lines.append(f"*ID: {question.id} | Type: {question.kind} | "
                           f"Pages: {question.page_range[0]}-{question.page_range[1]}*")
            
            if question.quality.flags:
                lines.append(f"*Flags: {', '.join(question.quality.flags)}*")
            
            lines.append("")
            
            # Stimulus reference
            if question.stimulus_ref:
                lines.append(f"*Refers to: Stimulus {question.stimulus_ref}*")
                lines.append("")
            
            # Question stem
            lines.append("**Stem:**")
            lines.extend(self._render_content_blocks(question.stem, document))
            lines.append("")
            
            # Choices
            if question.choices:
                lines.append("**Choices:**")
                for choice in question.choices:
                    choice_content = self._render_content_blocks(choice.content, document)
                    if len(choice_content) == 1:
                        lines.append(f"- **{choice.label}**: {choice_content[0]}")
                    else:
                        lines.append(f"- **{choice.label}**:")
                        for content_line in choice_content:
                            lines.append(f"  {content_line}")
                lines.append("")
            
            # Answer key
            if include_answers and question.answer_key:
                lines.append(f"**Answer**: {question.answer_key.value}")
                if question.answer_key.explanation:
                    lines.append(f"*Explanation: {question.answer_key.explanation}*")
                lines.append("")
            
            # Adaptive metadata
            if include_adaptive:
                metadata_parts = []
                
                # Skills
                if question.skills:
                    skills_str = ", ".join(f"{s.id} ({s.weight:.1f})" for s in question.skills)
                    metadata_parts.append(f"Skills: {skills_str}")
                
                # Difficulty
                if question.difficulty and question.difficulty.value is not None:
                    metadata_parts.append(f"Difficulty: {question.difficulty.value} ({question.difficulty.scale})")
                
                # IRT
                if question.irt:
                    irt_parts = []
                    if question.irt.a is not None:
                        irt_parts.append(f"a={question.irt.a:.2f}")
                    if question.irt.b is not None:
                        irt_parts.append(f"b={question.irt.b:.2f}")
                    if question.irt.c is not None:
                        irt_parts.append(f"c={question.irt.c:.2f}")
                    if irt_parts:
                        metadata_parts.append(f"IRT ({question.irt.model}): {', '.join(irt_parts)}")
                
                if metadata_parts:
                    lines.append("**Adaptive Metadata:**")
                    for part in metadata_parts:
                        lines.append(f"- {part}")
                    lines.append("")
            
            lines.append("---")
            lines.append("")
        
        markdown = "\n".join(lines)
        
        # Save if path provided
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(markdown)
        
        return markdown
    
    def _render_content_blocks(
        self, 
        blocks: List[Any],
        document: DocumentResult
    ) -> List[str]:
        """Render content blocks to markdown lines."""
        lines = []
        
        for block in blocks:
            if hasattr(block, 'md'):  # TextBlock
                lines.append(block.md)
            elif hasattr(block, 'latex'):  # MathBlock
                if block.display:
                    lines.append("")
                    lines.append(f"$${block.latex}$$")
                    lines.append("")
                else:
                    # Inline math - append to previous line if possible
                    math_str = f"${block.latex}$"
                    if lines and not lines[-1].startswith("$$"):
                        lines[-1] += f" {math_str}"
                    else:
                        lines.append(math_str)
            elif hasattr(block, 'asset_id'):  # AssetRefBlock
                asset = document.get_asset(block.asset_id)
                if asset:
                    caption = asset.caption or f"{asset.type} {asset.id}"
                    lines.append("")
                    lines.append(f"![{caption}]({asset.path})")
                    lines.append("")
        
        return lines


def export_document(
    document: DocumentResult,
    format: str,
    output_path: Optional[Path] = None,
    **kwargs
) -> str:
    """Export document to specified format.
    
    Args:
        document: Document to export
        format: Export format ('json' or 'markdown')
        output_path: Optional output file path
        **kwargs: Format-specific options
        
    Returns:
        Exported content as string
    """
    exporter = DocumentExporter(
        include_metadata=kwargs.get('include_metadata', True)
    )
    
    if format.lower() == 'json':
        return exporter.export_json(document, output_path, **kwargs)
    elif format.lower() in ('markdown', 'md'):
        return exporter.export_markdown(document, output_path, **kwargs)
    else:
        raise ValueError(f"Unsupported export format: {format}")