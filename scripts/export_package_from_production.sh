#!/bin/bash
#
# Export Python Package from Production Container
# Helper script to export packages that failed to download from PyPI
#
# Usage:
#   ./scripts/export_package_from_production.sh PACKAGE_NAME [VERSION] [CONTAINER_NAME]
#
# Example:
#   ./scripts/export_package_from_production.sh weasyprint 67.0 fastapi-backend
#   ./scripts/export_package_from_production.sh weasyprint  # Uses installed version
#

set -euo pipefail

PACKAGE_NAME="${1:-}"
VERSION="${2:-}"
CONTAINER_NAME="${3:-fastapi-backend}"
OFFLINE_DEPS_DIR="${4:-deployment_packages/DttAdvance-latest-offline-full}"

# Colors
if [ -t 1 ]; then
    RED='\033[0;31m'
    GREEN='\033[0;32m'
    YELLOW='\033[1;33m'
    BLUE='\033[0;34m'
    NC='\033[0m'
else
    RED=""
    GREEN=""
    YELLOW=""
    BLUE=""
    NC=""
fi

log() {
    echo -e "${BLUE}[$(date +'%Y-%m-%d %H:%M:%S')]${NC} $1"
}

error() {
    echo -e "${RED}❌ ERROR:${NC} $1"
    exit 1
}

warning() {
    echo -e "${YELLOW}⚠️  WARNING:${NC} $1"
}

success() {
    echo -e "${GREEN}✅${NC} $1"
}

info() {
    echo -e "${BLUE}ℹ️${NC} $1"
}

# Check prerequisites
check_prerequisites() {
    if [ -z "$PACKAGE_NAME" ]; then
        error "Package name is required. Usage: $0 PACKAGE_NAME [VERSION] [CONTAINER_NAME]"
    fi
    
    if ! command -v docker &> /dev/null; then
        error "Docker is not installed or not in PATH"
    fi
    
    if ! docker ps --format '{{.Names}}' | grep -q "^${CONTAINER_NAME}$"; then
        error "Container '${CONTAINER_NAME}' is not running"
    fi
}

# Get installed version
get_installed_version() {
    local version
    version=$(docker compose exec -T "${CONTAINER_NAME}" pip show "${PACKAGE_NAME}" 2>/dev/null | grep "^Version:" | cut -d' ' -f2 || echo "")
    
    if [ -z "$version" ]; then
        error "Package '${PACKAGE_NAME}' is not installed in container '${CONTAINER_NAME}'"
    fi
    
    echo "$version"
}

# Export package
export_package() {
    local package_spec="${PACKAGE_NAME}"
    if [ -n "$VERSION" ]; then
        package_spec="${PACKAGE_NAME}==${VERSION}"
    else
        local installed_version=$(get_installed_version)
        package_spec="${PACKAGE_NAME}==${installed_version}"
        info "Using installed version: ${installed_version}"
    fi
    
    log "Exporting ${package_spec} from container '${CONTAINER_NAME}'..."
    
    # Create temp directory in container
    local temp_dir="/tmp/package-export-$$"
    docker compose exec -T "${CONTAINER_NAME}" mkdir -p "${temp_dir}"
    
    # Download package (with dependencies)
    log "  → Downloading package..."
    if ! docker compose exec -T "${CONTAINER_NAME}" pip download --no-deps "${package_spec}" -d "${temp_dir}" 2>/dev/null; then
        warning "Failed to download ${package_spec}, trying with dependencies..."
        docker compose exec -T "${CONTAINER_NAME}" pip download "${package_spec}" -d "${temp_dir}" 2>/dev/null || {
            error "Failed to download ${package_spec}"
        }
    fi
    
    # Ensure target directory exists
    mkdir -p "${OFFLINE_DEPS_DIR}/python-packages"
    
    # Copy package files from container
    log "  → Copying package files..."
    docker compose cp "${CONTAINER_NAME}:${temp_dir}/" "${OFFLINE_DEPS_DIR}/python-packages/" 2>/dev/null || {
        # Alternative method: use docker cp directly
        local container_id=$(docker ps --filter "name=${CONTAINER_NAME}" --format "{{.ID}}")
        docker cp "${container_id}:${temp_dir}/" "${OFFLINE_DEPS_DIR}/python-packages/" || {
            error "Failed to copy package files from container"
        }
    }

    # pip --find-links expects wheels in the directory root; docker cp may leave a nested folder
    local pkg_root="${OFFLINE_DEPS_DIR}/python-packages"
    if [ -d "${pkg_root}" ]; then
        find "${pkg_root}" -mindepth 2 -type f \( -name '*.whl' -o -name '*.tar.gz' \) 2>/dev/null | while read -r f; do
            local base
            base=$(basename "$f")
            if [ ! -e "${pkg_root}/${base}" ]; then
                mv "$f" "${pkg_root}/" 2>/dev/null || true
            fi
        done
        find "${pkg_root}" -mindepth 1 -type d -empty -delete 2>/dev/null || true
    fi
    
    # Cleanup temp directory in container
    docker compose exec -T "${CONTAINER_NAME}" rm -rf "${temp_dir}" 2>/dev/null || true
    
    # List exported files
    local pat_underscore="${PACKAGE_NAME//-/_}"
    local exported_files
    exported_files=$(find "${OFFLINE_DEPS_DIR}/python-packages" -maxdepth 1 -type f \( -name '*.whl' -o -name '*.tar.gz' \) 2>/dev/null | while read -r f; do
        case "$(basename "$f")" in *"${pat_underscore}"*|*"${PACKAGE_NAME}"*) echo "$f";; esac
    done | head -5)
    if [ -n "$exported_files" ]; then
        success "Package exported successfully"
        info "Exported files:"
        echo "$exported_files" | while read -r file; do
            info "  - $(basename "$file")"
        done
    else
        warning "Package files not found in target directory"
    fi
}

# Main function
main() {
    log "=== Export Package from Production ==="
    log "Package: ${PACKAGE_NAME}"
    log "Container: ${CONTAINER_NAME}"
    echo ""
    
    check_prerequisites
    export_package
    
    echo ""
    success "Package export completed!"
    info "Package files are in: ${OFFLINE_DEPS_DIR}/python-packages/"
    info "You can now recreate the offline dependencies package"
}

# Run main
main

