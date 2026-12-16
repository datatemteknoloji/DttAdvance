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
# Env (optional):
#   OFFLINE_PIP_USE_DOCKER=1 — try pip download inside python:3.11-slim first (default; best match for backend image)
#   OFFLINE_PIP_USE_DOCKER=0 — skip Docker; use host pip (python3.11 -m pip, pip3, or pip)
#   DOCKER_PIP_DOWNLOAD_EXTRA_ARGS — extra args for docker run (e.g. SELinux)
#   OFFLINE_AUTO_REPAIR_MISSING=1 — if offline pip verify fails, retry missing wheels via python:3.11-slim (default)
#   OFFLINE_TRY_CONTAINER_EXPORT=1 — if verify still fails, run scripts/export_package_from_production.sh per missing package when fastapi-backend is running (default)
#   OFFLINE_EXPORT_CONTAINER — container/service name for export script (default: fastapi-backend)
#
# Output:
#   deployment_packages/DttAdvance-v2.0.0-offline-full.tar.gz (6-12GB)
#   Contains: code + scripts + docker-images + python-packages + npm-packages (+ empty binaries/)
#

set -euo pipefail

VERSION=${1:-"latest"}
TIMEOUT=${2:-1800}  # Default 30 dakika timeout
OUTPUT_DIR="deployment_packages"
PACKAGE_NAME="DttAdvance-${VERSION}"
FULL_PACKAGE_DIR="${OUTPUT_DIR}/${PACKAGE_NAME}-offline-full"
OFFLINE_DEPS_DIR="${FULL_PACKAGE_DIR}"
# Registry namespace for application images — must match docker-compose.yml (image: lines)
APP_IMAGE_REGISTRY="${APP_IMAGE_REGISTRY:-dttadvance}"
# Docker Compose image tag for fastapi-backend etc. (must match offline_install.sh)
sanitize_datacop_tag() {
    echo "${1:-latest}" | tr -cd 'a-zA-Z0-9._-' | cut -c1-120
}
DATACOP_IMAGE_TAG_EFFECTIVE="offline-$(sanitize_datacop_tag "${VERSION}")"
# Set PREBUILD_OFFLINE_IMAGES=0 to skip docker compose build during packaging (target must build online or use apt mirror).
PREBUILD_OFFLINE_IMAGES="${PREBUILD_OFFLINE_IMAGES:-1}"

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

# Docker bind mounts require absolute host paths; relative paths are rejected as invalid volume names.
_abspath_dir() {
    local d="${1:?}"
    mkdir -p "$d" 2>/dev/null || true
    (cd "$d" && pwd)
}

# Inside python:3.11-slim: install same build/runtime libs as backend Dockerfile (gssapi needs krb5-config; WeasyPrint needs cairo/pango).
# Args: full | spec (spec uses env PIP_SPEC in the container)
_docker_slim_pip_download_inner() {
    case "${1:?}" in
        full)
            cat <<'EOS'
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y --no-install-recommends \
  gcc python3-dev libffi-dev libkrb5-dev \
  libcairo2 libpango-1.0-0 libpangoft2-1.0-0 libgdk-pixbuf-2.0-0 shared-mime-info \
  >/dev/null
rm -rf /var/lib/apt/lists/*
pip install --no-cache-dir --upgrade pip setuptools wheel
pip download --no-cache-dir -r backend/requirements.txt -d /out
EOS
            ;;
        spec)
            cat <<'EOS'
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y --no-install-recommends \
  gcc python3-dev libffi-dev libkrb5-dev \
  libcairo2 libpango-1.0-0 libpangoft2-1.0-0 libgdk-pixbuf-2.0-0 shared-mime-info \
  >/dev/null
rm -rf /var/lib/apt/lists/*
pip install --no-cache-dir --upgrade pip setuptools wheel
pip download --no-cache-dir "${PIP_SPEC}" -d /out
EOS
            ;;
        *)
            error "_docker_slim_pip_download_inner: need full or spec"
            ;;
    esac
}

# Same APT toolchain as pip download / backend Dockerfile — plain slim image lacks krb5-config (gssapi build).
_docker_slim_verify_inner() {
    cat <<'EOS'
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y --no-install-recommends \
  gcc python3-dev libffi-dev libkrb5-dev \
  libcairo2 libpango-1.0-0 libpangoft2-1.0-0 libgdk-pixbuf-2.0-0 shared-mime-info \
  >/dev/null
rm -rf /var/lib/apt/lists/*
pip install --no-cache-dir --dry-run --no-index --find-links /wheels -r /req.txt
EOS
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
        timeout_cmd rsync -a --exclude='__pycache__' --exclude='*.pyc' --exclude='.pytest_cache' --exclude='.coverage' --exclude='htmlcov' --exclude='test_*.py' --exclude='*.log' --exclude='certs/*.pem' --exclude='*.keytab' --exclude='celerybeat-schedule*' --exclude='.pip-cache/download.log' "${PROJECT_ROOT}/backend/" "${FULL_PACKAGE_DIR}/backend/" || error "Failed to copy backend"
    else
        timeout_cmd tar --exclude='__pycache__' --exclude='*.pyc' --exclude='.pytest_cache' --exclude='.coverage' --exclude='htmlcov' --exclude='test_*.py' --exclude='*.log' --exclude='certs/*.pem' --exclude='*.keytab' --exclude='celerybeat-schedule*' -cf - -C "${PROJECT_ROOT}" backend/ | tar -xf - -C "${FULL_PACKAGE_DIR}/" || error "Failed to copy backend"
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
    
    # VMware runtime config: dev ortamının vCenter şifreleri / API token'ı pakete GİRMESİN.
    # Gerçek dosyaları şablonlarla değiştir (backend çalışma zamanında yeniden üretir).
    log "  → docker/prometheus-vmware (şablonlar, gizli bilgi içermez)"
    for cfg in prometheus-vmware.yml vmware-exporter-config.yml; do
        if [ -f "${PROJECT_ROOT}/docker/prometheus-vmware/${cfg}.example" ]; then
            cp "${PROJECT_ROOT}/docker/prometheus-vmware/${cfg}.example" "${FULL_PACKAGE_DIR}/docker/prometheus-vmware/${cfg}" || error "Failed to template ${cfg}"
        else
            error "Template missing: docker/prometheus-vmware/${cfg}.example"
        fi
    done
    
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
    if [ -f "${PROJECT_ROOT}/scripts/export_package_from_production.sh" ]; then
        cp "${PROJECT_ROOT}/scripts/export_package_from_production.sh" "${FULL_PACKAGE_DIR}/scripts/" || warning "Failed to copy export_package_from_production.sh"
    fi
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
    
    # Include pre-built application images (same tag as offline_install / DATACOP_IMAGE_TAG)
    if [ -f "${OFFLINE_DEPS_DIR}/docker-images/.prebuilt_app_images" ]; then
        local app_images=(
            "${APP_IMAGE_REGISTRY}/fastapi-backend:${DATACOP_IMAGE_TAG_EFFECTIVE}"
            "${APP_IMAGE_REGISTRY}/react-frontend:${DATACOP_IMAGE_TAG_EFFECTIVE}"
            "${APP_IMAGE_REGISTRY}/celery-worker:${DATACOP_IMAGE_TAG_EFFECTIVE}"
            "${APP_IMAGE_REGISTRY}/celery-beat:${DATACOP_IMAGE_TAG_EFFECTIVE}"
        )
        log "  → Adding pre-built application images to export..."
        for img in "${app_images[@]}"; do
            if docker image inspect "${img}" &>/dev/null; then
                pulled_images+=("${img}")
                echo "${img}" >> "${image_file}"
                success "Will save ${img}"
            else
                error "Pre-built image missing locally: ${img}. Run prebuild step successfully before export."
            fi
        done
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

# Extract PKG==VER specs from pip stderr/log (failed resolution lines)
_extract_failed_pip_specs_from_log() {
    local log_file="${1:?}"
    command -v python3 >/dev/null 2>&1 || return 0
    python3 - "$log_file" <<'PY'
import re, sys
path = sys.argv[1]
try:
    text = open(path, encoding="utf-8", errors="ignore").read()
except OSError:
    sys.exit(0)
specs = set()
for pat in (
    r"Could not find a version that satisfies the requirement ([^\s;]+)",
    r"No matching distribution found for ([^\s]+)",
):
    for m in re.finditer(pat, text):
        s = m.group(1).strip().strip("'\"")
        if s and "==" in s:
            specs.add(s)
print("\n".join(sorted(specs)))
PY
}

# Retry missing wheels using python:3.11-slim (same idea as pip inside backend image)
repair_missing_python_wheels() {
    local download_log="${1:?}"
    local abs_root="${2:?}"
    local abs_out="${3:?}"
    local py_img="${4:-python:3.11-slim}"

    abs_root="$(cd "${abs_root}" 2>/dev/null && pwd)" || abs_root="${2:?}"
    abs_out="$(cd "${abs_out}" 2>/dev/null && pwd)" || abs_out="${3:?}"

    [ "${OFFLINE_AUTO_REPAIR_MISSING:-1}" = "1" ] || return 1
    command -v docker >/dev/null 2>&1 || return 1
    docker info >/dev/null 2>&1 || return 1
    if ! docker image inspect "${py_img}" &>/dev/null; then
        docker pull "${py_img}" || return 1
    fi

    local specs
    specs="$(_extract_failed_pip_specs_from_log "${download_log}")"

    if [ -z "$(echo "${specs}" | tr -d '[:space:]')" ]; then
        log "  → Repair: no parsed \"missing package\" lines — retry full requirements via ${py_img}..."
        local _inner
        _inner="$(_docker_slim_pip_download_inner full)"
        # shellcheck disable=SC2086
        set +e
        timeout "${TIMEOUT}" docker run --rm \
            ${DOCKER_PIP_DOWNLOAD_EXTRA_ARGS:-} \
            -v "${abs_root}:/work:ro" \
            -v "${abs_out}:/out" \
            -w /work \
            "${py_img}" \
            bash -c "${_inner}" \
            2>&1 | tee -a "${download_log}"
        local _repair_full_rc=${PIPESTATUS[0]}
        set -e
        return "${_repair_full_rc}"
    fi

    log "  → Repair: downloading missing specs via ${py_img}..."
    while IFS= read -r spec; do
        [ -z "${spec// }" ] && continue
        log "     → pip download ${spec}"
        local _inner_spec
        _inner_spec="$(_docker_slim_pip_download_inner spec)"
        # shellcheck disable=SC2086
        timeout "${TIMEOUT}" docker run --rm \
            ${DOCKER_PIP_DOWNLOAD_EXTRA_ARGS:-} \
            -v "${abs_root}:/work:ro" \
            -v "${abs_out}:/out" \
            -w /work \
            -e PIP_SPEC="${spec}" \
            "${py_img}" \
            bash -c "${_inner_spec}" \
            2>&1 | tee -a "${download_log}" || warning "Repair failed for: ${spec}"
    done <<< "$(echo "${specs}")"
    return 0
}

# Same workflow as scripts/export_package_from_production.sh when backend container is up
try_export_missing_from_running_backend() {
    local download_log="${1:?}"
    local deps_dir="${2:?}"

    [ "${OFFLINE_TRY_CONTAINER_EXPORT:-1}" = "1" ] || return 1

    local SCRIPT_DIR
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    local export_script="${SCRIPT_DIR}/export_package_from_production.sh"
    [ -x "${export_script}" ] || return 1

    local cnt="${OFFLINE_EXPORT_CONTAINER:-fastapi-backend}"
    if ! docker ps --format '{{.Names}}' 2>/dev/null | grep -q "${cnt}"; then
        warning "Running container '${cnt}' not found — skip export_package_from_production repair"
        return 1
    fi

    local specs
    specs="$(_extract_failed_pip_specs_from_log "${download_log}")"
    if [ -z "$(echo "${specs}" | tr -d '[:space:]')" ]; then
        return 1
    fi

    log "  → Repair: export from production container (${cnt}) via export_package_from_production.sh..."
    while IFS= read -r spec; do
        [ -z "${spec// }" ] && continue
        local pkg ver
        pkg="${spec%%==*}"
        ver="${spec#*==}"
        if [ -z "$ver" ]; then
            warning "Skip unpinned spec: ${spec}"
            continue
        fi
        log "     → export ${pkg} ${ver}"
        # shellcheck disable=SC1090
        "${export_script}" "${pkg}" "${ver}" "${cnt}" "${deps_dir}" 2>&1 | tee -a "${download_log}" || warning "export_package_from_production failed for ${pkg}==${ver}"
    done <<< "$(echo "${specs}")"
    return 0
}

# Ensure pip can resolve requirements.txt with --no-index using only the download directory (matches Docker build)
verify_python_offline_closure() {
    local download_log="${1:?}"
    log "Verifying offline pip resolution (same as Docker OFFLINE_BUILD)..."
    
    if [ "${SKIP_OFFLINE_PIP_VERIFY:-0}" = "1" ]; then
        warning "SKIP_OFFLINE_PIP_VERIFY=1 — skipping docker-based pip verify (not recommended for release packages)"
        return 0
    fi
    
    if ! docker info &>/dev/null; then
        warning "Docker not available; skipping docker-based pip verify (ensure pip download succeeded)."
        return 0
    fi
    
    local py_img="python:3.11-slim"
    if ! docker image inspect "${py_img}" &>/dev/null; then
        log "  → Pulling ${py_img} for verification..."
        docker pull "${py_img}" || warning "Could not pull ${py_img}; skipping verify"
        if ! docker image inspect "${py_img}" &>/dev/null; then
            return 0
        fi
    fi
    
    local abs_pkg abs_req
    abs_pkg="$(cd "${OFFLINE_DEPS_DIR}/python-packages" && pwd)"
    abs_req="$(pwd -P 2>/dev/null || pwd)/backend/requirements.txt"
    if [ ! -f "${abs_req}" ]; then
        error "requirements.txt not found at ${abs_req}"
    fi
    
    local _verify_inner
    _verify_inner="$(_docker_slim_verify_inner)"
    set +e
    # shellcheck disable=SC2086
    docker run --rm \
        ${DOCKER_PIP_DOWNLOAD_EXTRA_ARGS:-} \
        -v "${abs_pkg}:/wheels:ro" \
        -v "${abs_req}:/req.txt:ro" \
        "${py_img}" \
        bash -c "${_verify_inner}" \
        2>&1 | tee -a "${download_log}"
    local v=${PIPESTATUS[0]}
    set -e
    if [ $v -ne 0 ]; then
        warning "Offline pip verify failed (dry-run in ${py_img} after apt: krb5/cairo like backend image)"
        return 1
    fi
    success "Offline pip verify passed (dry-run in ${py_img} with krb5/weasyprint system libs)"
    return 0
}

# Download Python packages (full dependency closure — no --no-deps)
# Prefer Docker python:3.11-slim when available (matches backend); otherwise host pip (python3.11 -m pip, pip3, pip).
download_python_packages() {
    log "Downloading Python packages (full dependency tree for offline pip install)..."
    
    if [ ! -f "backend/requirements.txt" ]; then
        error "backend/requirements.txt not found (run this script from the repository root, e.g. cd /datacop)"
    fi
    
    local download_log="${OFFLINE_DEPS_DIR}/python-packages/download.log"
    local failed_packages="${OFFLINE_DEPS_DIR}/python-packages/failed-packages.txt"
    : > "${failed_packages}"
    
    local abs_root
    abs_root="$(pwd -P 2>/dev/null || pwd)"
    local abs_out
    abs_out="$(_abspath_dir "${OFFLINE_DEPS_DIR}/python-packages")"
    
    local pip_exit_code=1
    local py_img="python:3.11-slim"
    
    set +e
    if [ "${OFFLINE_PIP_USE_DOCKER:-1}" = "1" ] && command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
        if ! docker image inspect "${py_img}" &>/dev/null; then
            log "  → Pulling ${py_img} for pip download..."
            docker pull "${py_img}" || warning "Could not pull ${py_img}"
        fi
        if docker image inspect "${py_img}" &>/dev/null; then
            log "  → pip download via Docker (${py_img}; apt installs krb5/cairo deps for gssapi & weasyprint, same as backend Dockerfile)..."
            local _inner_dl
            _inner_dl="$(_docker_slim_pip_download_inner full)"
            # shellcheck disable=SC2086
            timeout "${TIMEOUT}" docker run --rm \
                ${DOCKER_PIP_DOWNLOAD_EXTRA_ARGS:-} \
                -v "${abs_root}:/work:ro" \
                -v "${abs_out}:/out" \
                -w /work \
                "${py_img}" \
                bash -c "${_inner_dl}" \
                2>&1 | tee "${download_log}"
            pip_exit_code=${PIPESTATUS[0]}
        else
            warning "Docker image ${py_img} not available after pull — try: docker pull ${py_img}"
        fi
    elif [ "${OFFLINE_PIP_USE_DOCKER:-1}" = "1" ]; then
        warning "Docker not usable (daemon or docker info failed). Falling back to host pip."
    fi
    
    if [ "${pip_exit_code}" -ne 0 ]; then
        local pip_cmd=""
        if command -v python3.11 >/dev/null 2>&1 && python3.11 -m pip --version >/dev/null 2>&1; then
            pip_cmd="python3.11 -m pip"
        elif command -v pip3 >/dev/null 2>&1; then
            pip_cmd="pip3"
        elif command -v pip >/dev/null 2>&1; then
            pip_cmd="pip"
        fi
        if [ -n "${pip_cmd}" ]; then
            log "  → pip download on host: ${pip_cmd}"
            warning "Host pip may use a different Python than backend 3.11; binary wheels (e.g. psycopg2) should match Docker offline install. Prefer Docker when possible."
            # shellcheck disable=SC2086
            timeout "${TIMEOUT}" ${pip_cmd} download \
                -r backend/requirements.txt \
                -d "${abs_out}" \
                2>&1 | tee "${download_log}"
            pip_exit_code=${PIPESTATUS[0]}
        else
            error "pip download failed and no host pip found (install pip3 or python3.11-pip, or use Docker with ${py_img})"
        fi
    fi
    set -e
    
    if [ "${pip_exit_code}" -ne 0 ]; then
        error "pip download failed (exit ${pip_exit_code}). See ${download_log}"
    fi
    
    local downloaded_count
    downloaded_count=$(find "${OFFLINE_DEPS_DIR}/python-packages" -maxdepth 1 -type f \( -name "*.whl" -o -name "*.tar.gz" \) 2>/dev/null | wc -l | tr -d ' ')
    if [ "${downloaded_count}" -eq 0 ]; then
        error "No wheel/sdist files in python-packages after pip download"
    fi
    
    success "Python wheels downloaded (${downloaded_count} files). Verifying offline install closure..."
    
    local vrf=0
    verify_python_offline_closure "${download_log}" || vrf=$?
    
    if [ "${vrf}" -ne 0 ] && [ "${OFFLINE_AUTO_REPAIR_MISSING:-1}" = "1" ]; then
        log "Offline verify failed — attempting repair via ${py_img} (fills gaps e.g. weasyprint when host pip cannot resolve)..."
        repair_missing_python_wheels "${download_log}" "${abs_root}" "${abs_out}" "${py_img}" || true
        vrf=0
        verify_python_offline_closure "${download_log}" || vrf=$?
    fi
    
    if [ "${vrf}" -ne 0 ] && [ "${OFFLINE_TRY_CONTAINER_EXPORT:-1}" = "1" ]; then
        log "Offline verify still failing — attempting export_package_from_production.sh (needs running ${OFFLINE_EXPORT_CONTAINER:-fastapi-backend})..."
        try_export_missing_from_running_backend "${download_log}" "${OFFLINE_DEPS_DIR}" || true
        vrf=0
        verify_python_offline_closure "${download_log}" || vrf=$?
    fi
    
    if [ "${vrf}" -ne 0 ]; then
        error "Offline pip verify failed after repair attempts. See ${download_log}"
    fi
    
    local size
    size=$(du -sh "${OFFLINE_DEPS_DIR}/python-packages" 2>/dev/null | cut -f1 || echo "0")
    success "Python packages ready (${size})"
}

# Copy pip/npm caches into the staged package tree for docker compose build
prepare_package_build_caches() {
    log "Staging backend/.pip-cache and frontend/.npm-cache inside package directory..."
    mkdir -p "${FULL_PACKAGE_DIR}/backend/.pip-cache"
    mkdir -p "${FULL_PACKAGE_DIR}/frontend/.npm-cache"
    rm -rf "${FULL_PACKAGE_DIR}/backend/.pip-cache"/*
    rm -rf "${FULL_PACKAGE_DIR}/frontend/.npm-cache/node_modules"
    
    if ! cp -r "${OFFLINE_DEPS_DIR}/python-packages"/* "${FULL_PACKAGE_DIR}/backend/.pip-cache/" 2>/dev/null; then
        error "Failed to copy python-packages into ${FULL_PACKAGE_DIR}/backend/.pip-cache"
    fi
    if [ ! -d "${OFFLINE_DEPS_DIR}/npm-packages/node_modules" ]; then
        error "npm-packages/node_modules missing — npm download must run before prepare_package_build_caches"
    fi
    cp -r "${OFFLINE_DEPS_DIR}/npm-packages/node_modules" "${FULL_PACKAGE_DIR}/frontend/.npm-cache/" || error "Failed to copy node_modules"
    success "Package build caches staged"
}

# Build application images on the packaging machine (has internet for APT during docker build)
prebuild_application_images() {
    if [ "${PREBUILD_OFFLINE_IMAGES}" != "1" ]; then
        warning "PREBUILD_OFFLINE_IMAGES!=1 — skipping docker compose build; target host must build images (needs Debian/PyPI access during build) or use a machine with network for packaging."
        rm -f "${FULL_PACKAGE_DIR}/docker-images/.prebuilt_app_images"
        return 0
    fi
    
    log "Pre-building application Docker images (${APP_IMAGE_REGISTRY}/*:${DATACOP_IMAGE_TAG_EFFECTIVE})..."
    prepare_package_build_caches
    
    (
        cd "${FULL_PACKAGE_DIR}"
        export APP_BASE_DIR="$(pwd)"
        export DATACOP_IMAGE_TAG="${DATACOP_IMAGE_TAG_EFFECTIVE}"
        touch .env 2>/dev/null || true
        # docker-compose.yml, redis için REDIS_PASSWORD'u zorunlu kılar (${VAR:?}); build sırasında
        # kullanılmaz, yalnızca compose interpolasyonunu geçmek için placeholder verilir.
        export REDIS_PASSWORD="${REDIS_PASSWORD:-build-time-placeholder-not-used}"
        
        docker compose build \
            --build-arg OFFLINE_BUILD=true \
            --build-arg NPM_CACHE_DIR=".npm-cache" \
            fastapi-backend react-frontend celery-worker celery-beat
    ) || error "Pre-build of application images failed. Fix errors above, or set PREBUILD_OFFLINE_IMAGES=0 and build on a host with network."

    mkdir -p "${FULL_PACKAGE_DIR}/docker-images"
    echo "DATACOP_IMAGE_TAG=${DATACOP_IMAGE_TAG_EFFECTIVE}" > "${FULL_PACKAGE_DIR}/docker-images/.prebuilt_app_images"
    success "Application images tagged: ${APP_IMAGE_REGISTRY}/fastapi-backend:${DATACOP_IMAGE_TAG_EFFECTIVE} (and react/celery variants)"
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
    local repo_root
    repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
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
        cd "${repo_root}" || error "Cannot cd to repository root before removing npm temp dir"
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
    cd "${repo_root}" || error "Cannot cd to repository root after npm download"
    success "npm packages downloaded (${size})"
}

# Legacy: keep empty binaries/ for package layout compatibility (Trivy/Nuclei removed)
prepare_binaries_dir() {
    log "Preparing binaries directory (no scanner binaries)..."
    local binaries_dir="${OFFLINE_DEPS_DIR}/binaries"
    mkdir -p "${binaries_dir}"
    echo "# Offline package layout placeholder (Trivy/Nuclei not used)." > "${binaries_dir}/binaries-info.txt"
    success "Binaries directory ready"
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
    
    # Gizli/ortama özgü dosyalar pakete GİRMESİN. Paket mevcut kurulumun üzerine açılabildiği için
    # bu dosyalar müşterinin gerçek .env'sini ve kendi SSL sertifikasını EZERDİ:
    #  - .env: build sırasında compose için oluşturulan boş dosya
    #  - docker/nginx/ssl, docker/grafana-vmware/ssl: geliştirme ortamına ait sertifika/özel anahtar
    # install.sh yeni kurulumda sertifikayı kendisi üretir; yükseltmede müşterinin sertifikası korunur.
    log "  → Removing environment-specific secrets (.env, SSL keys/certs) from package..."
    rm -f "${FULL_PACKAGE_DIR}/.env"
    for ssl_dir in nginx/ssl grafana-vmware/ssl; do
        rm -rf "${FULL_PACKAGE_DIR}/docker/${ssl_dir}"
        mkdir -p "${FULL_PACKAGE_DIR}/docker/${ssl_dir}"
        touch "${FULL_PACKAGE_DIR}/docker/${ssl_dir}/.gitkeep"
    done
    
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
- **Dependencies**: Docker images, Python packages, npm packages

## Package Contents

### Code & Scripts
- \`backend/\`: Backend source code
- \`frontend/\`: Frontend source code
- \`docker/\`: Docker configurations
- \`scripts/\`: Installation scripts (install.sh, offline_install.sh)
- \`docker-compose.yml\`: Docker Compose configuration

### Dependencies
- \`docker-images/\`: Docker images (exported as tar archive)
- \`python-packages/\`: Python packages (pip download)
- \`npm-packages/\`: npm packages (node_modules)
- \`binaries/\`: Placeholder (optional; legacy layout)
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
- Load Docker images (base images + **pre-built** \`dttadvance/*\` application images when the package was built with default settings)
- Prepare Python and npm packages (for optional local rebuilds)
- Prepare binaries dir
- Skip \`docker compose build\` on the target when pre-built images are present (true air-gap: no apt/pip during install)
- Start containers

## Manual Package Export from Production

If some packages failed to download, you can export them from your production environment:

\`\`\`bash
# Use helper script (recommended)
./scripts/export_package_from_production.sh PACKAGE_NAME VERSION [CONTAINER_NAME]

# Example:
./scripts/export_package_from_production.sh weasyprint 67.0 fastapi-backend
\`\`\`

## Packaging options (on the build machine)

- **Default:** \`PREBUILD_OFFLINE_IMAGES=1\` runs \`docker compose build\` and saves \`dttadvance/*\` images into \`docker-images.tar\` — recommended for **air-gapped** installs (no Debian/apt or PyPI on the target during install).
- **Skip pre-build:** \`PREBUILD_OFFLINE_IMAGES=0 ./scripts/create_offline_dependencies.sh ...\` produces smaller scripts-only workflow; the target must run \`docker compose build\` (needs Debian mirrors / reliable pip cache).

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
    
    local SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    local PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
    cd "${PROJECT_ROOT}" || error "Cannot cd to ${PROJECT_ROOT}"
    
    # Check prerequisites
    check_prerequisites
    
    # Create output directory
    create_output_dir
    
    # Copy deployment content (code + scripts)
    copy_deployment_content
    
    # Python wheels (full closure) — must run before pre-build / docker save
    download_python_packages
    
    # npm packages for frontend offline copy step
    download_npm_packages
    
    # Build dttadvance/* images on this machine (recommended for air-gapped targets)
    prebuild_application_images
    
    # Pull base images + save single tar (bases + pre-built app images)
    export_docker_images
    
    # Binaries directory (legacy layout; no Trivy/Nuclei)
    prepare_binaries_dir
    
    # Create README
    create_readme
    
    # Create package archive
    create_package
    
    # Summary
    echo ""
    success "Complete offline package created successfully!"
    log "Package location: ${OUTPUT_DIR}/${PACKAGE_NAME}-offline-full.tar.gz"
    log "Package contains: Code + Scripts + Docker Images + Python Packages + npm Packages (+ pre-built ${APP_IMAGE_REGISTRY}/* images when enabled)"
    echo ""
    
    info "Next steps:"
    info "1. Transfer: ${OUTPUT_DIR}/${PACKAGE_NAME}-offline-full.tar.gz"
    info "2. Extract and run: cd ${PACKAGE_NAME}-offline-full && ./scripts/offline_install.sh"
    info "   (Package includes pre-built ${APP_IMAGE_REGISTRY}/* images when PREBUILD_OFFLINE_IMAGES=1 — default)"
}

# Run main
main

