#!/bin/bash
#
# DataCop Enterprise Platform - Offline Upgrade Script
# Upgrades the platform using pre-downloaded offline dependencies
#
# Usage:
#   cd /datacop
#   chmod +x scripts/offline_upgrade.sh
#   ./scripts/offline_upgrade.sh [TARGET_VERSION] [OFFLINE_DEPS_DIR] [--dry-run]
#
# Prerequisites:
#   1. Extract offline dependencies package:
#      tar -xzf DttAdvance-vX.X.X-offline-deps.tar.gz -C /datacop/offline-deps/
#   2. Extract deployment package (code):
#      tar -xzf DttAdvance-vX.X.X.tar.gz -C /datacop/
#   3. Run this script
#
# Example:
#   ./scripts/offline_upgrade.sh v2.0.0 /datacop/offline-deps/DttAdvance-v2.0.0-offline-deps
#

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

# Parse arguments
TARGET_VERSION="${1:-}"
OFFLINE_DEPS_DIR="${2:-${PROJECT_ROOT}/offline-deps}"
DRY_RUN=false

if [[ "$*" == *"--dry-run"* ]]; then
    DRY_RUN=true
fi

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

# Configuration
BACKUP_DIR="${PROJECT_ROOT}/backup/upgrade_$(date +%Y%m%d_%H%M%S)"
LOG_FILE="${BACKUP_DIR}/offline_upgrade.log"

# Functions
log() {
    echo -e "${BLUE}[$(date +'%Y-%m-%d %H:%M:%S')]${NC} $1" | tee -a "${LOG_FILE}"
}

error() {
    echo -e "${RED}❌ ERROR:${NC} $1" | tee -a "${LOG_FILE}"
    exit 1
}

warning() {
    echo -e "${YELLOW}⚠️  WARNING:${NC} $1" | tee -a "${LOG_FILE}"
}

success() {
    echo -e "${GREEN}✅${NC} $1" | tee -a "${LOG_FILE}"
}

info() {
    echo -e "${BLUE}ℹ️${NC} $1" | tee -a "${LOG_FILE}"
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
    
    # Check offline dependencies directory
    if [ ! -d "${OFFLINE_DEPS_DIR}" ]; then
        error "Offline dependencies directory not found: ${OFFLINE_DEPS_DIR}"
        info "Please extract the offline dependencies package first"
    fi
    
    # Validate target version
    if [ -z "$TARGET_VERSION" ]; then
        error "Target version is required. Usage: ./scripts/offline_upgrade.sh [TARGET_VERSION] [OFFLINE_DEPS_DIR]"
    fi
    
    # Remove 'v' prefix if present
    TARGET_VERSION=$(echo "$TARGET_VERSION" | sed 's/^v//')
    
    # Validate version format
    if ! [[ "$TARGET_VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
        error "Invalid version format. Use X.Y.Z (e.g., 2.0.0)"
    fi
    
    success "Prerequisites check passed"
}

# Detect current version
detect_current_version() {
    local version
    
    # Try to get version from config.py
    if [ -f "${PROJECT_ROOT}/backend/app/core/config.py" ]; then
        version=$(grep -oP 'APP_VERSION:\s*str\s*=\s*Field\(default="\K[^"]+' "${PROJECT_ROOT}/backend/app/core/config.py" || echo "")
    fi
    
    # Try to get version from VERSION file
    if [ -z "$version" ] && [ -f "${PROJECT_ROOT}/VERSION" ]; then
        version=$(cat "${PROJECT_ROOT}/VERSION" | tr -d 'v' || echo "")
    fi
    
    if [ -z "$version" ]; then
        warning "Could not detect current version. Assuming v1.0.0"
        version="1.0.0"
    fi
    
    echo "$version"
}

# VMware runtime config dosyaları (git takibinde değil; backend üretir, vCenter şifresi içerir).
# git checkout sürüm geçişinde eski sürümde takipli bu dosyaları silebilir; Docker da eksik
# bind-mount kaynağını DİZİN olarak oluşturup backend'i düşürür. Bu yüzden yedekle/geri yükle.
VMWARE_RUNTIME_CONFIGS="prometheus-vmware.yml vmware-exporter-config.yml"

backup_vmware_runtime_configs() {
    mkdir -p "${BACKUP_DIR}/prometheus-vmware"
    for cfg in $VMWARE_RUNTIME_CONFIGS; do
        [ -f "${PROJECT_ROOT}/docker/prometheus-vmware/${cfg}" ] && cp "${PROJECT_ROOT}/docker/prometheus-vmware/${cfg}" "${BACKUP_DIR}/prometheus-vmware/${cfg}" || true
    done
}

ensure_vmware_runtime_configs() {
    local dir="${PROJECT_ROOT}/docker/prometheus-vmware"
    [ -d "$dir" ] || return 0
    for cfg in $VMWARE_RUNTIME_CONFIGS; do
        # Docker'ın yanlışlıkla oluşturduğu boş dizini kaldır
        [ -d "${dir}/${cfg}" ] && rmdir "${dir}/${cfg}" 2>/dev/null || true
        if [ ! -f "${dir}/${cfg}" ]; then
            if [ -f "${BACKUP_DIR}/prometheus-vmware/${cfg}" ]; then
                cp "${BACKUP_DIR}/prometheus-vmware/${cfg}" "${dir}/${cfg}"
                info "${cfg} yedekten geri yüklendi"
            elif [ -f "${dir}/${cfg}.example" ]; then
                cp "${dir}/${cfg}.example" "${dir}/${cfg}"
                info "${cfg} şablondan oluşturuldu (backend vCenter kayıtlarından yeniden üretir)"
            fi
        fi
    done
}

# Create backup
create_backup() {
    log "Creating backup..."
    mkdir -p "${BACKUP_DIR}"
    backup_vmware_runtime_configs
    
    # Backup database
    if docker compose ps postgres-auth-db | grep -q "Up"; then
        log "Backing up database..."
        if [ "$DRY_RUN" = false ]; then
            docker compose exec -T postgres-auth-db pg_dump -U postgres datacop_db > "${BACKUP_DIR}/database.sql" 2>/dev/null || warning "Database backup failed"
        else
            info "DRY-RUN: Would backup database"
        fi
    fi
    
    # Backup .env file
    if [ -f "${PROJECT_ROOT}/.env" ]; then
        log "Backing up .env file..."
        if [ "$DRY_RUN" = false ]; then
            cp "${PROJECT_ROOT}/.env" "${BACKUP_DIR}/.env.backup"
        else
            info "DRY-RUN: Would backup .env file"
        fi
    fi
    
    success "Backup created at: ${BACKUP_DIR}"
}

# Load Docker images
load_docker_images() {
    log "Loading Docker images..."
    
    local images_file="${OFFLINE_DEPS_DIR}/docker-images/docker-images.tar"
    
    if [ ! -f "${images_file}" ]; then
        error "Docker images archive not found: ${images_file}"
    fi
    
    if [ "$DRY_RUN" = false ]; then
        log "  → Loading images from archive..."
        docker load -i "${images_file}" || error "Failed to load Docker images"
        success "Docker images loaded"
    else
        info "DRY-RUN: Would load Docker images"
    fi
}

# Prepare offline dependencies (same as offline_install.sh)
prepare_offline_dependencies() {
    log "Preparing offline dependencies..."
    
    # Prepare Python packages
    local pip_cache_dir="${PROJECT_ROOT}/.pip-cache"
    mkdir -p "${pip_cache_dir}"
    if [ -d "${OFFLINE_DEPS_DIR}/python-packages" ]; then
        cp -r "${OFFLINE_DEPS_DIR}/python-packages"/* "${pip_cache_dir}/" 2>/dev/null || true
    fi
    
    # Prepare npm packages
    local npm_cache_dir="${PROJECT_ROOT}/.npm-cache"
    mkdir -p "${npm_cache_dir}"
    if [ -d "${OFFLINE_DEPS_DIR}/npm-packages/node_modules" ]; then
        cp -r "${OFFLINE_DEPS_DIR}/npm-packages/node_modules" "${npm_cache_dir}/" 2>/dev/null || true
    fi
    
    success "Offline dependencies prepared"
}

# Build Docker images (offline)
build_docker_images() {
    log "Building Docker images (offline mode)..."
    
    if [ "$DRY_RUN" = false ]; then
        export OFFLINE_BUILD=true
        export NPM_CACHE_DIR="${PROJECT_ROOT}/.npm-cache"
        export OFFLINE_DEPS_DIR="${OFFLINE_DEPS_DIR}"
        
        log "  → Building backend image..."
        docker compose build \
            --build-arg OFFLINE_BUILD=true \
            fastapi-backend || error "Failed to build backend image"
        
        log "  → Building frontend image..."
        docker compose build \
            --build-arg OFFLINE_BUILD=true \
            --build-arg NPM_CACHE_DIR="${NPM_CACHE_DIR}" \
            --build-arg OFFLINE_DEPS_DIR="${OFFLINE_DEPS_DIR}" \
            react-frontend || error "Failed to build frontend image"
        
        success "Docker images built"
    else
        info "DRY-RUN: Would build Docker images"
    fi
}

# Run migrations
run_migrations() {
    log "Running database migrations..."
    
    if [ "$DRY_RUN" = false ]; then
        if ! docker compose ps fastapi-backend | grep -q "Up"; then
            log "Starting backend container for migrations..."
            docker compose up -d fastapi-backend
            sleep 10
        fi
        
        docker compose exec -T fastapi-backend alembic upgrade head || error "Migration failed"
        success "Migrations completed"
    else
        info "DRY-RUN: Would run database migrations"
    fi
}

# Restart services
restart_services() {
    log "Restarting services..."
    
    if [ "$DRY_RUN" = false ]; then
        docker compose down
        docker compose up -d
        success "Services restarted"
    else
        info "DRY-RUN: Would restart services"
    fi
}

# Health check
health_check() {
    log "Performing health check..."
    
    if [ "$DRY_RUN" = false ]; then
        sleep 10
        
        if curl -f -s http://localhost:8000/health > /dev/null 2>&1; then
            success "Backend health check passed"
        else
            warning "Backend health check failed (may need more time)"
        fi
        
        if curl -f -s http://localhost:3000 > /dev/null 2>&1; then
            success "Frontend health check passed"
        else
            warning "Frontend health check failed (may need more time)"
        fi
    else
        info "DRY-RUN: Would perform health check"
    fi
}

# Main function
main() {
    log "=== Offline Upgrade Script Started ==="
    
    if [ "$DRY_RUN" = true ]; then
        warning "DRY-RUN MODE: No changes will be made"
    fi
    
    # Check prerequisites
    check_prerequisites
    
    # Detect current version
    CURRENT_VERSION=$(detect_current_version)
    log "Current version: ${CURRENT_VERSION}"
    log "Target version: ${TARGET_VERSION}"
    
    # Check if upgrade is needed
    if [ "$CURRENT_VERSION" = "$TARGET_VERSION" ]; then
        warning "Already at version ${TARGET_VERSION}. No upgrade needed."
        exit 0
    fi
    
    # Confirm upgrade
    echo ""
    echo -e "${YELLOW}⚠️  WARNING: This will upgrade from v${CURRENT_VERSION} to v${TARGET_VERSION}${NC}"
    echo "Backup will be created at: ${BACKUP_DIR}"
    echo ""
    read -p "Do you want to continue? (yes/no): " confirm
    
    if [ "$confirm" != "yes" ]; then
        log "Upgrade cancelled by user"
        exit 0
    fi
    
    # Create backup
    create_backup
    
    # Load Docker images
    load_docker_images
    
    # Prepare offline dependencies
    prepare_offline_dependencies
    
    # Build Docker images
    build_docker_images
    
    # Run migrations
    run_migrations
    
    # Restart services
    ensure_vmware_runtime_configs
    restart_services
    
    # Health check
    health_check
    
    # Success
    echo ""
    success "Offline upgrade completed successfully!"
    log "Upgraded from v${CURRENT_VERSION} to v${TARGET_VERSION}"
    log "Backup location: ${BACKUP_DIR}"
    log "Log file: ${LOG_FILE}"
    echo ""
    info "Next steps:"
    info "1. Verify the application is working correctly"
    info "2. Check logs: docker compose logs"
    info "3. If issues occur, rollback using backup at: ${BACKUP_DIR}"
}

# Trap errors
trap 'error "Upgrade failed. Check logs at: ${LOG_FILE}"' ERR

# Run main
main

