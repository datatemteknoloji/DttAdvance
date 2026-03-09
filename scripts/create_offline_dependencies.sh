#!/bin/bash
#
# DataCop Enterprise Platform - Create Complete Offline Package
# Creates a single package with both code and all dependencies for offline installation
#
# Usage:
#   cd /datacop
#   chmod +x scripts/create_offline_dependencies.sh [VERSION] [TIMEOUT_SECONDS]
#
# Example:
#   ./scripts/create_offline_dependencies.sh v2.0.0 1800
#
# Output:
#   deployment_packages/DttAdvance-v2.0.0-offline-full.tar.gz (6-12GB)
#   Contains: code + scripts + docker-images + python-packages + npm-packages + binaries
#

set -euo pipefail

VERSION=${1:-"latest"}
TIMEOUT=${2:-1800}  # Default 30 dakika timeout
OUTPUT_DIR="deployment_packages"
PACKAGE_NAME="DttAdvance-${VERSION}"
FULL_PACKAGE_DIR="${OUTPUT_DIR}/${PACKAGE_NAME}-offline-full"
OFFLINE_DEPS_DIR="${FULL_PACKAGE_DIR}"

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

# Timeout function (flexible - returns exit code instead of exiting)
timeout_cmd() {
    timeout "${TIMEOUT}" "$@" || {
        local exit_code=$?
        if [ $exit_code -eq 124 ]; then
            echo -e "${RED}❌ Process timed out (${TIMEOUT} seconds)${NC}" >&2
        fi
        return $exit_code  # Return exit code instead of exiting
    }
}

log() {
    echo -e "${BLUE}[$(date +'%Y-%m-%d %H:%M:%S')]${NC} $1"
}

error() {
    echo -e "${RED}❌ ERROR:${NC} $1"
    exit 1
}

success() {
    echo -e "${GREEN}✅${NC} $1"
}

warning() {
    echo -e "${YELLOW}⚠️  WARNING:${NC} $1"
}

info() {
    echo -e "${BLUE}ℹ️${NC} $1"
}

# Check prerequisites
check_prerequisites() {
    log "Checking prerequisites..."
    
    # Check Docker
    if ! command -v docker &> /dev/null; then
        error "Docker is not installed or not in PATH"
    fi
    
    # Check docker-compose
    if ! command -v docker-compose &> /dev/null && ! docker compose version &> /dev/null; then
        error "Docker Compose is not installed or not in PATH"
    fi
    
    # Check pip
    if ! command -v pip3 &> /dev/null && ! command -v pip &> /dev/null; then
        error "pip is not installed or not in PATH"
    fi
    
    # Check npm
    if ! command -v npm &> /dev/null; then
        error "npm is not installed or not in PATH"
    fi
    
    # Check curl/wget
    if ! command -v curl &> /dev/null && ! command -v wget &> /dev/null; then
        error "curl or wget is required"
    fi
    
    success "Prerequisites check passed"
}

# Create output directory
create_output_dir() {
    log "Creating output directory..."
    
    # Remove old directory if exists
    if [ -d "${FULL_PACKAGE_DIR}" ]; then
        warning "Removing existing package directory..."
        rm -rf "${FULL_PACKAGE_DIR}"
    fi
    
    mkdir -p "${FULL_PACKAGE_DIR}"/{docker-images,python-packages,npm-packages,binaries}
    success "Output directory created: ${FULL_PACKAGE_DIR}"
}

# Copy deployment package content (code + scripts)
copy_deployment_content() {
    log "Copying deployment package content (code + scripts)..."
    
    local SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    local PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
    
    # Copy backend
    log "  → backend/"
    if command -v rsync &> /dev/null; then
        timeout_cmd rsync -a --exclude='__pycache__' --exclude='*.pyc' --exclude='.pytest_cache' --exclude='.coverage' --exclude='htmlcov' --exclude='test_*.py' --exclude='*.log' "${PROJECT_ROOT}/backend/" "${FULL_PACKAGE_DIR}/backend/" || error "Failed to copy backend"
    else
        timeout_cmd tar --exclude='__pycache__' --exclude='*.pyc' --exclude='.pytest_cache' --exclude='.coverage' --exclude='htmlcov' --exclude='test_*.py' --exclude='*.log' -cf - -C "${PROJECT_ROOT}" backend/ | tar -xf - -C "${FULL_PACKAGE_DIR}/" || error "Failed to copy backend"
    fi
    
    # Copy frontend
    log "  → frontend/"
    if command -v rsync &> /dev/null; then
        timeout_cmd rsync -a --exclude='node_modules' --exclude='.next' --exclude='out' --exclude='dist' --exclude='build' --exclude='*.log' --exclude='.pnp' --exclude='.pnp.js' "${PROJECT_ROOT}/frontend/" "${FULL_PACKAGE_DIR}/frontend/" || error "Failed to copy frontend"
    else
        timeout_cmd tar --exclude='node_modules' --exclude='.next' --exclude='out' --exclude='dist' --exclude='build' --exclude='*.log' --exclude='.pnp' --exclude='.pnp.js' -cf - -C "${PROJECT_ROOT}" frontend/ | tar -xf - -C "${FULL_PACKAGE_DIR}/" || error "Failed to copy frontend"
    fi
    
    # Copy docker
    log "  → docker/"
    if command -v rsync &> /dev/null; then
        timeout_cmd rsync -a --exclude='volumes' --exclude='containers' --exclude='rootfs' --exclude='buildkit' "${PROJECT_ROOT}/docker/" "${FULL_PACKAGE_DIR}/docker/" || error "Failed to copy docker"
    else
        timeout_cmd tar --exclude='volumes' --exclude='containers' --exclude='rootfs' --exclude='buildkit' -cf - -C "${PROJECT_ROOT}" docker/ | tar -xf - -C "${FULL_PACKAGE_DIR}/" || error "Failed to copy docker"
    fi
    
    # Copy docker-compose.yml
    log "  → docker-compose.yml"
    cp "${PROJECT_ROOT}/docker-compose.yml" "${FULL_PACKAGE_DIR}/" || error "Failed to copy docker-compose.yml"
    
    # Copy .env.example if exists
    if [ -f "${PROJECT_ROOT}/.env.example" ]; then
        log "  → .env.example"
        cp "${PROJECT_ROOT}/.env.example" "${FULL_PACKAGE_DIR}/" || warning "Failed to copy .env.example"
    fi
    
    # Copy scripts
    log "  → scripts/"
    mkdir -p "${FULL_PACKAGE_DIR}/scripts"
    cp "${PROJECT_ROOT}/scripts/install.sh" "${FULL_PACKAGE_DIR}/scripts/" || error "Failed to copy install.sh"
    cp "${PROJECT_ROOT}/scripts/offline_install.sh" "${FULL_PACKAGE_DIR}/scripts/" 2>/dev/null || warning "offline_install.sh not found (will be created)"
    cp "${PROJECT_ROOT}/scripts/offline_upgrade.sh" "${FULL_PACKAGE_DIR}/scripts/" 2>/dev/null || warning "offline_upgrade.sh not found"
    cp "${PROJECT_ROOT}/scripts/upgrade.sh" "${FULL_PACKAGE_DIR}/scripts/" 2>/dev/null || warning "upgrade.sh not found"
    if [ -f "${PROJECT_ROOT}/scripts/version.py" ]; then
        cp "${PROJECT_ROOT}/scripts/version.py" "${FULL_PACKAGE_DIR}/scripts/" || warning "Failed to copy version.py"
    fi
    
    # Copy backup scripts
    log "  → backup/"
    mkdir -p "${FULL_PACKAGE_DIR}/backup"
    if [ -f "${PROJECT_ROOT}/backup/backup.sh" ]; then
        cp "${PROJECT_ROOT}/backup/backup.sh" "${FULL_PACKAGE_DIR}/backup/" || warning "Failed to copy backup.sh"
    fi
    if [ -f "${PROJECT_ROOT}/backup/online_backup.sh" ]; then
        cp "${PROJECT_ROOT}/backup/online_backup.sh" "${FULL_PACKAGE_DIR}/backup/" || warning "Failed to copy online_backup.sh"
    fi
    if [ -f "${PROJECT_ROOT}/backup/restore.sh" ]; then
        cp "${PROJECT_ROOT}/backup/restore.sh" "${FULL_PACKAGE_DIR}/backup/" || warning "Failed to copy restore.sh"
    fi
    if [ -f "${PROJECT_ROOT}/backup/online_restore.sh" ]; then
        cp "${PROJECT_ROOT}/backup/online_restore.sh" "${FULL_PACKAGE_DIR}/backup/" || warning "Failed to copy online_restore.sh"
    fi
    if [ -f "${PROJECT_ROOT}/backup/README.md" ]; then
        cp "${PROJECT_ROOT}/backup/README.md" "${FULL_PACKAGE_DIR}/backup/" || warning "Failed to copy backup/README.md"
    fi
    
    # Copy documentation
    log "  → Documentation..."
    if [ -f "${PROJECT_ROOT}/README.md" ]; then
        cp "${PROJECT_ROOT}/README.md" "${FULL_PACKAGE_DIR}/" || warning "Failed to copy README.md"
    fi
    if [ -f "${PROJECT_ROOT}/INSTALLATION.md" ]; then
        cp "${PROJECT_ROOT}/INSTALLATION.md" "${FULL_PACKAGE_DIR}/" || warning "Failed to copy INSTALLATION.md"
    fi
    if [ -f "${PROJECT_ROOT}/SETUP.md" ]; then
        cp "${PROJECT_ROOT}/SETUP.md" "${FULL_PACKAGE_DIR}/" || warning "Failed to copy SETUP.md"
    fi
    if [ -f "${PROJECT_ROOT}/PRODUCTION_DEPLOYMENT.md" ]; then
        cp "${PROJECT_ROOT}/PRODUCTION_DEPLOYMENT.md" "${FULL_PACKAGE_DIR}/" || warning "Failed to copy PRODUCTION_DEPLOYMENT.md"
    fi
    if [ -f "${PROJECT_ROOT}/CHANGELOG.md" ]; then
        cp "${PROJECT_ROOT}/CHANGELOG.md" "${FULL_PACKAGE_DIR}/" || warning "Failed to copy CHANGELOG.md"
    fi
    
    # Copy docs directory (user documentation only)
    if [ -d "${PROJECT_ROOT}/docs" ]; then
        log "  → docs/"
        mkdir -p "${FULL_PACKAGE_DIR}/docs"
        find "${PROJECT_ROOT}/docs" -type f \( -name "*.md" -o -name "*.txt" \) \
            ! -name "cursor_*.md" \
            ! -name "LICENSE_TEST_SCENARIO.md" \
            ! -name "phase5_*.md" \
            -exec cp --parents {} "${FULL_PACKAGE_DIR}/" \; 2>/dev/null || true
    fi
    
    # Copy .gitignore
    if [ -f "${PROJECT_ROOT}/.gitignore" ]; then
        cp "${PROJECT_ROOT}/.gitignore" "${FULL_PACKAGE_DIR}/" || warning "Failed to copy .gitignore"
    fi
    
    # Create VERSION file
    echo "${VERSION}" > "${FULL_PACKAGE_DIR}/VERSION"
    
    success "Deployment content copied"
}

# Download and export Docker images
export_docker_images() {
    log "Exporting Docker images..."
    
    local images=(
        "python:3.11-slim"
        "node:20-alpine"
        "postgres:15-alpine"
        "redis:7-alpine"
        "grafana/grafana:latest"
        "prom/prometheus:latest"
        "nginx:alpine"
        "pryorda/vmware_exporter:latest"
        "ghcr.io/zaproxy/zaproxy:stable"
    )
    
    # Critical images - mutlaka olması gerekenler (offline kurulum için zorunlu)
    local critical_images=(
        "python:3.11-slim"
        "node:20-alpine"
        "postgres:15-alpine"
        "redis:7-alpine"
        "nginx:alpine"
    )
    
    local image_file="${OFFLINE_DEPS_DIR}/docker-images/images.txt"
    echo "# Docker images list" > "${image_file}"
    
    local pulled_images=()
    local failed_images=()
    
    for image in "${images[@]}"; do
        log "  → Pulling ${image}..."
        set +e  # Temporarily disable exit on error
        timeout_cmd docker pull "${image}"
        local pull_exit=$?
        set -e  # Re-enable exit on error
        
        if [ $pull_exit -eq 0 ]; then
            pulled_images+=("${image}")
            echo "${image}" >> "${image_file}"
            success "Pulled ${image}"
        else
            failed_images+=("${image}")
            warning "Failed to pull ${image}"
        fi
    done
    
    # Critical image kontrolü - kritik image'lerden biri başarısızsa hata ver
    for critical_image in "${critical_images[@]}"; do
        local is_critical_failed=false
        for failed_image in "${failed_images[@]}"; do
            if [ "${failed_image}" = "${critical_image}" ]; then
                is_critical_failed=true
                break
            fi
        done
        
        if [ "$is_critical_failed" = true ]; then
            error "Critical image failed to pull: ${critical_image}. Cannot proceed without this image."
            error "Please check your internet connection and Docker registry access."
            error "Offline package cannot be created without all critical images."
        fi
    done
    
    # Non-critical image'ler başarısız olduysa warning ver ama devam et
    if [ ${#failed_images[@]} -gt 0 ]; then
        local non_critical_failed=()
        for failed_image in "${failed_images[@]}"; do
            local is_critical=false
            for critical_image in "${critical_images[@]}"; do
                if [ "${failed_image}" = "${critical_image}" ]; then
                    is_critical=true
                    break
                fi
            done
            
            if [ "$is_critical" = false ]; then
                non_critical_failed+=("${failed_image}")
            fi
        done
        
        if [ ${#non_critical_failed[@]} -gt 0 ]; then
            warning "Some non-critical images failed to pull: ${non_critical_failed[*]}"
            warning "Package will be created without these images"
        fi
    fi
    
    if [ ${#pulled_images[@]} -eq 0 ]; then
        error "No Docker images were pulled successfully"
    fi
    
    log "  → Saving ${#pulled_images[@]} images to tar archive..."
    if timeout_cmd docker save "${pulled_images[@]}" -o "${OFFLINE_DEPS_DIR}/docker-images/docker-images.tar"; then
        # Get size
        local size=$(du -h "${OFFLINE_DEPS_DIR}/docker-images/docker-images.tar" | cut -f1)
        success "Docker images exported (${size})"
        log "  → Exported images: ${pulled_images[*]}"
    else
        error "Failed to save Docker images"
    fi
}

# Download Python packages
download_python_packages() {
    log "Downloading Python packages..."
    
    if [ ! -f "backend/requirements.txt" ]; then
        error "backend/requirements.txt not found"
    fi
    
    local pip_cmd
    if command -v pip3 &> /dev/null; then
        pip_cmd="pip3"
    else
        pip_cmd="pip"
    fi
    
    log "  → Downloading packages from requirements.txt (Python 3.11, linux_x86_64)..."
    
    local download_log="${OFFLINE_DEPS_DIR}/python-packages/download.log"
    local failed_packages="${OFFLINE_DEPS_DIR}/python-packages/failed-packages.txt"
    local temp_requirements="${OFFLINE_DEPS_DIR}/python-packages/requirements-temp.txt"
    
    # First, try to download all packages with platform tags for Python 3.11
    # Platform tags ensure packages are compatible with Python 3.11 in Docker image
    # Note: --platform and --python-version require --no-deps or --only-binary=:all:
    # We use --no-deps to avoid dependency conflicts, then install dependencies separately if needed
    set +e  # Temporarily disable exit on error
    timeout "${TIMEOUT}" "${pip_cmd}" download \
        -r backend/requirements.txt \
        -d "${OFFLINE_DEPS_DIR}/python-packages" \
        --platform linux_x86_64 \
        --python-version 3.11 \
        --abi cp311 \
        --no-deps \
        2>&1 | tee "${download_log}"
    local pip_exit_code=${PIPESTATUS[0]}  # Get exit code of timeout command (not tee)
    set -e  # Re-enable exit on error
    
    # Check downloaded count
    local downloaded_count=$(find "${OFFLINE_DEPS_DIR}/python-packages" -maxdepth 1 -type f \( -name "*.whl" -o -name "*.tar.gz" \) 2>/dev/null | wc -l | tr -d ' ')
    
    # If no packages downloaded, try without platform constraints (fallback)
    if [ "${downloaded_count}" -eq 0 ]; then
        log "  → No packages downloaded with platform constraints, trying without constraints (fallback)..."
        set +e
        timeout "${TIMEOUT}" "${pip_cmd}" download \
            -r backend/requirements.txt \
            -d "${OFFLINE_DEPS_DIR}/python-packages" \
            2>&1 | tee -a "${download_log}"
        local pip_exit_code=${PIPESTATUS[0]}
        set -e
        downloaded_count=$(find "${OFFLINE_DEPS_DIR}/python-packages" -maxdepth 1 -type f \( -name "*.whl" -o -name "*.tar.gz" \) 2>/dev/null | wc -l | tr -d ' ')
    fi
    
    # Check if any packages were downloaded
    local downloaded_count=$(find "${OFFLINE_DEPS_DIR}/python-packages" -maxdepth 1 -type f \( -name "*.whl" -o -name "*.tar.gz" \) 2>/dev/null | wc -l | tr -d ' ')
    
    # Extract failed package names from log
    grep -i "ERROR.*Could not find a version\|ERROR.*No matching distribution" "${download_log}" 2>/dev/null | \
        grep -oP "(?<=requirement )([^,]+)" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//' | sort -u > "${failed_packages}" 2>/dev/null || true
    
    # Also try to extract package name from error message directly
    if [ ! -s "${failed_packages}" ]; then
        grep -i "ERROR.*Could not find a version\|ERROR.*No matching distribution" "${download_log}" 2>/dev/null | \
            grep -oP "[a-zA-Z0-9_-]+==[0-9.]+" | sort -u > "${failed_packages}" 2>/dev/null || true
    fi
    
    # If no packages were downloaded and there are failed packages, try downloading without failed packages
    if [ "${downloaded_count}" -eq 0 ] && [ -s "${failed_packages}" ]; then
        warning "No packages downloaded due to failed packages. Trying to download without failed packages..."
        
        # Create temporary requirements file without failed packages
        cp backend/requirements.txt "${temp_requirements}"
        while read -r failed_pkg; do
            # Remove failed package from requirements (handle both package==version and package formats)
            sed -i "/^[^#]*${failed_pkg%%==*}/d" "${temp_requirements}" 2>/dev/null || true
        done < "${failed_packages}"
        
        # Try downloading without failed packages (with platform tags and --no-deps)
        set +e
        timeout "${TIMEOUT}" "${pip_cmd}" download \
            -r "${temp_requirements}" \
            -d "${OFFLINE_DEPS_DIR}/python-packages" \
            --platform linux_x86_64 \
            --python-version 3.11 \
            --abi cp311 \
            --no-deps \
            2>&1 | tee -a "${download_log}"
        local retry_exit_code=${PIPESTATUS[0]}
        set -e
        
        # If still no packages, try without platform constraints
        downloaded_count=$(find "${OFFLINE_DEPS_DIR}/python-packages" -maxdepth 1 -type f \( -name "*.whl" -o -name "*.tar.gz" \) 2>/dev/null | wc -l | tr -d ' ')
        if [ "${downloaded_count}" -eq 0 ]; then
            log "  → Retrying without platform constraints..."
            set +e
            timeout "${TIMEOUT}" "${pip_cmd}" download \
                -r "${temp_requirements}" \
                -d "${OFFLINE_DEPS_DIR}/python-packages" \
                2>&1 | tee -a "${download_log}"
            retry_exit_code=${PIPESTATUS[0]}
            set -e
        fi
        
        # Recheck downloaded count
        downloaded_count=$(find "${OFFLINE_DEPS_DIR}/python-packages" -maxdepth 1 -type f \( -name "*.whl" -o -name "*.tar.gz" \) 2>/dev/null | wc -l | tr -d ' ')
        
        # Cleanup temp file
        rm -f "${temp_requirements}"
    fi
    
    if [ "${downloaded_count}" -gt 0 ]; then
        if [ -s "${failed_packages}" ]; then
            warning "Some Python packages failed to download, but ${downloaded_count} packages were downloaded successfully"
            warning "Failed packages:"
            cat "${failed_packages}" | while read -r pkg; do
                warning "  - ${pkg}"
            done
            echo ""
            info "These packages may need to be exported from production environment"
            info "Use: ./scripts/export_package_from_production.sh PACKAGE_NAME VERSION"
            info "See documentation in ${OFFLINE_DEPS_DIR}/README.md for manual export instructions"
        else
            success "All Python packages downloaded successfully"
        fi
    else
        error "No packages were downloaded. Please check your internet connection and requirements.txt"
    fi
    
    # Get size
    local size=$(du -sh "${OFFLINE_DEPS_DIR}/python-packages" 2>/dev/null | cut -f1 || echo "0")
    success "Python packages downloaded (${size}, ${downloaded_count} packages)"
}

# Download npm packages
download_npm_packages() {
    log "Downloading npm packages..."
    
    if [ ! -f "frontend/package.json" ]; then
        error "frontend/package.json not found"
    fi
    
    # Convert OFFLINE_DEPS_DIR to absolute path to avoid issues with cd commands
    OFFLINE_DEPS_DIR="$(cd "${OFFLINE_DEPS_DIR}" 2>/dev/null && pwd || echo "${OFFLINE_DEPS_DIR}")"
    
    # Ensure npm-packages directory exists
    mkdir -p "${OFFLINE_DEPS_DIR}/npm-packages"
    
    # Create temporary directory for npm install (don't auto-cleanup on exit)
    local npm_temp_dir=$(mktemp -d)
    # Note: We don't use trap EXIT here because we need to keep temp dir until copy is verified
    
    log "  → Installing packages to temporary directory..."
    cp frontend/package.json "${npm_temp_dir}/"
    cp frontend/package-lock.json "${npm_temp_dir}/" 2>/dev/null || true
    
    cd "${npm_temp_dir}"
    set +e  # Temporarily disable exit on error
    timeout_cmd npm install --production --legacy-peer-deps
    local npm_exit_code=$?
    set -e  # Re-enable exit on error
    
    if [ $npm_exit_code -ne 0 ]; then
        warning "npm install had warnings or errors (continuing anyway)"
    fi
    
    # Copy node_modules
    if [ -d "node_modules" ]; then
        log "  → Copying node_modules..."
        
        # Check node_modules size before copying
        local node_modules_size=$(du -sh node_modules 2>/dev/null | cut -f1 || echo "unknown")
        log "  → node_modules size: ${node_modules_size}"
        
        # Ensure directory exists before copying (double check)
        mkdir -p "${OFFLINE_DEPS_DIR}/npm-packages"
        if [ ! -d "${OFFLINE_DEPS_DIR}/npm-packages" ]; then
            error "Failed to create npm-packages directory"
        fi
        
        # Copy with error handling and verification
        log "  → Copying from $(pwd)/node_modules to ${OFFLINE_DEPS_DIR}/npm-packages/"
        
        # Use absolute path for source to avoid any path issues
        local source_path="$(pwd)/node_modules"
        # dest_path is absolute because OFFLINE_DEPS_DIR is now absolute
        local dest_path="${OFFLINE_DEPS_DIR}/npm-packages/node_modules"
        
        # Remove destination if exists (to avoid conflicts)
        rm -rf "${dest_path}" 2>/dev/null || true
        
        # Copy with verbose output and error checking
        log "  → Starting copy operation (this may take a while)..."
        
        # Ensure destination directory exists
        mkdir -p "${OFFLINE_DEPS_DIR}/npm-packages"
        
        # Use rsync if available (more reliable), otherwise use cp
        if command -v rsync &> /dev/null; then
            log "  → Using rsync for copy..."
            # rsync requires destination directory to exist, and trailing slash matters
            mkdir -p "${dest_path}"
            log "  → Source: ${source_path}/"
            log "  → Destination: ${dest_path}/"
            # Use rsync with progress and error checking
            log "  → Running rsync (this may take a while)..."
            # Run rsync and capture both stdout and stderr
            if rsync -a "${source_path}/" "${dest_path}/" > /tmp/rsync-output.log 2>&1; then
                local rsync_exit=0
            else
                local rsync_exit=$?
            fi
            
            # Wait for filesystem sync
            sleep 2
            
            # Verify immediately after rsync - dest_path is already absolute
            log "  → Checking destination: ${dest_path}"
            
            if [ ! -d "${dest_path}" ]; then
                error "rsync completed (exit: ${rsync_exit}) but destination directory is missing: ${dest_path}"
            fi
            
            # Check if directory has content
            local file_count=$(find "${dest_path}" -maxdepth 1 -type f 2>/dev/null | wc -l | tr -d ' ')
            local dir_count=$(find "${dest_path}" -maxdepth 1 -type d 2>/dev/null | wc -l | tr -d ' ')
            log "  → Destination check: ${file_count} files, ${dir_count} directories"
            
            if [ "${dir_count}" -le 1 ]; then
                error "rsync completed (exit: ${rsync_exit}) but destination directory is empty (dirs: ${dir_count})"
            fi
            
            log "  → rsync copy completed and verified (exit code: ${rsync_exit})"
        else
            log "  → Using cp for copy..."
            # cp copies the directory itself, so we copy to parent directory
            if cp -r "${source_path}" "${OFFLINE_DEPS_DIR}/npm-packages/" 2>&1; then
                log "  → cp copy completed"
                # Verify immediately after cp
                if [ ! -d "${dest_path}" ] || [ ! "$(ls -A "${dest_path}" 2>/dev/null)" ]; then
                    error "cp completed but destination is empty or missing: ${dest_path}"
                fi
            else
                local cp_exit=$?
                error "Failed to copy node_modules with cp (exit code: ${cp_exit})"
            fi
        fi
        
        # Wait a moment for filesystem to sync
        sleep 3
        
        # Verify copy was successful - check if directory exists
        if [ ! -d "${dest_path}" ]; then
            error "node_modules was not copied successfully (directory not found: ${dest_path})"
        fi
        
        # Verify directory is not empty
        if [ ! "$(ls -A "${dest_path}" 2>/dev/null)" ]; then
            error "node_modules directory exists but is empty"
        fi
        
        # Verify some packages exist
        local verify_count=$(find "${dest_path}" -maxdepth 1 -type d 2>/dev/null | wc -l | tr -d ' ')
        if [ "${verify_count}" -le 1 ]; then
            error "node_modules appears to be empty after copy (verify_count: ${verify_count})"
        else
            log "  → Verified: ${verify_count} packages copied"
            
            # Double check: verify actual file count
            local file_count=$(find "${dest_path}" -type f 2>/dev/null | wc -l | tr -d ' ')
            if [ "${file_count}" -eq 0 ]; then
                error "node_modules directory exists but contains no files (file_count: ${file_count})"
            else
                log "  → Verified: ${file_count} files copied"
            fi
        fi
    else
        warning "node_modules directory not found after npm install"
        warning "Current directory: $(pwd)"
        warning "Contents of temp directory:"
        ls -la "${npm_temp_dir}" 2>/dev/null | head -10 || true
        error "Cannot proceed without node_modules"
    fi
    
    # Copy package files
    cp package.json "${OFFLINE_DEPS_DIR}/npm-packages/" 2>/dev/null || true
    cp package-lock.json "${OFFLINE_DEPS_DIR}/npm-packages/" 2>/dev/null || true
    
    # Note: We don't use 'cd -' here to avoid changing working directory
    # All paths are absolute, so no need to restore previous directory
    
    # Cleanup temp directory only after successful copy
    # Use absolute dest_path for verification
    local abs_dest_path="${OFFLINE_DEPS_DIR}/npm-packages/node_modules"
    if [ -d "${abs_dest_path}" ] && [ "$(ls -A "${abs_dest_path}" 2>/dev/null)" ]; then
        rm -rf "${npm_temp_dir}" 2>/dev/null || true
        log "  → Temp directory cleaned up"
    else
        warning "Temp directory kept for debugging: ${npm_temp_dir}"
        warning "node_modules not found or empty at: ${abs_dest_path}"
    fi
    
    # Get size - use absolute path
    local size=$(du -sh "${abs_dest_path}" 2>/dev/null | cut -f1 || echo "0")
    if [ "${size}" = "0" ] || [ -z "${size}" ]; then
        warning "npm packages size is 0, checking directory..."
        ls -la "${OFFLINE_DEPS_DIR}/npm-packages/" 2>/dev/null | head -5 || true
    fi
    success "npm packages downloaded (${size})"
}

# Download binaries (Trivy, Nuclei)
download_binaries() {
    log "Downloading binaries..."
    
    local binaries_dir="${OFFLINE_DEPS_DIR}/binaries"
    
    # Download Trivy
    log "  → Downloading Trivy..."
    local trivy_version
    if command -v curl &> /dev/null; then
        trivy_version=$(timeout_cmd curl -sSfL https://api.github.com/repos/aquasecurity/trivy/releases/latest | grep tag_name | sed -E 's/.*"v([^"]+)".*/\1/' || echo "latest")
    else
        trivy_version="latest"
    fi
    
    if [ "$trivy_version" != "latest" ]; then
        local trivy_url="https://github.com/aquasecurity/trivy/releases/download/v${trivy_version}/trivy_${trivy_version}_Linux-64bit.tar.gz"
        if command -v wget &> /dev/null; then
            timeout_cmd wget -q -O "${binaries_dir}/trivy.tar.gz" "${trivy_url}" || warning "Failed to download Trivy"
        elif command -v curl &> /dev/null; then
            timeout_cmd curl -L -o "${binaries_dir}/trivy.tar.gz" "${trivy_url}" || warning "Failed to download Trivy"
        fi
    else
        warning "Could not determine Trivy version, skipping"
    fi
    
    # Download Nuclei
    log "  → Downloading Nuclei..."
    local nuclei_version="3.6.2"
    local nuclei_url="https://github.com/projectdiscovery/nuclei/releases/download/v${nuclei_version}/nuclei_${nuclei_version}_linux_amd64.zip"
    
    if command -v wget &> /dev/null; then
        timeout_cmd wget -q --no-check-certificate -O "${binaries_dir}/nuclei.zip" "${nuclei_url}" || warning "Failed to download Nuclei"
    elif command -v curl &> /dev/null; then
        timeout_cmd curl -L -k -o "${binaries_dir}/nuclei.zip" "${nuclei_url}" || warning "Failed to download Nuclei"
    fi
    
    # Create binaries info file
    cat > "${binaries_dir}/binaries-info.txt" << EOF
# Binaries Information
Trivy Version: ${trivy_version}
Nuclei Version: ${nuclei_version}
EOF
    
    success "Binaries downloaded"
}

# Create package archive
create_package() {
    log "Creating package archive..."
    
    local package_file="${OUTPUT_DIR}/${PACKAGE_NAME}-offline-full.tar.gz"
    
    # Verify dependencies before creating package
    log "  → Verifying dependencies..."
    
    # Check Python packages
    if [ ! -d "${OFFLINE_DEPS_DIR}/python-packages" ] || [ "$(find "${OFFLINE_DEPS_DIR}/python-packages" -maxdepth 1 -type f \( -name "*.whl" -o -name "*.tar.gz" \) 2>/dev/null | wc -l | tr -d ' ')" -eq 0 ]; then
        error "Python packages directory is empty or missing. Cannot create package."
    fi
    
    # Check npm packages
    if [ ! -d "${OFFLINE_DEPS_DIR}/npm-packages/node_modules" ]; then
        error "npm packages (node_modules) directory is missing. Cannot create package."
    fi
    local npm_package_count=$(find "${OFFLINE_DEPS_DIR}/npm-packages/node_modules" -maxdepth 1 -type d 2>/dev/null | wc -l | tr -d ' ')
    if [ "${npm_package_count}" -eq 0 ]; then
        error "npm packages (node_modules) directory is empty. Cannot create package."
    fi
    log "  → Verified: ${npm_package_count} npm packages found"
    
    # Check Docker images
    if [ ! -f "${OFFLINE_DEPS_DIR}/docker-images/docker-images.tar" ]; then
        error "Docker images archive is missing. Cannot create package."
    fi
    
    log "  → All dependencies verified"
    
    # Remove old package if exists
    if [ -f "${package_file}" ]; then
        warning "Removing existing package..."
        rm -f "${package_file}"
    fi
    
    log "  → Compressing complete offline package (code + dependencies)..."
    timeout_cmd tar -czf "${package_file}" -C "${OUTPUT_DIR}" "${PACKAGE_NAME}-offline-full" || error "Failed to create package archive"
    
    # Get size
    local size=$(du -h "${package_file}" | cut -f1)
    success "Package created: ${package_file} (${size})"
}

# Create README for offline package
create_readme() {
    log "Creating README for offline package..."
    
    # Ensure directory exists first (create if needed)
    mkdir -p "${FULL_PACKAGE_DIR}"
    
    # Convert FULL_PACKAGE_DIR to absolute path to avoid issues with working directory
    local abs_package_dir="$(cd "${FULL_PACKAGE_DIR}" 2>/dev/null && pwd || echo "${FULL_PACKAGE_DIR}")"
    
    # Verify directory exists after conversion
    if [ ! -d "${abs_package_dir}" ]; then
        error "Package directory does not exist: ${abs_package_dir}"
    fi
    
    # Check if there are failed packages
    local failed_packages_info=""
    if [ -f "${OFFLINE_DEPS_DIR}/python-packages/failed-packages.txt" ] && [ -s "${OFFLINE_DEPS_DIR}/python-packages/failed-packages.txt" ]; then
        failed_packages_info="
## ⚠️ Missing Packages

Some Python packages could not be downloaded from PyPI. You may need to export them manually from your production environment:

\`\`\`bash
# Check failed packages
cat python-packages/failed-packages.txt

# Export from production container (example for weasyprint==67.0)
./scripts/export_package_from_production.sh weasyprint 67.0 fastapi-backend
\`\`\`

See \`python-packages/download.log\` for detailed error messages.
"
    fi
    
    # Use absolute path for README
    cat > "${abs_package_dir}/README.md" << EOF
# Complete Offline Installation Package

This package contains **everything** needed for offline installation of DttAdvance Enterprise Platform:
- **Code**: Backend, frontend, docker configs, scripts
- **Dependencies**: Docker images, Python packages, npm packages, binaries

## Package Contents

### Code & Scripts
- \`backend/\`: Backend source code
- \`frontend/\`: Frontend source code
- \`docker/\`: Docker configurations
- \`scripts/\`: Installation scripts (install.sh, offline_install.sh)
- \`docker-compose.yml\`: Docker Compose configuration
- \`docs/\`: Documentation

### Dependencies
- \`docker-images/\`: Docker images (exported as tar archive)
- \`python-packages/\`: Python packages (pip download)
- \`npm-packages/\`: npm packages (node_modules)
- \`binaries/\`: Binary files (Trivy, Nuclei)
${failed_packages_info}
## Quick Start (Single Step Installation)

1. **Extract the package:**
   \`\`\`bash
   tar -xzf ${PACKAGE_NAME}-offline-full.tar.gz
   cd ${PACKAGE_NAME}-offline-full
   \`\`\`

2. **Run offline installation (single command):**
   \`\`\`bash
   chmod +x scripts/offline_install.sh
   ./scripts/offline_install.sh
   \`\`\`

That's it! The script will:
- Create .env file (via install.sh)
- Load Docker images
- Prepare Python and npm packages
- Copy binaries
- Build Docker images (offline)
- Start containers

## Manual Package Export from Production

If some packages failed to download, you can export them from your production environment:

\`\`\`bash
# Use helper script (recommended)
./scripts/export_package_from_production.sh PACKAGE_NAME VERSION [CONTAINER_NAME]

# Example:
./scripts/export_package_from_production.sh weasyprint 67.0 fastapi-backend
\`\`\`

## Version

Package Version: ${VERSION}
Created: $(date)

## Size

Total package size: ~6-12GB (compressed)

EOF
    
    success "README created"
}

# Main function
main() {
    log "=== Create Complete Offline Package (Code + Dependencies) ==="
    log "Version: ${VERSION}"
    log "Timeout: ${TIMEOUT} seconds"
    echo ""
    
    # Check prerequisites
    check_prerequisites
    
    # Create output directory
    create_output_dir
    
    # Copy deployment content (code + scripts)
    copy_deployment_content
    
    # Export Docker images
    export_docker_images
    
    # Download Python packages
    download_python_packages
    
    # Download npm packages
    download_npm_packages
    
    # Download binaries
    download_binaries
    
    # Create README
    create_readme
    
    # Create package archive
    create_package
    
    # Summary
    echo ""
    success "Complete offline package created successfully!"
    log "Package location: ${OUTPUT_DIR}/${PACKAGE_NAME}-offline-full.tar.gz"
    log "Package contains: Code + Scripts + Docker Images + Python Packages + npm Packages + Binaries"
    echo ""
    
    # Check for failed packages and warn
    if [ -f "${OFFLINE_DEPS_DIR}/python-packages/failed-packages.txt" ] && [ -s "${OFFLINE_DEPS_DIR}/python-packages/failed-packages.txt" ]; then
        warning "Some packages failed to download!"
        echo ""
        info "Failed packages:"
        cat "${OFFLINE_DEPS_DIR}/python-packages/failed-packages.txt" | while read -r pkg; do
            info "  - ${pkg}"
        done
        echo ""
        info "To fix: Export these packages from production environment"
        info "Use: ./scripts/export_package_from_production.sh PACKAGE_NAME VERSION"
        info "Example: ./scripts/export_package_from_production.sh weasyprint 67.0"
        info "See ${FULL_PACKAGE_DIR}/README.md for detailed instructions"
        echo ""
    fi
    
    info "Next steps:"
    if [ -f "${OFFLINE_DEPS_DIR}/python-packages/failed-packages.txt" ] && [ -s "${OFFLINE_DEPS_DIR}/python-packages/failed-packages.txt" ]; then
        info "1. Export missing packages from production (see above)"
        info "2. Recreate package if needed: ./scripts/create_offline_dependencies.sh ${VERSION}"
        info "3. Transfer the package to the target server (USB, network, etc.)"
        info "4. Extract: tar -xzf ${PACKAGE_NAME}-offline-full.tar.gz"
        info "5. Run: cd ${PACKAGE_NAME}-offline-full && ./scripts/offline_install.sh"
    else
        info "1. Transfer the package to the target server (USB, network, etc.)"
        info "2. Extract: tar -xzf ${PACKAGE_NAME}-offline-full.tar.gz"
        info "3. Run: cd ${PACKAGE_NAME}-offline-full && ./scripts/offline_install.sh"
    fi
}

# Run main
main

