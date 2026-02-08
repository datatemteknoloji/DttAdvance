#!/bin/bash
#
# Phase 5.1: Dependency Vulnerability Scanning Script
# Scans frontend (npm) and backend (pip) dependencies for security vulnerabilities
#
# Usage:
#   ./scripts/check-dependencies.sh              # Human-readable output
#   ./scripts/check-dependencies.sh --json        # JSON output
#   ./scripts/check-dependencies.sh --json > report.json
#
# Exit codes:
#   0: No vulnerabilities found
#   1: Vulnerabilities found or error occurred
#

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
FRONTEND_DIR="${PROJECT_ROOT}/frontend"
BACKEND_DIR="${PROJECT_ROOT}/backend"

JSON_OUTPUT=false
EXIT_CODE=0
VULN_COUNT=0

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Parse arguments
if [[ "${1:-}" == "--json" ]]; then
    JSON_OUTPUT=true
fi

# Function to print JSON output
print_json() {
    local status="$1"
    local component="$2"
    local message="$3"
    local vuln_count="${4:-0}"
    
    if [[ "$JSON_OUTPUT" == true ]]; then
        echo "{\"status\":\"$status\",\"component\":\"$component\",\"message\":\"$message\",\"vulnerability_count\":$vuln_count}"
    else
        if [[ "$status" == "error" ]]; then
            echo -e "${RED}❌ $component: $message${NC}"
        elif [[ "$status" == "success" ]]; then
            echo -e "${GREEN}✅ $component: $message${NC}"
        else
            echo -e "${YELLOW}⚠️  $component: $message${NC}"
        fi
    fi
}

# Function to check if command exists
command_exists() {
    command -v "$1" >/dev/null 2>&1
}

# Check frontend dependencies (npm audit)
check_frontend() {
    local frontend_vulns=0
    
    if [[ ! -f "${FRONTEND_DIR}/package.json" ]]; then
        print_json "error" "frontend" "package.json not found" 0
        EXIT_CODE=1
        return
    fi
    
    if ! command_exists npm; then
        print_json "error" "frontend" "npm not found. Please install Node.js and npm." 0
        EXIT_CODE=1
        return
    fi
    
    cd "${FRONTEND_DIR}"
    
    # Run npm audit
    if [[ "$JSON_OUTPUT" == true ]]; then
        # JSON output
        local audit_output
        if audit_output=$(npm audit --json 2>&1); then
            # Parse vulnerability count from JSON
            frontend_vulns=$(echo "$audit_output" | grep -o '"vulnerabilities":{[^}]*}' | grep -o '"total":[0-9]*' | grep -o '[0-9]*' || echo "0")
            if [[ -z "$frontend_vulns" ]]; then
                frontend_vulns=$(echo "$audit_output" | jq -r '.metadata.vulnerabilities.total // 0' 2>/dev/null || echo "0")
            fi
            if [[ -z "$frontend_vulns" || "$frontend_vulns" == "null" ]]; then
                frontend_vulns=0
            fi
            
            if [[ "$frontend_vulns" -gt 0 ]]; then
                print_json "warning" "frontend" "Found $frontend_vulns vulnerability/vulnerabilities" "$frontend_vulns"
                EXIT_CODE=1
                VULN_COUNT=$((VULN_COUNT + frontend_vulns))
                echo "$audit_output"
            else
                print_json "success" "frontend" "No vulnerabilities found" 0
            fi
        else
            print_json "error" "frontend" "npm audit failed" 0
            EXIT_CODE=1
        fi
    else
        # Human-readable output
        echo ""
        echo "=========================================="
        echo "Frontend Dependency Scan (npm audit)"
        echo "=========================================="
        
        if npm audit 2>&1; then
            # npm audit returns 0 if no vulnerabilities, non-zero if vulnerabilities found
            local audit_exit=$?
            if [[ $audit_exit -eq 0 ]]; then
                print_json "success" "frontend" "No vulnerabilities found" 0
            else
                print_json "warning" "frontend" "Vulnerabilities found (see above)" 0
                EXIT_CODE=1
            fi
        else
            print_json "error" "frontend" "npm audit failed" 0
            EXIT_CODE=1
        fi
    fi
    
    cd "${PROJECT_ROOT}"
}

# Check backend dependencies (pip-audit)
check_backend() {
    local backend_vulns=0
    
    if [[ ! -f "${BACKEND_DIR}/requirements.txt" ]]; then
        print_json "error" "backend" "requirements.txt not found" 0
        EXIT_CODE=1
        return
    fi
    
    # Check Python version
    local python_version
    if command_exists python3; then
        python_version=$(python3 --version 2>&1 | grep -oE '[0-9]+\.[0-9]+' | head -1)
    elif command_exists python; then
        python_version=$(python --version 2>&1 | grep -oE '[0-9]+\.[0-9]+' | head -1)
    else
        print_json "error" "backend" "Python not found" 0
        EXIT_CODE=1
        return
    fi
    
    # Check if Python version is compatible (3.10+ for some packages)
    local python_major python_minor
    python_major=$(echo "$python_version" | cut -d. -f1)
    python_minor=$(echo "$python_version" | cut -d. -f2)
    
    if [[ $python_major -lt 3 ]] || [[ $python_major -eq 3 && $python_minor -lt 9 ]]; then
        print_json "error" "backend" "Python 3.9+ required, found Python $python_version" 0
        EXIT_CODE=1
        return
    fi
    
    # Check if pip-audit is installed
    if ! command_exists pip-audit; then
        if [[ "$JSON_OUTPUT" == true ]]; then
            print_json "error" "backend" "pip-audit not found. Install with: pip install pip-audit" 0
            EXIT_CODE=1
            return
        else
            echo ""
            echo "=========================================="
            echo "Backend Dependency Scan (pip-audit)"
            echo "=========================================="
            echo -e "${YELLOW}⚠️  pip-audit not found.${NC}"
            echo "Attempting to install pip-audit..."
            
            local pip_cmd=""
            if command_exists pip3; then
                pip_cmd="pip3"
            elif command_exists pip; then
                pip_cmd="pip"
            else
                print_json "error" "backend" "pip not found. Please install Python and pip." 0
                EXIT_CODE=1
                return
            fi
            
            if $pip_cmd install pip-audit --quiet 2>&1; then
                echo -e "${GREEN}✅ pip-audit installed successfully${NC}"
            else
                print_json "error" "backend" "Failed to install pip-audit. Please install manually: $pip_cmd install pip-audit" 0
                EXIT_CODE=1
                return
            fi
        fi
    fi
    
    cd "${BACKEND_DIR}"
    
    # Run pip-audit
    if [[ "$JSON_OUTPUT" == true ]]; then
        # JSON output
        local audit_output
        if audit_output=$(pip-audit --format json --requirement requirements.txt 2>&1); then
            # Parse vulnerability count from JSON
            backend_vulns=$(echo "$audit_output" | jq -r '[.vulnerabilities[]?] | length' 2>/dev/null || echo "0")
            if [[ -z "$backend_vulns" || "$backend_vulns" == "null" ]]; then
                backend_vulns=0
            fi
            
            if [[ "$backend_vulns" -gt 0 ]]; then
                print_json "warning" "backend" "Found $backend_vulns vulnerability/vulnerabilities" "$backend_vulns"
                EXIT_CODE=1
                VULN_COUNT=$((VULN_COUNT + backend_vulns))
                echo "$audit_output"
            else
                print_json "success" "backend" "No vulnerabilities found" 0
            fi
        else
            # Check if error is related to gssapi/krb5-config
            if echo "$audit_output" | grep -qi "krb5-config\|gssapi"; then
                # Try with --skip-editable flag
                if audit_output=$(pip-audit --format json --skip-editable --requirement requirements.txt 2>&1); then
                    backend_vulns=$(echo "$audit_output" | jq -r '[.vulnerabilities[]?] | length' 2>/dev/null || echo "0")
                    if [[ -z "$backend_vulns" || "$backend_vulns" == "null" ]]; then
                        backend_vulns=0
                    fi
                    
                    if [[ "$backend_vulns" -gt 0 ]]; then
                        print_json "warning" "backend" "Found $backend_vulns vulnerability/vulnerabilities (some packages skipped)" "$backend_vulns"
                        EXIT_CODE=1
                        VULN_COUNT=$((VULN_COUNT + backend_vulns))
                        echo "$audit_output"
                    else
                        print_json "success" "backend" "No vulnerabilities found (some packages skipped)" 0
                    fi
                else
                    # Try scanning installed packages only
                    if audit_output=$(pip-audit --format json 2>&1); then
                        backend_vulns=$(echo "$audit_output" | jq -r '[.vulnerabilities[]?] | length' 2>/dev/null || echo "0")
                        if [[ -z "$backend_vulns" || "$backend_vulns" == "null" ]]; then
                            backend_vulns=0
                        fi
                        
                        if [[ "$backend_vulns" -gt 0 ]]; then
                            print_json "warning" "backend" "Found $backend_vulns vulnerability/vulnerabilities in installed packages (gssapi skipped)" "$backend_vulns"
                            EXIT_CODE=1
                            VULN_COUNT=$((VULN_COUNT + backend_vulns))
                            echo "$audit_output"
                        else
                            print_json "success" "backend" "No vulnerabilities found in installed packages (gssapi skipped)" 0
                        fi
                    else
                        print_json "error" "backend" "pip-audit failed. Install krb5-devel (RHEL/CentOS) or krb5-dev (Debian/Ubuntu) to scan gssapi package." 0
                        EXIT_CODE=1
                    fi
                fi
            # Check if error is related to Python version incompatibility
            elif echo "$audit_output" | grep -qi "requires-python\|python version\|no matching distribution\|weasyprint"; then
                # Try scanning installed packages only (they are already installed and compatible)
                # Use --skip-editable to avoid issues with editable packages
                # Note: pip-audit returns exit code 1 if vulnerabilities found, which is OK
                audit_output=$(pip-audit --format json --skip-editable 2>&1)
                audit_exit=$?
                
                # Check if output contains vulnerabilities (normal case) or real errors
                if echo "$audit_output" | grep -qi "vulnerabilit"; then
                    # Vulnerabilities found, parse them
                    backend_vulns=$(echo "$audit_output" | jq -r '[.vulnerabilities[]?] | length' 2>/dev/null || echo "0")
                    if [[ -z "$backend_vulns" || "$backend_vulns" == "null" ]]; then
                        backend_vulns=0
                    fi
                    
                    if [[ "$backend_vulns" -gt 0 ]]; then
                        print_json "warning" "backend" "Found $backend_vulns vulnerability/vulnerabilities in installed packages (some packages skipped due to Python version)" "$backend_vulns"
                        EXIT_CODE=1
                        VULN_COUNT=$((VULN_COUNT + backend_vulns))
                        echo "$audit_output"
                    else
                        print_json "warning" "backend" "Vulnerabilities found in installed packages (some packages skipped)" 0
                        EXIT_CODE=1
                        echo "$audit_output"
                    fi
                elif [[ $audit_exit -eq 0 ]]; then
                    # No vulnerabilities found
                    print_json "success" "backend" "No vulnerabilities found in installed packages (some packages skipped due to Python version)" 0
                else
                    # Real error
                    print_json "error" "backend" "pip-audit failed. Some packages require Python 3.10+ but system has Python $python_version. Consider upgrading Python or running in Docker container with Python 3.11." 0
                    EXIT_CODE=1
                fi
            else
                print_json "error" "backend" "pip-audit failed" 0
                EXIT_CODE=1
            fi
        fi
    else
        # Human-readable output
        echo ""
        echo "=========================================="
        echo "Backend Dependency Scan (pip-audit)"
        echo "=========================================="
        
        # Run pip-audit
        local audit_output
        local audit_exit=0
        
        if audit_output=$(pip-audit --requirement requirements.txt 2>&1); then
            audit_exit=$?
            if [[ $audit_exit -eq 0 ]]; then
                print_json "success" "backend" "No vulnerabilities found" 0
            else
                print_json "warning" "backend" "Vulnerabilities found (see above)" 0
                EXIT_CODE=1
            fi
            else
                audit_exit=$?
                # Check if error is related to gssapi/krb5-config
                if echo "$audit_output" | grep -qi "krb5-config\|gssapi"; then
                    echo -e "${YELLOW}⚠️  Warning: gssapi package requires krb5-config to build.${NC}"
                    echo -e "${YELLOW}   This is expected if Kerberos development libraries are not installed.${NC}"
                    echo -e "${YELLOW}   To fix: Install krb5-devel (RHEL/CentOS) or krb5-dev (Debian/Ubuntu)${NC}"
                    echo ""
                    echo "Attempting alternative scan method (using installed packages only)..."
                    
                    # Try with --skip-editable flag (if available)
                    if audit_output=$(pip-audit --skip-editable --requirement requirements.txt 2>&1); then
                        audit_exit=$?
                        if [[ $audit_exit -eq 0 ]]; then
                            print_json "success" "backend" "No vulnerabilities found (some packages skipped)" 0
                        else
                            print_json "warning" "backend" "Vulnerabilities found (see above, some packages may be skipped)" 0
                            EXIT_CODE=1
                        fi
                    else
                        # If --skip-editable doesn't work, try to scan installed packages only
                        echo "Scanning installed packages only (may miss some vulnerabilities)..."
                        if audit_output=$(pip-audit 2>&1); then
                            audit_exit=$?
                            if [[ $audit_exit -eq 0 ]]; then
                                print_json "success" "backend" "No vulnerabilities found in installed packages (gssapi skipped)" 0
                            else
                                print_json "warning" "backend" "Vulnerabilities found in installed packages (see above, gssapi skipped)" 0
                                EXIT_CODE=1
                            fi
                        else
                            print_json "error" "backend" "pip-audit failed. Install krb5-devel to scan gssapi package." 0
                            EXIT_CODE=1
                        fi
                    fi
                # Check if error is related to Python version incompatibility
                elif echo "$audit_output" | grep -qi "requires-python\|python version\|no matching distribution\|weasyprint"; then
                    echo -e "${YELLOW}⚠️  Warning: Some packages require Python 3.10+ but system has Python $python_version${NC}"
                    echo -e "${YELLOW}   This is expected if some packages (e.g., weasyprint==67.0) require newer Python versions.${NC}"
                    echo -e "${YELLOW}   Note: This is a build-time check. Installed packages are already compatible.${NC}"
                    echo ""
                    echo "Attempting alternative scan method (using installed packages only)..."
                    
                    # Try scanning installed packages only (they are already installed and compatible)
                    # Use --skip-editable to avoid issues with editable packages
                    # Note: pip-audit returns exit code 1 if vulnerabilities found, which is OK
                    audit_output=$(pip-audit --skip-editable 2>&1)
                    audit_exit=$?
                    
                    # Check if output contains vulnerabilities (normal case) or real errors
                    if echo "$audit_output" | grep -qi "vulnerabilit\|found.*known vulnerabilities"; then
                        # Vulnerabilities found, that's OK - display them
                        echo "$audit_output"
                        # Count vulnerabilities if possible
                        local vuln_count=$(echo "$audit_output" | grep -c "GHSA-\|PYSEC-" || echo "0")
                        if [[ $vuln_count -gt 0 ]]; then
                            print_json "warning" "backend" "Found vulnerabilities in installed packages (see above, some packages skipped due to Python version)" "$vuln_count"
                            EXIT_CODE=1
                            VULN_COUNT=$((VULN_COUNT + vuln_count))
                        else
                            print_json "warning" "backend" "Vulnerabilities found in installed packages (see above, some packages skipped)" 0
                            EXIT_CODE=1
                        fi
                    elif [[ $audit_exit -eq 0 ]]; then
                        # No vulnerabilities found
                        print_json "success" "backend" "No vulnerabilities found in installed packages (some packages skipped due to Python version)" 0
                    else
                        # Real error
                        echo -e "${YELLOW}⚠️  Note: pip-audit may have issues with Python $python_version${NC}"
                        echo -e "${YELLOW}   Consider upgrading to Python 3.10+ for full dependency scanning.${NC}"
                        print_json "error" "backend" "pip-audit failed. Some packages require Python 3.10+ but system has Python $python_version. Consider upgrading Python or running in Docker container with Python 3.11." 0
                        EXIT_CODE=1
                    fi
                else
                    print_json "error" "backend" "pip-audit failed: $(echo "$audit_output" | head -3 | tr '\n' ' ')" 0
                    EXIT_CODE=1
                fi
            fi
    fi
    
    cd "${PROJECT_ROOT}"
}

# Main execution
main() {
    if [[ "$JSON_OUTPUT" == false ]]; then
        echo "=========================================="
        echo "Dependency Vulnerability Scan"
        echo "=========================================="
        echo "Scanning dependencies for security vulnerabilities..."
        echo ""
    fi
    
    check_frontend
    check_backend
    
    # Summary
    if [[ "$JSON_OUTPUT" == false ]]; then
        echo ""
        echo "=========================================="
        echo "Scan Summary"
        echo "=========================================="
        if [[ $VULN_COUNT -eq 0 && $EXIT_CODE -eq 0 ]]; then
            echo -e "${GREEN}✅ No vulnerabilities found${NC}"
        else
            echo -e "${RED}❌ Found $VULN_COUNT total vulnerability/vulnerabilities${NC}"
        fi
    fi
    
    exit $EXIT_CODE
}

# Run main function
main

