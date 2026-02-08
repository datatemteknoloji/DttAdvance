#!/usr/bin/env python3
"""
Markdown to PDF Converter
Converts markdown files to beautifully formatted PDF documents
"""
import sys
import re
import os
from pathlib import Path
from datetime import datetime

# Try to import required libraries
try:
    import markdown
    MARKDOWN_AVAILABLE = True
except ImportError:
    MARKDOWN_AVAILABLE = False
    print("Warning: markdown library not installed. Installing...")
    os.system("pip3 install markdown --quiet")
    try:
        import markdown
        MARKDOWN_AVAILABLE = True
    except ImportError:
        print("Error: Could not install markdown library")
        sys.exit(1)

try:
    from weasyprint import HTML, CSS
    WEASYPRINT_AVAILABLE = True
except ImportError:
    WEASYPRINT_AVAILABLE = False
    print("Warning: weasyprint not installed. Will generate HTML instead of PDF.")
    print("To install weasyprint, run: pip3 install weasyprint")
    print("Or use: apt-get install -y weasyprint (if using apt-based system)")

# CSS for beautiful PDF formatting
PDF_CSS = """
@page {
    size: A4;
    margin: 2cm;
    @top-center {
        content: "DataCop Enterprise Platform - Production Installation Guide";
        font-size: 9pt;
        color: #666;
    }
    @bottom-right {
        content: "Page " counter(page) " of " counter(pages);
        font-size: 9pt;
        color: #666;
    }
}

body {
    font-family: 'DejaVu Sans', Arial, sans-serif;
    font-size: 10pt;
    line-height: 1.6;
    color: #333;
    background: white;
}

h1 {
    color: #1a237e;
    font-size: 24pt;
    margin-top: 2em;
    margin-bottom: 1em;
    border-bottom: 3px solid #1a237e;
    padding-bottom: 0.3em;
    page-break-after: avoid;
}

h2 {
    color: #283593;
    font-size: 18pt;
    margin-top: 1.5em;
    margin-bottom: 0.8em;
    border-bottom: 2px solid #283593;
    padding-bottom: 0.2em;
    page-break-after: avoid;
}

h3 {
    color: #3949ab;
    font-size: 14pt;
    margin-top: 1.2em;
    margin-bottom: 0.6em;
    page-break-after: avoid;
}

h4 {
    color: #5c6bc0;
    font-size: 12pt;
    margin-top: 1em;
    margin-bottom: 0.5em;
    page-break-after: avoid;
}

p {
    margin: 0.8em 0;
    text-align: justify;
}

ul, ol {
    margin: 0.8em 0;
    padding-left: 2em;
}

li {
    margin: 0.4em 0;
}

code {
    background-color: #f5f5f5;
    padding: 2px 6px;
    border-radius: 3px;
    font-family: 'Courier New', monospace;
    font-size: 9pt;
    color: #d32f2f;
}

pre {
    background-color: #f5f5f5;
    border: 1px solid #ddd;
    border-radius: 4px;
    padding: 12px;
    overflow-x: auto;
    page-break-inside: avoid;
    margin: 1em 0;
}

pre code {
    background: none;
    padding: 0;
    color: #333;
    font-size: 8pt;
}

blockquote {
    border-left: 4px solid #3949ab;
    padding-left: 1em;
    margin: 1em 0;
    color: #666;
    font-style: italic;
}

table {
    width: 100%;
    border-collapse: collapse;
    margin: 1em 0;
    page-break-inside: avoid;
}

table th {
    background-color: #1a237e;
    color: white;
    padding: 10px;
    text-align: left;
    font-weight: bold;
    border: 1px solid #000;
}

table td {
    padding: 8px;
    border: 1px solid #ddd;
}

table tr:nth-child(even) {
    background-color: #f9f9f9;
}

table tr:hover {
    background-color: #f5f5f5;
}

hr {
    border: none;
    border-top: 2px solid #ddd;
    margin: 2em 0;
}

a {
    color: #3949ab;
    text-decoration: none;
}

a:hover {
    text-decoration: underline;
}

.header {
    text-align: center;
    margin-bottom: 2em;
    padding-bottom: 1em;
    border-bottom: 3px solid #1a237e;
}

.header h1 {
    border: none;
    margin: 0;
    padding: 0;
}

.footer {
    margin-top: 3em;
    padding-top: 1em;
    border-top: 1px solid #ddd;
    text-align: center;
    font-size: 9pt;
    color: #666;
}

.toc {
    background-color: #f9f9f9;
    border: 1px solid #ddd;
    border-radius: 4px;
    padding: 1em;
    margin: 2em 0;
    page-break-inside: avoid;
}

.toc ul {
    list-style: none;
    padding-left: 0;
}

.toc li {
    margin: 0.3em 0;
    padding-left: 1em;
}

.toc a {
    color: #3949ab;
}

.checkbox-list {
    list-style: none;
    padding-left: 0;
}

.checkbox-list li {
    padding-left: 1.5em;
    position: relative;
}

.checkbox-list li:before {
    content: "☐";
    position: absolute;
    left: 0;
    color: #3949ab;
    font-size: 1.2em;
}

.alert {
    padding: 12px;
    margin: 1em 0;
    border-radius: 4px;
    border-left: 4px solid #ff9800;
    background-color: #fff3e0;
    page-break-inside: avoid;
}

.alert.warning {
    border-left-color: #ff9800;
    background-color: #fff3e0;
}

.alert.info {
    border-left-color: #2196f3;
    background-color: #e3f2fd;
}

.alert.success {
    border-left-color: #4caf50;
    background-color: #e8f5e9;
}

@media print {
    .page-break {
        page-break-before: always;
    }
}
"""


def markdown_to_html(md_content: str) -> str:
    """Convert markdown content to HTML"""
    # Configure markdown extensions
    md = markdown.Markdown(extensions=[
        'extra',  # Tables, fenced code blocks, etc.
        'toc',    # Table of contents
        'nl2br',  # Newline to <br>
        'sane_lists',  # Better list handling
    ])
    
    # Convert markdown to HTML
    html_content = md.convert(md_content)
    
    # Get table of contents
    toc = md.toc if hasattr(md, 'toc') else ""
    
    # Enhance HTML with custom classes and formatting
    html_content = enhance_html(html_content)
    
    return html_content, toc


def enhance_html(html: str) -> str:
    """Enhance HTML with custom classes and formatting"""
    # Convert checkbox lists
    html = re.sub(r'- \[ \]', '<span class="checkbox">☐</span>', html)
    html = re.sub(r'- \[x\]', '<span class="checkbox">☑</span>', html)
    
    # Add page breaks before major sections
    html = html.replace('<h1>', '<div class="page-break"></div><h1>')
    
    return html


def create_html_document(html_content: str, toc: str, title: str) -> str:
    """Create complete HTML document with CSS"""
    toc_html = f'<div class="toc"><h3>İçindekiler</h3>{toc}</div>' if toc else ''
    
    return f"""<!DOCTYPE html>
<html lang="tr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>{PDF_CSS}</style>
</head>
<body>
    <div class="header">
        <h1>{title}</h1>
        <p class="date">DataCop Enterprise Platform - {datetime.now().strftime('%d.%m.%Y')}</p>
    </div>
    {toc_html}
    <div class="content">
        {html_content}
    </div>
    <div class="footer">
        <p>DataCop Enterprise Platform © {datetime.now().year}</p>
        <p>Production Installation Guide v1.0</p>
    </div>
</body>
</html>"""


def convert_markdown_to_pdf(md_file: str, pdf_file: str = None):
    """Convert markdown file to PDF"""
    # Read markdown file
    md_path = Path(md_file)
    if not md_path.exists():
        print(f"Error: File not found: {md_file}")
        sys.exit(1)
    
    with open(md_path, 'r', encoding='utf-8') as f:
        md_content = f.read()
    
    # Convert to HTML
    html_content, toc = markdown_to_html(md_content)
    
    # Get title from first h1 or filename
    title_match = re.search(r'^#\s+(.+)$', md_content, re.MULTILINE)
    title = title_match.group(1) if title_match else md_path.stem
    
    # Create HTML document
    html_doc = create_html_document(html_content, toc, title)
    
    # Determine output file
    if pdf_file is None:
        pdf_file = md_path.with_suffix('.pdf').as_posix()
    
    # Convert to PDF if weasyprint is available
    if WEASYPRINT_AVAILABLE:
        try:
            html = HTML(string=html_doc)
            css = CSS(string=PDF_CSS)
            html.write_pdf(pdf_file, stylesheets=[css])
            print(f"✓ PDF created successfully: {pdf_file}")
        except Exception as e:
            print(f"Error creating PDF: {e}")
            print(f"Falling back to HTML output...")
            html_file = pdf_file.replace('.pdf', '.html')
            with open(html_file, 'w', encoding='utf-8') as f:
                f.write(html_doc)
            print(f"✓ HTML saved: {html_file}")
            print(f"  You can open this HTML file in a browser and print to PDF")
    else:
        # Save as HTML
        html_file = pdf_file.replace('.pdf', '.html')
        with open(html_file, 'w', encoding='utf-8') as f:
            f.write(html_doc)
        print(f"⚠ weasyprint not available. HTML saved: {html_file}")
        print(f"  To generate PDF, install weasyprint: pip3 install weasyprint")
        print(f"  Or open {html_file} in a browser and print to PDF")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 markdown_to_pdf.py <markdown_file> [output_pdf_file]")
        sys.exit(1)
    
    md_file = sys.argv[1]
    pdf_file = sys.argv[2] if len(sys.argv) > 2 else None
    
    convert_markdown_to_pdf(md_file, pdf_file)

