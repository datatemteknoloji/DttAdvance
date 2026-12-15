#!/bin/bash
#
# DataCop Enterprise Platform - Upgrade Script
# Upgrades from one version to another (e.g., v1.0.0 -> v2.0.0)
#
# Usage:
#   cd /datacop
#   chmod +x scripts/upgrade.sh
#   ./scripts/upgrade.sh [TARGET_VERSION] [--dry-run]
#
# Example:
#   ./scripts/upgrade.sh v2.0.0
#   ./scripts/upgrade.sh v2.0.0 --dry-run  # Test mode
#

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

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
TARGET_VERSION="${1:-}"
DRY_RUN=false
BACKUP_DIR="${PROJECT_ROOT}/backup/upgrade_$(date +%Y%m%d_%H%M%S)"
LOG_FILE="${BACKUP_DIR}/upgrade.log"

# Parse arguments
if [[ "$*" == *"--dry-run"* ]]; then
    DRY_RUN=true
fi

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

# Check if running as root or with sudo
check_permissions() {
    if [ "$EUID" -ne 0 ] && ! sudo -n true 2>/dev/null; then
        error "This script requires root or sudo privileges"
    fi
}

# Detect current version
detect_current_version() {
    local version
    
    # Try to get version from git tag
    if [ -d "${PROJECT_ROOT}/.git" ]; then
        version=$(git describe --tags --exact-match 2>/dev/null || git describe --tags 2>/dev/null | cut -d'-' -f1 || echo "")
    fi
    
    # Try to get version from config.py
    if [ -z "$version" ] && [ -f "${PROJECT_ROOT}/backend/app/core/config.py" ]; then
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
    
    # Remove 'v' prefix if present
    version=$(echo "$version" | sed 's/^v//')
    echo "$version"
}

# Validate target version
validate_target_version() {
    if [ -z "$TARGET_VERSION" ]; then
        error "Target version is required. Usage: ./scripts/upgrade.sh [TARGET_VERSION]"
    fi
    
    # Remove 'v' prefix if present
    TARGET_VERSION=$(echo "$TARGET_VERSION" | sed 's/^v//')
    
    # Validate version format (X.Y.Z)
    if ! [[ "$TARGET_VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
        error "Invalid version format. Use X.Y.Z (e.g., 2.0.0)"
    fi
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
    
    # Backup docker volumes (if accessible)
    log "Backing up Docker volumes..."
    if [ "$DRY_RUN" = false ]; then
        docker compose down 2>/dev/null || true
        # Note: Volume backup requires additional steps (docker run with volume mount)
        # This is a simplified version
        info "Volume backup skipped (requires manual backup if needed)"
    else
        info "DRY-RUN: Would backup Docker volumes"
    fi
    
    success "Backup created at: ${BACKUP_DIR}"
}

# Check for new environment variables
check_env_variables() {
    log "Checking for new environment variables..."
    
    if [ ! -f "${PROJECT_ROOT}/.env" ]; then
        warning ".env file not found. Will be created from .env.example"
        return
    fi
    
    if [ -f "${PROJECT_ROOT}/.env.example" ]; then
        # Compare .env and .env.example
        local missing_vars
        missing_vars=$(comm -13 <(sort "${PROJECT_ROOT}/.env" | cut -d'=' -f1) <(sort "${PROJECT_ROOT}/.env.example" | cut -d'=' -f1 | grep -v "^#"))
        
        if [ -n "$missing_vars" ]; then
            warning "New environment variables detected in .env.example:"
            echo "$missing_vars"
            echo ""
            echo "Please update your .env file with these new variables before continuing."
            read -p "Press Enter to continue or Ctrl+C to abort..."
        fi
    fi
}

# Run database migrations
run_migrations() {
    log "Running database migrations..."
    
    if [ "$DRY_RUN" = false ]; then
        # Start backend container if not running
        if ! docker compose ps fastapi-backend | grep -q "Up"; then
            log "Starting backend container for migrations..."
            docker compose up -d fastapi-backend
            sleep 10  # Wait for container to be ready
        fi
        
        # Run migrations
        docker compose exec -T fastapi-backend alembic upgrade head || error "Migration failed"
        success "Migrations completed"
    else
        info "DRY-RUN: Would run database migrations"
    fi
}

# Update code (git checkout or extract package)
update_code() {
    log "Updating code to version ${TARGET_VERSION}..."
    
    if [ "$DRY_RUN" = true ]; then
        info "DRY-RUN: Would update code to version ${TARGET_VERSION}"
        return
    fi
    
    # If .git exists, use git checkout
    if [ -d "${PROJECT_ROOT}/.git" ]; then
        log "Using git to checkout version v${TARGET_VERSION}..."
        git fetch --tags 2>/dev/null || warning "Git fetch failed (continuing anyway)"
        git checkout "v${TARGET_VERSION}" 2>/dev/null || git checkout "${TARGET_VERSION}" 2>/dev/null || error "Failed to checkout version v${TARGET_VERSION}"
        success "Code updated to v${TARGET_VERSION}"
    else
        # If no git, assume deployment package is already extracted
        warning "No .git directory found. Assuming deployment package is already extracted."
        info "Please ensure you have extracted the deployment package for version ${TARGET_VERSION}"
        read -p "Press Enter to continue or Ctrl+C to abort..."
    fi
}

# Rebuild containers
rebuild_containers() {
    log "Rebuilding containers..."
    
    if [ "$DRY_RUN" = false ]; then
        docker compose build --no-cache || error "Container build failed"
        success "Containers rebuilt"
    else
        info "DRY-RUN: Would rebuild containers"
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
        sleep 10  # Wait for services to start
        
        # Check backend
        if curl -f -s http://localhost:8000/health > /dev/null 2>&1; then
            success "Backend health check passed"
        else
            warning "Backend health check failed (may need more time to start)"
        fi
        
        # Check frontend
        if curl -f -s http://localhost:3000 > /dev/null 2>&1; then
            success "Frontend health check passed"
        else
            warning "Frontend health check failed (may need more time to start)"
        fi
    else
        info "DRY-RUN: Would perform health check"
    fi
}

# Rollback function
rollback() {
    error "Upgrade failed. Rollback required."
    log "To rollback:"
    log "1. Restore database: docker compose exec -T postgres-auth-db psql -U postgres datacop_db < ${BACKUP_DIR}/database.sql"
    log "2. Restore .env: cp ${BACKUP_DIR}/.env.backup ${PROJECT_ROOT}/.env"
    log "3. Checkout previous version: git checkout v${CURRENT_VERSION}"
    log "4. Rebuild: docker compose build && docker compose up -d"
}

# Main upgrade process
main() {
    log "=== Upgrade Script Started ==="
    
    if [ "$DRY_RUN" = true ]; then
        warning "DRY-RUN MODE: No changes will be made"
    fi
    
    # Check permissions
    check_permissions
    
    # Detect current version
    CURRENT_VERSION=$(detect_current_version)
    log "Current version: ${CURRENT_VERSION}"
    
    # Validate target version
    validate_target_version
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
    
    # Check environment variables
    check_env_variables
    
    # Update code
    update_code
    ensure_vmware_runtime_configs
    
    # Rebuild containers
    rebuild_containers
    
    # Run migrations
    run_migrations
    
    # Restart services
    restart_services
    
    # Health check
    health_check
    
    # Success
    echo ""
    success "Upgrade completed successfully!"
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
trap 'rollback' ERR

# Run main
main

