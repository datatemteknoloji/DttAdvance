#!/bin/bash
#
# DataCop Enterprise Platform - Complete Offline Installation Script
# Installs the platform using a single package with code + dependencies
#
# Usage:
#   tar -xzf DttAdvance-vX.X.X-offline-full.tar.gz
#   cd DttAdvance-vX.X.X-offline-full
#   chmod +x scripts/offline_install.sh
#   ./scripts/offline_install.sh
#
# This script automatically:
#   - Runs install.sh (creates .env, directories, etc.)
#   - Loads Docker images
#   - Prepares Python and npm packages
#   - Copies binaries
#   - Builds Docker images (offline)
#   - Starts containers
#

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
# Dependencies are in the same directory as the code
OFFLINE_DEPS_DIR="${PROJECT_ROOT}"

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
    log "Checking prerequisites..."
    
    # Check Docker
    if ! command -v docker &> /dev/null; then
        error "Docker is not installed or not in PATH"
    fi
    
    # Check docker-compose
    if ! command -v docker-compose &> /dev/null && ! docker compose version &> /dev/null; then
        error "Docker Compose is not installed or not in PATH"
    fi
    
    # Check that we're in the right directory (should have both code and dependencies)
    if [ ! -d "${PROJECT_ROOT}/backend" ] || [ ! -d "${PROJECT_ROOT}/frontend" ]; then
        error "Backend or frontend directory not found. Please run this script from the extracted package directory."
        info "Expected structure:"
        info "  - backend/"
        info "  - frontend/"
        info "  - docker-images/"
        info "  - python-packages/"
        info "  - npm-packages/"
        info "  - binaries/"
    fi
    
    # Check required dependency directories
    local required_dirs=("docker-images" "python-packages" "npm-packages" "binaries")
    for dir in "${required_dirs[@]}"; do
        if [ ! -d "${OFFLINE_DEPS_DIR}/${dir}" ]; then
            error "Required directory not found: ${OFFLINE_DEPS_DIR}/${dir}"
            info "This package should contain both code and dependencies in the same directory."
        fi
    done
    
    success "Prerequisites check passed"
}

# Run install.sh to create .env and setup directories
run_install_script() {
    log "Running install.sh to create .env and setup directories..."
    
    if [ ! -f "${PROJECT_ROOT}/scripts/install.sh" ]; then
        error "install.sh not found: ${PROJECT_ROOT}/scripts/install.sh"
    fi
    
    log "  → Executing install.sh..."
    cd "${PROJECT_ROOT}"
    chmod +x scripts/install.sh
    ./scripts/install.sh || error "install.sh failed"
    
    success "Install script completed"
}

# Load Docker images
load_docker_images() {
    log "Loading Docker images..."
    
    local images_file="${OFFLINE_DEPS_DIR}/docker-images/docker-images.tar"
    
    if [ ! -f "${images_file}" ]; then
        error "Docker images archive not found: ${images_file}"
    fi
    
    log "  → Loading images from archive..."
    local load_output=$(docker load -i "${images_file}" 2>&1)
    local load_exit=$?
    
    if [ $load_exit -ne 0 ]; then
        error "Failed to load Docker images"
    fi
    
    # Parse loaded images from output
    echo "$load_output" | grep "Loaded image:" | while read -r line; do
        log "  → $line"
    done
    
    # Verify required images are loaded
    log "  → Verifying required images..."
    local required_images=(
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
    
    local missing_images=()
    for image in "${required_images[@]}"; do
        if ! docker image inspect "${image}" &>/dev/null; then
            missing_images+=("${image}")
        fi
    done
    
    if [ ${#missing_images[@]} -gt 0 ]; then
        error "Required images are missing: ${missing_images[*]}"
        error "Please check docker load output above for errors"
        error "The offline package may be incomplete. Please regenerate the package."
    fi
    
    success "Docker images loaded and verified"
}

# Install Python packages (for local development, not needed for Docker build)
# Note: Docker build will use pip install --no-index from build context
prepare_python_packages() {
    log "Preparing Python packages for Docker build..."
    
    local python_packages_dir="${OFFLINE_DEPS_DIR}/python-packages"
    
    if [ ! -d "${python_packages_dir}" ]; then
        error "Python packages directory not found: ${python_packages_dir}"
    fi
    
    # Create pip cache directory in backend/ for Docker build context
    # Always create the directory (even if empty) to avoid Docker COPY errors
    local pip_cache_dir="${PROJECT_ROOT}/backend/.pip-cache"
    mkdir -p "${pip_cache_dir}"
    
    log "  → Copying Python packages to backend/.pip-cache (for Docker build context)..."
    if [ -d "${python_packages_dir}" ] && [ "$(ls -A "${python_packages_dir}" 2>/dev/null)" ]; then
        if cp -r "${python_packages_dir}"/* "${pip_cache_dir}/" 2>/dev/null; then
            # Verify that at least one file was copied (not just .gitkeep)
            if [ "$(find "${pip_cache_dir}" -type f ! -name '.gitkeep' 2>/dev/null | wc -l)" -eq 0 ]; then
                warning "Python packages copy may have failed, creating placeholder..."
                touch "${pip_cache_dir}/.gitkeep"
            fi
        else
            warning "Failed to copy Python packages, creating placeholder..."
            touch "${pip_cache_dir}/.gitkeep"
        fi
    else
        log "  → Python packages directory not found or empty, creating empty directory for Docker build..."
        # Create a placeholder file to ensure directory is not empty (Docker COPY requires non-empty directory)
        touch "${pip_cache_dir}/.gitkeep"
    fi
    
    # Also create in project root for reference
    mkdir -p "${PROJECT_ROOT}/.pip-cache"
    cp -r "${python_packages_dir}"/* "${PROJECT_ROOT}/.pip-cache/" 2>/dev/null || true
    
    success "Python packages prepared"
}

# Install npm packages (for local development, not needed for Docker build)
# Note: Docker build will use node_modules from build context
prepare_npm_packages() {
    log "Preparing npm packages for Docker build..."
    
    local npm_packages_dir="${OFFLINE_DEPS_DIR}/npm-packages"
    
    if [ ! -d "${npm_packages_dir}" ]; then
        error "npm packages directory not found: ${npm_packages_dir}"
    fi
    
    # Create npm cache directory in frontend/ for Docker build context
    local npm_cache_dir="${PROJECT_ROOT}/frontend/.npm-cache"
    mkdir -p "${npm_cache_dir}"
    
    log "  → Copying node_modules to frontend/.npm-cache (for Docker build context)..."
    if [ -d "${npm_packages_dir}/node_modules" ] && [ "$(ls -A "${npm_packages_dir}/node_modules" 2>/dev/null)" ]; then
        if cp -r "${npm_packages_dir}/node_modules" "${npm_cache_dir}/"; then
            # Verify copy was successful
            if [ ! -d "${npm_cache_dir}/node_modules" ] || [ "$(ls -A "${npm_cache_dir}/node_modules" 2>/dev/null | wc -l)" -eq 0 ]; then
                error "Failed to copy node_modules: directory is empty after copy"
            fi
            log "  → Verified: node_modules copied successfully"
        else
            error "Failed to copy node_modules from ${npm_packages_dir}/node_modules"
        fi
    else
        error "node_modules not found in npm-packages directory: ${npm_packages_dir}/node_modules"
        info "Offline build requires node_modules to be present in the offline package."
        info "Please regenerate the offline package: ./scripts/create_offline_dependencies.sh"
    fi
    
    # Also create in project root for reference
    mkdir -p "${PROJECT_ROOT}/.npm-cache"
    if [ -d "${npm_packages_dir}/node_modules" ]; then
        cp -r "${npm_packages_dir}/node_modules" "${PROJECT_ROOT}/.npm-cache/" 2>/dev/null || true
    fi
    
    success "npm packages prepared"
}

# Copy binaries
copy_binaries() {
    log "Copying binaries..."
    
    local binaries_dir="${OFFLINE_DEPS_DIR}/binaries"
    local target_bin_dir="${PROJECT_ROOT}/backend/bin"
    
    mkdir -p "${target_bin_dir}"
    
    # Copy Trivy
    if [ -f "${binaries_dir}/trivy.tar.gz" ]; then
        log "  → Extracting Trivy..."
        tar -xzf "${binaries_dir}/trivy.tar.gz" -C "${target_bin_dir}/" 2>/dev/null || warning "Failed to extract Trivy"
        if [ -f "${target_bin_dir}/trivy" ]; then
            chmod +x "${target_bin_dir}/trivy"
        fi
    fi
    
    # Copy Nuclei
    if [ -f "${binaries_dir}/nuclei.zip" ]; then
        log "  → Extracting Nuclei..."
        if command -v unzip &> /dev/null; then
            unzip -o -q "${binaries_dir}/nuclei.zip" -d "${target_bin_dir}/" 2>/dev/null || warning "Failed to extract Nuclei"
            if [ -f "${target_bin_dir}/nuclei" ]; then
                chmod +x "${target_bin_dir}/nuclei"
            fi
        else
            warning "unzip not found, skipping Nuclei extraction"
        fi
    fi
    
    success "Binaries copied"
}

# Build Docker images with offline dependencies
build_docker_images() {
    log "Building Docker images (offline mode)..."
    
    # Prepare binaries directory in backend/ for Docker build context
    # Always create the directory (even if empty) to avoid Docker COPY errors
    local binaries_dir="${OFFLINE_DEPS_DIR}/binaries"
    mkdir -p "${PROJECT_ROOT}/backend/binaries"
    if [ -d "${binaries_dir}" ] && [ "$(ls -A "${binaries_dir}" 2>/dev/null)" ]; then
        log "  → Copying binaries to backend/ for Docker build context..."
        if cp -r "${binaries_dir}"/* "${PROJECT_ROOT}/backend/binaries/" 2>/dev/null; then
            # Verify that at least one file was copied (not just .gitkeep)
            if [ "$(find "${PROJECT_ROOT}/backend/binaries" -type f ! -name '.gitkeep' 2>/dev/null | wc -l)" -eq 0 ]; then
                warning "Binaries copy may have failed, creating placeholder..."
                touch "${PROJECT_ROOT}/backend/binaries/.gitkeep"
            fi
        else
            warning "Failed to copy binaries, creating placeholder..."
            touch "${PROJECT_ROOT}/backend/binaries/.gitkeep"
        fi
    else
        log "  → Binaries directory not found or empty, creating empty directory for Docker build..."
        # Create a placeholder file to ensure directory is not empty (Docker COPY requires non-empty directory)
        touch "${PROJECT_ROOT}/backend/binaries/.gitkeep"
    fi
    
    # Set build args for offline build
    # Cache directories are now in build context (backend/.pip-cache, frontend/.npm-cache)
    # Binaries are in build context (backend/binaries)
    local pip_cache_dir="${PROJECT_ROOT}/backend/.pip-cache"
    local npm_cache_dir="${PROJECT_ROOT}/frontend/.npm-cache"
    local binaries_build_dir="${PROJECT_ROOT}/backend/binaries"
    
    log "  → Building backend image (offline mode)..."
    docker compose build \
        --build-arg OFFLINE_BUILD=true \
        --build-arg PIP_CACHE_DIR="${pip_cache_dir}" \
        --build-arg OFFLINE_DEPS_DIR="${binaries_build_dir}" \
        fastapi-backend || error "Failed to build backend image"
    
    log "  → Building frontend image (offline mode)..."
    # NPM_CACHE_DIR must be relative to build context (frontend/)
    # Build context is frontend/, so .npm-cache is the correct relative path
    docker compose build \
        --build-arg OFFLINE_BUILD=true \
        --build-arg NPM_CACHE_DIR=".npm-cache" \
        --build-arg OFFLINE_DEPS_DIR="${PROJECT_ROOT}" \
        react-frontend || error "Failed to build frontend image"
    
    # Cleanup build context cache directories (optional, keep for debugging)
    # rm -rf "${PROJECT_ROOT}/backend/.pip-cache" "${PROJECT_ROOT}/frontend/.npm-cache" "${PROJECT_ROOT}/backend/binaries" 2>/dev/null || true
    
    success "Docker images built"
}

# Start services
start_services() {
    log "Starting services..."
    
    # Check if .env exists
    if [ ! -f "${PROJECT_ROOT}/.env" ]; then
        error ".env file not found. install.sh should have created it."
    fi
    
    log "  → Starting containers..."
    cd "${PROJECT_ROOT}"
    docker compose up -d --scale nginx=0 || error "Failed to start containers"
    
    success "Services started"
    info "Containers are starting. Check status with: docker compose ps"
    info "View logs with: docker compose logs -f"
}

# Main function
main() {
    log "=== Complete Offline Installation Script ==="
    log "Package directory: ${PROJECT_ROOT}"
    log "Dependencies directory: ${OFFLINE_DEPS_DIR} (same as package)"
    echo ""
    
    # Check prerequisites
    check_prerequisites
    
    # Run install.sh first (creates .env, directories, etc.)
    run_install_script
    
    # Load Docker images
    load_docker_images
    
    # Prepare Python packages
    prepare_python_packages
    
    # Prepare npm packages
    prepare_npm_packages
    
    # Copy binaries
    copy_binaries
    
    # Build Docker images
    build_docker_images
    
    # Start services
    start_services
    
    # Summary
    echo ""
    success "Offline installation completed!"
    info "Next steps:"
    info "1. Wait for containers to be ready (check: docker compose ps)"
    info "2. Access frontend: http://IP:3000"
    info "3. Access backend API: http://IP:8000"
    info "4. Configure certificates (UI from Settings)"
    info "5. Start Nginx: docker compose up -d nginx"
}

# Run main
main

