#!/usr/bin/env python3
"""
Simple Markdown to PDF Converter
Converts markdown files to beautifully formatted HTML/PDF documents
"""
import sys
import re
import os
from pathlib import Path
from datetime import datetime

# CSS for beautiful formatting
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
    font-family: 'DejaVu Sans', 'Arial', sans-serif;
    font-size: 10pt;
    line-height: 1.6;
    color: #333;
    background: white;
    max-width: 100%;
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

hr {
    border: none;
    border-top: 2px solid #ddd;
    margin: 2em 0;
}

a {
    color: #3949ab;
    text-decoration: none;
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
}

.checkbox-list li:before {
    content: "☐ ";
    color: #3949ab;
    font-size: 1.2em;
}
"""


def markdown_to_html(md_content: str) -> str:
    """Convert markdown content to HTML using simple regex-based parsing"""
    html = md_content
    
    # Headers
    html = re.sub(r'^### (.*?)$', r'<h3>\1</h3>', html, flags=re.MULTILINE)
    html = re.sub(r'^## (.*?)$', r'<h2>\1</h2>', html, flags=re.MULTILINE)
    html = re.sub(r'^# (.*?)$', r'<h1>\1</h1>', html, flags=re.MULTILINE)
    
    # Code blocks
    html = re.sub(r'```(\w+)?\n(.*?)```', r'<pre><code>\2</code></pre>', html, flags=re.DOTALL)
    
    # Inline code
    html = re.sub(r'`([^`]+)`', r'<code>\1</code>', html)
    
    # Bold and italic
    html = re.sub(r'\*\*\*(.*?)\*\*\*', r'<strong><em>\1</em></strong>', html)
    html = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', html)
    html = re.sub(r'\*(.*?)\*', r'<em>\1</em>', html)
    
    # Links
    html = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', html)
    
    # Lists (unordered)
    html = re.sub(r'^- (.*?)$', r'<li>\1</li>', html, flags=re.MULTILINE)
    html = re.sub(r'(<li>.*?</li>)', r'<ul>\1</ul>', html, flags=re.DOTALL)
    
    # Checkbox lists
    html = re.sub(r'- \[ \] (.*?)$', r'<li class="checkbox-item">☐ \1</li>', html, flags=re.MULTILINE)
    html = re.sub(r'- \[x\] (.*?)$', r'<li class="checkbox-item">☑ \1</li>', html, flags=re.MULTILINE)
    
    # Horizontal rules
    html = re.sub(r'^---$', r'<hr>', html, flags=re.MULTILINE)
    
    # Tables (simple table parsing)
    lines = html.split('\n')
    in_table = False
    table_html = []
    result_lines = []
    
    for line in lines:
        if '|' in line and line.strip().startswith('|'):
            if not in_table:
                in_table = True
                table_html = ['<table>']
            # Parse table row
            cells = [cell.strip() for cell in line.split('|')[1:-1]]
            if all(c.startswith('-') for c in cells):
                # Header separator, skip
                continue
            # Determine if header (first row in table)
            if len(table_html) == 1:
                row_html = '<tr>' + ''.join(f'<th>{cell}</th>' for cell in cells) + '</tr>'
                table_html.append('<thead>' + row_html + '</thead><tbody>')
            else:
                row_html = '<tr>' + ''.join(f'<td>{cell}</td>' for cell in cells) + '</tr>'
                table_html.append(row_html)
        else:
            if in_table:
                table_html.append('</tbody></table>')
                result_lines.append(''.join(table_html))
                table_html = []
                in_table = False
            result_lines.append(line)
    
    if in_table:
        table_html.append('</tbody></table>')
        result_lines.append(''.join(table_html))
    
    html = '\n'.join(result_lines)
    
    # Wrap paragraphs (lines that are not already HTML tags)
    paragraphs = []
    for line in html.split('\n'):
        line = line.strip()
        if not line:
            continue
        if not re.match(r'^<[a-z]', line) and not line.startswith('</'):
            if not paragraphs or paragraphs[-1].endswith('</p>'):
                paragraphs.append(f'<p>{line}')
            else:
                paragraphs[-1] += ' ' + line
        else:
            if paragraphs and not paragraphs[-1].endswith('</p>'):
                paragraphs[-1] += '</p>'
            paragraphs.append(line)
    
    if paragraphs and not paragraphs[-1].endswith('</p>'):
        paragraphs[-1] += '</p>'
    
    html = '\n'.join(paragraphs)
    
    return html


def create_html_document(html_content: str, title: str) -> str:
    """Create complete HTML document with CSS"""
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
    <div class="content">
        {html_content}
    </div>
    <div class="footer">
        <p>DataCop Enterprise Platform © {datetime.now().year}</p>
        <p>Production Installation Guide v1.0</p>
    </div>
</body>
</html>"""


def convert_markdown_to_html(md_file: str, html_file: str):
    """Convert markdown file to HTML"""
    # Read markdown file
    md_path = Path(md_file)
    if not md_path.exists():
        print(f"Error: File not found: {md_file}")
        sys.exit(1)
    
    with open(md_path, 'r', encoding='utf-8') as f:
        md_content = f.read()
    
    # Convert to HTML
    html_content = markdown_to_html(md_content)
    
    # Get title from first h1 or filename
    title_match = re.search(r'^#\s+(.+)$', md_content, re.MULTILINE)
    title = title_match.group(1) if title_match else md_path.stem
    
    # Create HTML document
    html_doc = create_html_document(html_content, title)
    
    # Save HTML file
    with open(html_file, 'w', encoding='utf-8') as f:
        f.write(html_doc)
    
    print(f"✓ HTML created successfully: {html_file}")
    print(f"\nTo convert to PDF:")
    print(f"  1. Open {html_file} in a web browser")
    print(f"  2. Press Ctrl+P (or Cmd+P on Mac)")
    print(f"  3. Select 'Save as PDF' as the destination")
    print(f"  4. Click 'Save'")
    print(f"\nAlternatively, install weasyprint:")
    print(f"  pip3 install weasyprint")
    print(f"  (May require system packages: cairo, pango, gdk-pixbuf)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 markdown_to_pdf_simple.py <markdown_file> [output_html_file]")
        sys.exit(1)
    
    md_file = sys.argv[1]
    html_file = sys.argv[2] if len(sys.argv) > 2 else md_file.replace('.md', '.html')
    
    convert_markdown_to_html(md_file, html_file)

