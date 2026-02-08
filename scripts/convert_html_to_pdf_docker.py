#!/usr/bin/env python3
"""
Convert HTML to PDF using Docker container (backend has weasyprint)
"""
import sys
import subprocess
from pathlib import Path

def convert_html_to_pdf_docker(html_file: str, pdf_file: str, container_name: str = "fastapi-backend"):
    """Convert HTML to PDF using Docker container"""
    html_path = Path(html_file).resolve()
    pdf_path = Path(pdf_file).resolve()
    
    # Check if container is running
    result = subprocess.run(
        ["docker", "ps", "--format", "{{.Names}}"],
        capture_output=True,
        text=True
    )
    
    containers = result.stdout.strip().split('\n')
    container_found = False
    for container in containers:
        if container_name in container or "backend" in container:
            container_name = container
            container_found = True
            break
    
    if not container_found:
        print(f"Error: Container '{container_name}' not found or not running")
        print(f"Available containers: {containers}")
        return False
    
    # Python script to convert HTML to PDF
    python_script = f"""
import sys
from pathlib import Path
from weasyprint import HTML, CSS

html_file = '{html_path}'
pdf_file = '{pdf_path}'

try:
    with open(html_file, 'r', encoding='utf-8') as f:
        html_content = f.read()
    
    html = HTML(string=html_content, base_url=str(Path(html_file).parent))
    html.write_pdf(pdf_file)
    print(f"✓ PDF created: {{pdf_file}}")
except Exception as e:
    print(f"Error: {{e}}", file=sys.stderr)
    sys.exit(1)
"""
    
    # Copy HTML file to container
    print(f"Copying HTML file to container...")
    subprocess.run(
        ["docker", "cp", str(html_path), f"{container_name}:/tmp/guide.html"],
        check=True
    )
    
    # Run Python script in container
    print(f"Converting HTML to PDF in container...")
    python_script_fixed = python_script.replace(str(html_path), "/tmp/guide.html").replace(str(pdf_path), "/tmp/guide.pdf")
    result = subprocess.run(
        ["docker", "exec", container_name, "python3", "-c", python_script_fixed],
        capture_output=True,
        text=True
    )
    
    if result.returncode != 0:
        print(f"Error: {result.stderr}")
        return False
    
    # Copy PDF from container
    print(f"Copying PDF from container...")
    subprocess.run(
        ["docker", "cp", f"{container_name}:/tmp/guide.pdf", str(pdf_path)],
        check=True
    )
    
    # Cleanup
    subprocess.run(
        ["docker", "exec", container_name, "rm", "-f", "/tmp/guide.html", "/tmp/guide.pdf"],
        check=False
    )
    
    print(f"✓ PDF created successfully: {pdf_file}")
    return True


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python3 convert_html_to_pdf_docker.py <html_file> <pdf_file> [container_name]")
        sys.exit(1)
    
    html_file = sys.argv[1]
    pdf_file = sys.argv[2]
    container_name = sys.argv[3] if len(sys.argv) > 3 else "fastapi-backend"
    
    success = convert_html_to_pdf_docker(html_file, pdf_file, container_name)
    sys.exit(0 if success else 1)

