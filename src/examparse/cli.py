"""Command-line interface for examparse."""

from pathlib import Path
from typing import Optional
from enum import Enum

import typer
from typing_extensions import Annotated

from . import __version__

app = typer.Typer(
    name="examparse",
    help="Convert exam PDFs to structured JSON with high-fidelity extraction.",
    add_completion=False,
)


class OCRMode(str, Enum):
    """OCR processing mode."""
    AUTO = "auto"
    ALWAYS = "always"
    NEVER = "never"


class ExportFormat(str, Enum):
    """Export format options."""
    JSON = "json"
    MARKDOWN = "markdown"


def version_callback(value: bool):
    """Print version and exit."""
    if value:
        print(f"examparse {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        Optional[bool],
        typer.Option(
            "--version",
            "-v",
            help="Show version and exit.",
            callback=version_callback,
            is_eager=True,
        ),
    ] = None,
):
    """ExamParse: Convert exam PDFs to structured JSON."""
    pass


@app.command()
def convert(
    pdf_path: Annotated[
        Path,
        typer.Argument(help="Path to PDF file to convert"),
    ],
    output: Annotated[
        Optional[Path],
        typer.Option(
            "--output", "-o",
            help="Output JSON file path",
        ),
    ] = None,
    assets_dir: Annotated[
        Optional[Path],
        typer.Option(
            "--assets-dir",
            help="Directory to save extracted assets (images, tables)",
        ),
    ] = None,
    ocr: Annotated[
        OCRMode,
        typer.Option(
            "--ocr",
            help="OCR mode: auto (default), always, or never",
        ),
    ] = OCRMode.AUTO,
    math_ocr: Annotated[
        bool,
        typer.Option(
            "--math-ocr/--no-math-ocr",
            help="Enable LaTeX OCR for math formulas",
        ),
    ] = True,
    dpi: Annotated[
        int,
        typer.Option(
            "--dpi",
            help="DPI for page rendering",
            min=72,
            max=600,
        ),
    ] = 300,
    verbose: Annotated[
        bool,
        typer.Option(
            "--verbose", "-V",
            help="Enable verbose output",
        ),
    ] = False,
):
    """Convert a PDF to structured JSON format."""
    # Validate inputs
    if not pdf_path.exists():
        typer.secho(f"Error: PDF file not found: {pdf_path}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)
    
    if not pdf_path.suffix.lower() == ".pdf":
        typer.secho(f"Error: Input must be a PDF file", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)
    
    # Set default output path if not provided
    if output is None:
        output = pdf_path.with_suffix(".json")
    
    # Set default assets directory if not provided
    if assets_dir is None:
        assets_dir = Path("assets")
    
    typer.secho(f"Converting {pdf_path.name}...", fg=typer.colors.BLUE)
    
    try:
        # Import here to avoid circular imports
        from .core.pipeline import convert as convert_pdf
        
        # Convert PDF
        result = convert_pdf(
            pdf_path=pdf_path,
            assets_dir=assets_dir,
            ocr=ocr.value,
            math_ocr=math_ocr,
            dpi=dpi,
        )
        
        # Save to JSON
        result.to_json(str(output))
        
        # Display summary
        typer.secho(f"\n✓ Conversion complete!", fg=typer.colors.GREEN)
        typer.secho(f"  Pages: {result.total_pages}")
        typer.secho(f"  Questions: {result.total_questions}")
        typer.secho(f"  MCQs: {result.mcq_count}")
        typer.secho(f"  Assets: {len(result.assets)}")
        
        if result.needs_review:
            typer.secho(
                f"\n⚠️  {len(result.needs_review)} questions need review",
                fg=typer.colors.YELLOW
            )
        
        typer.secho(f"\nOutput saved to: {output}")
        
    except Exception as e:
        typer.secho(f"Error: {str(e)}", fg=typer.colors.RED, err=True)
        if verbose:
            import traceback
            traceback.print_exc()
        raise typer.Exit(1)


@app.command()
def validate(
    json_path: Annotated[
        Path,
        typer.Argument(help="Path to JSON file to validate"),
    ],
    schema: Annotated[
        Optional[Path],
        typer.Option(
            "--schema",
            help="Custom JSON schema file to validate against",
        ),
    ] = None,
    strict: Annotated[
        bool,
        typer.Option(
            "--strict",
            help="Fail on warnings, not just errors",
        ),
    ] = False,
):
    """Validate an extracted JSON file against the schema."""
    # Validate inputs
    if not json_path.exists():
        typer.secho(f"Error: JSON file not found: {json_path}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)
    
    typer.secho(f"Validating {json_path.name}...", fg=typer.colors.BLUE)
    
    try:
        import json
        from .models import DocumentResult
        from .core.validate import validate_document, ValidationLevel
        
        # Load JSON file
        with open(json_path, "r") as f:
            data = json.load(f)
        
        # Parse into DocumentResult
        document = DocumentResult.model_validate(data)
        
        # Validate
        issues = validate_document(document)
        
        # Display results
        errors = [i for i in issues if i.level == ValidationLevel.ERROR]
        warnings = [i for i in issues if i.level == ValidationLevel.WARNING]
        info = [i for i in issues if i.level == ValidationLevel.INFO]
        
        if errors:
            typer.secho(f"\n❌ Found {len(errors)} errors:", fg=typer.colors.RED)
            for issue in errors[:10]:  # Show first 10
                typer.secho(f"  - {issue.message}", fg=typer.colors.RED)
            if len(errors) > 10:
                typer.secho(f"  ... and {len(errors) - 10} more", fg=typer.colors.RED)
        
        if warnings:
            typer.secho(f"\n⚠️  Found {len(warnings)} warnings:", fg=typer.colors.YELLOW)
            for issue in warnings[:5]:  # Show first 5
                typer.secho(f"  - {issue.message}", fg=typer.colors.YELLOW)
            if len(warnings) > 5:
                typer.secho(f"  ... and {len(warnings) - 5} more", fg=typer.colors.YELLOW)
        
        if info and not strict:
            typer.secho(f"\nℹ️  Found {len(info)} info messages", fg=typer.colors.BLUE)
        
        # Final result
        if errors or (strict and warnings):
            typer.secho("\n✗ Validation failed!", fg=typer.colors.RED)
            raise typer.Exit(1)
        else:
            typer.secho("\n✓ Validation passed!", fg=typer.colors.GREEN)
            
    except json.JSONDecodeError as e:
        typer.secho(f"Error: Invalid JSON file - {str(e)}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)
    except Exception as e:
        typer.secho(f"Error: {str(e)}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)


@app.command()
def overlay(
    pdf_path: Annotated[
        Path,
        typer.Argument(help="Path to original PDF file"),
    ],
    json_path: Annotated[
        Path,
        typer.Argument(help="Path to extracted JSON file"),
    ],
    output_dir: Annotated[
        Optional[Path],
        typer.Option(
            "--output", "-o",
            help="Output directory for overlay images",
        ),
    ] = None,
    pages: Annotated[
        Optional[str],
        typer.Option(
            "--pages",
            help="Page range to generate overlays for (e.g., '1-5,7,9')",
        ),
    ] = None,
    dpi: Annotated[
        int,
        typer.Option(
            "--dpi",
            help="DPI for output images",
            min=72,
            max=600,
        ),
    ] = 150,
):
    """Generate debug overlays showing extracted elements on PDF pages."""
    # Validate inputs
    if not pdf_path.exists():
        typer.secho(f"Error: PDF file not found: {pdf_path}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)
    
    if not json_path.exists():
        typer.secho(f"Error: JSON file not found: {json_path}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)
    
    # Set default output directory
    if output_dir is None:
        output_dir = Path("debug")
    
    typer.secho(f"Generating overlays...", fg=typer.colors.BLUE)
    
    try:
        from .debug.overlay import generate_debug_overlays
        
        # Parse page numbers if provided
        page_list = None
        if pages:
            page_list = []
            for part in pages.split(','):
                if '-' in part:
                    start, end = part.split('-')
                    page_list.extend(range(int(start), int(end) + 1))
                else:
                    page_list.append(int(part))
        
        # Generate overlays
        overlay_paths = generate_debug_overlays(
            pdf_path=pdf_path,
            json_path=json_path,
            output_dir=output_dir,
            page_nums=page_list,
            dpi=dpi
        )
        
        typer.secho(f"\n✓ Generated {len(overlay_paths)} overlay images!", fg=typer.colors.GREEN)
        typer.secho(f"Output directory: {output_dir}")
        
    except Exception as e:
        typer.secho(f"Error: {str(e)}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)


@app.command()
def export(
    json_path: Annotated[
        Path,
        typer.Argument(help="Path to JSON file to export"),
    ],
    output: Annotated[
        Optional[Path],
        typer.Option(
            "--output", "-o",
            help="Output file path",
        ),
    ] = None,
    format: Annotated[
        ExportFormat,
        typer.Option(
            "--format", "-f",
            help="Export format",
        ),
    ] = ExportFormat.MARKDOWN,
    include_metadata: Annotated[
        bool,
        typer.Option(
            "--metadata/--no-metadata",
            help="Include metadata in export",
        ),
    ] = True,
):
    """Export questions to different formats (markdown, etc.)."""
    # Validate inputs
    if not json_path.exists():
        typer.secho(f"Error: JSON file not found: {json_path}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)
    
    # Set default output path based on format
    if output is None:
        suffix = ".md" if format == ExportFormat.MARKDOWN else ".json"
        output = json_path.with_suffix(suffix)
    
    typer.secho(f"Exporting to {format.value}...", fg=typer.colors.BLUE)
    
    try:
        import json
        from .models import DocumentResult
        from .core.export import export_document
        
        # Load JSON file
        with open(json_path, "r") as f:
            data = json.load(f)
        
        # Parse into DocumentResult
        document = DocumentResult.model_validate(data)
        
        # Export
        content = export_document(
            document,
            format=format.value,
            output_path=output,
            include_metadata=include_metadata,
            include_answers=False,  # Don't include answers by default
            include_adaptive=True,  # Include adaptive metadata
        )
        
        typer.secho(f"✓ Exported to {output}!", fg=typer.colors.GREEN)
        
        # Show summary
        if format == ExportFormat.MARKDOWN:
            lines = content.count('\n')
            typer.secho(f"  {lines} lines of Markdown")
        else:
            data_size = len(content)
            if data_size > 1024 * 1024:
                typer.secho(f"  {data_size / 1024 / 1024:.1f} MB")
            else:
                typer.secho(f"  {data_size / 1024:.1f} KB")
        
    except Exception as e:
        typer.secho(f"Error: {str(e)}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)


@app.command()
def schema(
    output: Annotated[
        Optional[Path],
        typer.Option(
            "--output", "-o",
            help="Output file path for schema",
        ),
    ] = None,
    compact: Annotated[
        bool,
        typer.Option(
            "--compact",
            help="Generate compact schema (key fields only)",
        ),
    ] = False,
):
    """Generate JSON schema for validation."""
    # Set default output path
    if output is None:
        output = Path("examparse-schema.json")
    
    typer.secho(f"Generating {'compact' if compact else 'full'} schema...", fg=typer.colors.BLUE)
    
    # TODO: Implement actual schema generation
    from .models.schema import save_json_schema, get_compact_schema
    import json
    
    if compact:
        schema = get_compact_schema()
        with open(output, "w") as f:
            json.dump(schema, f, indent=2)
    else:
        save_json_schema(str(output))
    
    typer.secho(f"✓ Schema saved to {output}!", fg=typer.colors.GREEN)


if __name__ == "__main__":
    app()