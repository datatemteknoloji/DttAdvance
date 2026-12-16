#!/bin/bash
#
# DataCop Enterprise Platform - Installation Script
# TR/EN language support
#
# Usage:
#   cd /datacop
#   chmod +x scripts/install.sh
#   ./scripts/install.sh
#
# This script will:
#   1. Ask for language selection (TR/EN)
#   2. Collect user input (APP_BASE_DIR, APP_NAME, APP_HOSTNAME, APP_DOMAIN)
#   3. Generate secure passwords and keys automatically
#   4. Create .env file with all values
#   5. Create directory structure
#   6. Setup syslog/rsyslog configuration
#   7. Set proper file permissions
#

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

# Language (default: EN)
LANG="en"

# Colors for output (if terminal supports it)
if [ -t 1 ]; then
    RED='\033[0;31m'
    GREEN='\033[0;32m'
    YELLOW='\033[1;33m'
    BLUE='\033[0;34m'
    NC='\033[0m' # No Color
else
    RED=""
    GREEN=""
    YELLOW=""
    BLUE=""
    NC=""
fi

# ============================================================================
# Translation Function
# ============================================================================

t() {
    local key=$1
    if [ "$LANG" = "tr" ]; then
        case $key in
            "title") echo "=== DataCop Enterprise Platform - Kurulum ===" ;;
            "select_language") echo "Lütfen dil seçin:" ;;
            "language_en") echo "1) English (EN)" ;;
            "language_tr") echo "2) Türkçe (TR)" ;;
            "language_prompt") echo "Seçim [1/2]: " ;;
            "app_base_dir") echo "Uygulama ana dizini" ;;
            "app_name") echo "Uygulama adı" ;;
            "app_hostname") echo "Hostname (FQDN)" ;;
            "app_domain") echo "Domain (base domain)" ;;
            "root_password") echo "Root kullanıcı şifresi" ;;
            "auto_detect") echo "Otomatik algılama" ;;
            "generating") echo "Şifreler ve anahtarlar oluşturuluyor..." ;;
            "creating_env") echo ".env dosyası oluşturuluyor..." ;;
            "creating_dirs") echo "Dizin yapısı oluşturuluyor..." ;;
            "setting_permissions") echo "Dosya izinleri ayarlanıyor..." ;;
            "setup_syslog") echo "Syslog/rsyslog yapılandırması oluşturuluyor..." ;;
            "syslog_dir_created") echo "Syslog dizini oluşturuldu" ;;
            "syslog_file_created") echo "Syslog dosyası oluşturuldu" ;;
            "rsyslog_config_created") echo "rsyslog konfigürasyonu oluşturuldu" ;;
            "rsyslog_config_exists") echo "rsyslog konfigürasyonu zaten mevcut" ;;
            "rsyslog_reloaded") echo "rsyslog servisi yeniden yüklendi" ;;
            "completed") echo "Kurulum tamamlandı!" ;;
            "env_file_location") echo ".env dosyası oluşturuldu:" ;;
            "next_steps") echo "Sonraki adımlar:" ;;
            "next_step_compose") echo "1. docker compose up -d --build --scale nginx=0" ;;
            "next_step_http_access") echo "2. HTTP üzerinden erişim: http://IP:3000 (frontend) veya http://IP:8000 (backend API)" ;;
            "next_step_certificates") echo "3. AD ve Nginx sertifikalarını oluşturun (UI'dan)" ;;
            "next_step_nginx") echo "4. Nginx'i başlatın: docker compose up -d nginx" ;;
            "next_step_https_access") echo "2. HTTPS üzerinden erişim: https://IP veya https://domain" ;;
            "generating_certificate") echo "Self-signed SSL sertifikası oluşturuluyor..." ;;
            "certificate_created") echo "Self-signed sertifika oluşturuldu" ;;
            "certificate_failed") echo "Self-signed sertifika oluşturulamadı" ;;
            "certificate_warning") echo "Bu bir self-signed sertifikadır. Tarayıcılar güvenlik uyarısı gösterecektir (bu normaldir)." ;;
            "certificate_replace_note") echo "Daha sonra CA-signed sertifika ile değiştirebilirsiniz (UI'dan)." ;;
            "next_step_compose_https") echo "1. docker compose up -d --build" ;;
            "next_step_replace_certificate") echo "3. (Opsiyonel) CA-signed sertifika ile değiştirin (UI'dan)" ;;
            "certificate_note") echo "Uygulama self-signed sertifika ile HTTPS üzerinden başlayacaktır." ;;
            "error_required") echo "Hata: Gerekli alan" ;;
            "error_invalid") echo "Hata: Geçersiz değer" ;;
            "cleaning_environment") echo "Mevcut ortam temizleniyor..." ;;
        esac
    else
        case $key in
            "title") echo "=== DataCop Enterprise Platform - Installation ===" ;;
            "select_language") echo "Please select language:" ;;
            "language_en") echo "1) English (EN)" ;;
            "language_tr") echo "2) Türkçe (TR)" ;;
            "language_prompt") echo "Choice [1/2]: " ;;
            "app_base_dir") echo "Application base directory" ;;
            "app_name") echo "Application name" ;;
            "app_hostname") echo "Hostname (FQDN)" ;;
            "app_domain") echo "Domain (base domain)" ;;
            "root_password") echo "Root user password" ;;
            "auto_detect") echo "Auto-detect" ;;
            "generating") echo "Generating passwords and keys..." ;;
            "creating_env") echo "Creating .env file..." ;;
            "creating_dirs") echo "Creating directory structure..." ;;
            "setting_permissions") echo "Setting file permissions..." ;;
            "setup_syslog") echo "Setting up syslog/rsyslog configuration..." ;;
            "syslog_dir_created") echo "Syslog directory created" ;;
            "syslog_file_created") echo "Syslog file created" ;;
            "rsyslog_config_created") echo "rsyslog configuration created" ;;
            "rsyslog_config_exists") echo "rsyslog configuration already exists" ;;
            "rsyslog_reloaded") echo "rsyslog service reloaded" ;;
            "completed") echo "Installation completed!" ;;
            "env_file_location") echo ".env file created at:" ;;
            "next_steps") echo "Next steps:" ;;
            "next_step_compose") echo "1. docker compose up -d --build --scale nginx=0" ;;
            "next_step_http_access") echo "2. Access via HTTP: http://IP:3000 (frontend) or http://IP:8000 (backend API)" ;;
            "next_step_certificates") echo "3. Create AD and Nginx certificates (via UI)" ;;
            "next_step_nginx") echo "4. Start Nginx: docker compose up -d nginx" ;;
            "next_step_https_access") echo "2. Access via HTTPS: https://IP or https://domain" ;;
            "generating_certificate") echo "Generating self-signed SSL certificate..." ;;
            "certificate_created") echo "Self-signed certificate created" ;;
            "certificate_failed") echo "Failed to generate self-signed certificate" ;;
            "certificate_warning") echo "This is a self-signed certificate. Browsers will show a security warning (this is normal)." ;;
            "certificate_replace_note") echo "You can replace it with a CA-signed certificate later (via UI)." ;;
            "next_step_compose_https") echo "1. docker compose up -d --build" ;;
            "next_step_replace_certificate") echo "3. (Optional) Replace with CA-signed certificate (via UI)" ;;
            "certificate_note") echo "Application will start with HTTPS using self-signed certificate." ;;
            "error_required") echo "Error: Required field" ;;
            "error_invalid") echo "Error: Invalid value" ;;
            "cleaning_environment") echo "Cleaning existing environment..." ;;
        esac
    fi
}

# ============================================================================
# Language Selection
# ============================================================================

select_language() {
    echo ""
    echo "$(t title)"
    echo ""
    echo "$(t select_language)"
    echo "$(t language_en)"
    echo "$(t language_tr)"
    read -p "$(t language_prompt)" lang_choice
    
    case $lang_choice in
        1) LANG="en" ;;
        2) LANG="tr" ;;
        *) LANG="en" ;;  # Default: EN
    esac
    
    echo ""
}

# ============================================================================
# APP_NAME Normalization
# ============================================================================

normalize_app_name() {
    local name="$1"
    # Convert to lowercase
    name=$(echo "$name" | tr '[:upper:]' '[:lower:]')
    # Replace special chars with hyphens
    name=$(echo "$name" | sed 's/[^a-z0-9]/-/g')
    # Replace multiple hyphens with single
    name=$(echo "$name" | sed 's/-\+/-/g')
    # Remove leading/trailing hyphens
    name=$(echo "$name" | sed 's/^-\|-$//g')
    # Fallback
    echo "${name:-datacop}"
}

# ============================================================================
# Cleanup Existing Environment
# ============================================================================

cleanup_existing_environment() {
    echo ""
    printf "${BLUE}%s${NC}\n" "$(t cleaning_environment)"
    
    # Check if docker-compose.yml exists
    if [ ! -f "${PROJECT_ROOT}/docker-compose.yml" ]; then
        echo "  → docker-compose.yml not found, skipping cleanup"
        return 0
    fi
    
    # Check if Docker Compose is available
    if ! command -v docker >/dev/null 2>&1; then
        echo "  → Docker not found, skipping cleanup"
        return 0
    fi
    
    # Determine project name from directory or use default
    local project_name
    project_name=$(basename "${PROJECT_ROOT}" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9]/-/g')
    
    cd "${PROJECT_ROOT}"
    
    # Check if containers exist (running or stopped)
    local containers_exist
    # Not: set -o pipefail altında compose hata verirse (ör. temiz kurulumda .env yok ve
    # REDIS_PASSWORD zorunlu) eski "|| echo 0" çıktıya ikinci bir "0" ekleyip aritmetiği bozuyordu.
    containers_exist=$(docker compose -p "${project_name}" ps -a -q 2>/dev/null | wc -l | tr -d ' \n' || true)
    containers_exist=$(printf '%s' "${containers_exist}" | tail -n1 | tr -cd '0-9')
    containers_exist=$(( ${containers_exist:-0} + 0 ))
    
    # Check if volumes exist (by checking docker compose config output)
    local volumes_exist
    volumes_exist=$(docker compose -p "${project_name}" config --volumes 2>/dev/null | while read vol; do
        docker volume ls -q --filter "name=${project_name}_${vol}" 2>/dev/null | wc -l
    done | awk '{sum+=$1} END {print sum+0}' || true)
    volumes_exist=$(printf '%s' "${volumes_exist}" | tail -n1 | tr -cd '0-9')
    volumes_exist=$(( ${volumes_exist:-0} + 0 ))
    
    if [ "$containers_exist" -gt 0 ] || [ "$volumes_exist" -gt 0 ]; then
        echo "  → Stopping existing containers and removing volumes..."
        docker compose -p "${project_name}" down -v 2>/dev/null || true
        # Wait a bit for cleanup to complete
        sleep 2
        printf "${GREEN}✓${NC} Environment cleaned up\n"
    else
        echo "  → No existing containers or volumes found"
    fi
}

# ============================================================================
# User Input Collection
# ============================================================================

collect_user_input() {
    echo ""
    read -p "$(t app_base_dir) [${PROJECT_ROOT}]: " APP_BASE_DIR
    APP_BASE_DIR=${APP_BASE_DIR:-${PROJECT_ROOT}}
    
    # Validate APP_BASE_DIR
    if [ -z "$APP_BASE_DIR" ]; then
        printf "${RED}%s: APP_BASE_DIR${NC}\n" "$(t error_required)" >&2
        exit 1
    fi
    
    read -p "$(t app_name) [DttAdvance Enterprise Platform]: " APP_NAME
    APP_NAME=${APP_NAME:-DttAdvance Enterprise Platform}
    
    # Validate APP_NAME
    if [ -z "$APP_NAME" ]; then
        printf "${RED}%s: APP_NAME${NC}\n" "$(t error_required)" >&2
        exit 1
    fi
    
    read -p "$(t app_hostname) [$(t auto_detect)]: " APP_HOSTNAME
    # Auto-detect if empty
    if [ -z "$APP_HOSTNAME" ]; then
        APP_HOSTNAME=$(hostname -f 2>/dev/null || echo "")
    fi
    
    read -p "$(t app_domain) [$(t auto_detect)]: " APP_DOMAIN
    # Auto-detect if empty
    if [ -z "$APP_DOMAIN" ]; then
        # Derive from hostname if available
        if [ -n "$APP_HOSTNAME" ] && [[ "$APP_HOSTNAME" == *.* ]]; then
            # Extract domain from FQDN (e.g., datacop.datatem.local -> datatem.local)
            APP_DOMAIN=$(echo "$APP_HOSTNAME" | sed 's/^[^.]*\.//')
        else
            APP_DOMAIN=$(hostname -f 2>/dev/null | sed 's/^[^.]*\.//' || echo "")
        fi
    fi
    
    read -p "$(t root_password) [root123]: " ROOT_PASSWORD
    ROOT_PASSWORD=${ROOT_PASSWORD:-root123}
    
    # Validate ROOT_PASSWORD
    if [ -z "$ROOT_PASSWORD" ]; then
        printf "${RED}%s: ROOT_PASSWORD${NC}\n" "$(t error_required)" >&2
        exit 1
    fi
}

# ============================================================================
# Generate Self-Signed Certificate
# ============================================================================

generate_self_signed_certificate() {
    local domain="$1"
    local ssl_dir="${APP_BASE_DIR}/docker/nginx/ssl"
    
    echo ""
    printf "${BLUE}%s${NC}\n" "$(t generating_certificate)"
    
    # Check if openssl is available
    if ! command -v openssl >/dev/null 2>&1; then
        printf "${YELLOW}⚠${NC} openssl not found, skipping self-signed certificate generation\n" >&2
        echo "    You can generate it later via UI (Settings → General → Nginx SSL Certificates)"
        return 1
    fi
    
    # Ensure SSL directory exists
    mkdir -p "$ssl_dir"
    
    # Extract parent domain for wildcard (e.g., dttadvance.kocsistem.com.tr -> *.kocsistem.com.tr)
    local parent_domain=""
    if [[ "$domain" == *.* ]]; then
        # Extract parent domain (everything after first dot)
        parent_domain=$(echo "$domain" | sed 's/^[^.]*\.//')
    else
        parent_domain="$domain"
    fi
    
    # Get subject info from environment variables or use defaults
    local country="${CSR_COUNTRY:-TR}"
    local state="${CSR_STATE:-Istanbul}"
    local locality="${CSR_LOCALITY:-Istanbul}"
    local organization="${CSR_ORGANIZATION:-${APP_NAME}}"
    
    # Build SAN (Subject Alternative Names)
    local san_ext="DNS:${domain}"
    
    # Add wildcard for parent domain
    if [ -n "$parent_domain" ] && [ "$parent_domain" != "$domain" ]; then
        san_ext="${san_ext},DNS:*.${parent_domain}"
    fi
    
    # Add IP address if APP_IP is set (will be empty during installation, but check anyway)
    if [ -n "${APP_IP:-}" ] && [[ "$APP_IP" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
        san_ext="${san_ext},IP:${APP_IP}"
    fi
    
    # Generate self-signed certificate
    if openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
        -keyout "${ssl_dir}/key.pem" \
        -out "${ssl_dir}/cert.pem" \
        -subj "/C=${country}/ST=${state}/L=${locality}/O=${organization}/CN=${domain}" \
        -addext "subjectAltName=${san_ext}" 2>/dev/null; then
        
        # Set proper permissions
        chmod 644 "${ssl_dir}/cert.pem"
        chmod 600 "${ssl_dir}/key.pem"
        
        printf "${GREEN}✓${NC} %s: %s\n" "$(t certificate_created)" "${domain}"
        echo "    Certificate: ${ssl_dir}/cert.pem"
        echo "    Private Key: ${ssl_dir}/key.pem"
        printf "    ${YELLOW}⚠${NC} %s\n" "$(t certificate_warning)"
        echo "    $(t certificate_replace_note)"
        return 0
    else
        printf "${RED}✗${NC} %s\n" "$(t certificate_failed)" >&2
        echo "    You can generate it later via UI (Settings → General → Nginx SSL Certificates)" >&2
        return 1
    fi
}

# ============================================================================
# Check and Install Python Dependencies
# ============================================================================

check_and_install_python_dependencies() {
    echo ""
    printf "${BLUE}Checking Python dependencies...${NC}\n"
    
    local missing_packages=()
    local failed_packages=()
    
    # Check Python 3
    if ! command -v python3 >/dev/null 2>&1; then
        echo "  → Python3 not found, attempting to install..."
        if sudo dnf install python3 -y >/dev/null 2>&1; then
            printf "${GREEN}✓${NC} Python3 installed successfully\n"
        else
            printf "${RED}✗${NC} Failed to install Python3 via DNF\n" >&2
            failed_packages+=("python3")
        fi
    else
        printf "${GREEN}✓${NC} Python3 already installed\n"
    fi
    
    # Check pip
    if ! command -v pip3 >/dev/null 2>&1 && ! python3 -m pip --version >/dev/null 2>&1; then
        echo "  → pip3 not found, attempting to install..."
        if sudo dnf install python3-pip -y >/dev/null 2>&1; then
            printf "${GREEN}✓${NC} pip3 installed successfully\n"
        else
            printf "${RED}✗${NC} Failed to install pip3 via DNF\n" >&2
            failed_packages+=("python3-pip")
        fi
    else
        printf "${GREEN}✓${NC} pip3 already installed\n"
    fi
    
    # Check cryptography
    if ! python3 -c "import cryptography" >/dev/null 2>&1; then
        echo "  → cryptography package not found, attempting to install..."
        if sudo dnf install python3-cryptography -y >/dev/null 2>&1; then
            printf "${GREEN}✓${NC} python3-cryptography installed successfully\n"
        else
            printf "${RED}✗${NC} Failed to install python3-cryptography via DNF\n" >&2
            failed_packages+=("python3-cryptography")
        fi
    else
        printf "${GREEN}✓${NC} cryptography package already installed\n"
    fi
    
    # Show warning if any packages failed to install
    if [ ${#failed_packages[@]} -gt 0 ]; then
        echo ""
        printf "${YELLOW}⚠${NC} Warning: The following packages could not be installed via DNF:\n" >&2
        for pkg in "${failed_packages[@]}"; do
            printf "    - %s\n" "$pkg" >&2
        done
        echo "" >&2
        printf "${YELLOW}⚠${NC} Please install them manually:\n" >&2
        printf "    sudo dnf install %s -y\n" "${failed_packages[*]}" >&2
        echo "" >&2
        printf "${YELLOW}⚠${NC} Or use pip (if available):\n" >&2
        if [[ " ${failed_packages[@]} " =~ " python3-cryptography " ]]; then
            printf "    pip3 install cryptography\n" >&2
        fi
        echo "" >&2
        printf "${YELLOW}⚠${NC} The installation will continue, but encryption features may not work properly.\n" >&2
        echo "" >&2
    fi
}

# ============================================================================
# Generate Passwords and Keys
# ============================================================================

generate_secrets() {
    echo ""
    printf "${BLUE}%s${NC}\n" "$(t generating)"
    
    # Initialize encryption_available flag (will be set in encryption section)
    ENCRYPTION_AVAILABLE=false
    
    # Database passwords (base64, 32 bytes = 256 bits)
    POSTGRES_PASSWORD=$(openssl rand -base64 32 | tr -d '\n')
    GRAFANA_DB_PASSWORD=$(openssl rand -base64 32 | tr -d '\n')
    GRAFANA_VMWARE_DB_PASSWORD=$(openssl rand -base64 32 | tr -d '\n')
    
    # Security keys (hex, 32 bytes = 256 bits)
    SECRET_KEY=$(openssl rand -hex 32 | tr -d '\n')
    INTERNAL_API_TOKEN=$(openssl rand -hex 32 | tr -d '\n')
    
    # MASTER_ENCRYPTION_KEY (Fernet key format, base64url encoded 32 bytes)
    # This must be in Fernet key format (not hex) to match setup_environment.py
    MASTER_ENCRYPTION_KEY=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" 2>/dev/null || echo "")
    if [ -z "$MASTER_ENCRYPTION_KEY" ]; then
        printf "${YELLOW}Warning: Python cryptography not available, generating MASTER_ENCRYPTION_KEY with openssl${NC}\n" >&2
        # Fallback: generate hex and convert to base64url (Fernet format)
        MASTER_ENCRYPTION_KEY_HEX=$(openssl rand -hex 32 | tr -d '\n')
        MASTER_ENCRYPTION_KEY=$(python3 -c "
import binascii
from base64 import urlsafe_b64encode
key_bytes = binascii.unhexlify('${MASTER_ENCRYPTION_KEY_HEX}')
print(urlsafe_b64encode(key_bytes).decode('utf-8'))
" 2>/dev/null || echo "")
        if [ -z "$MASTER_ENCRYPTION_KEY" ]; then
            printf "${RED}Error: Failed to generate MASTER_ENCRYPTION_KEY${NC}\n" >&2
            exit 1
        fi
    fi
    
    # Encryption Key (Fernet key, base64url encoded 32 bytes)
    ENCRYPTION_KEY=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" 2>/dev/null || echo "")
    if [ -z "$ENCRYPTION_KEY" ]; then
        printf "${YELLOW}Warning: Python cryptography not available, generating ENCRYPTION_KEY with openssl${NC}\n" >&2
        ENCRYPTION_KEY=$(openssl rand -base64 32 | tr -d '\n')
    fi
    
    # Grafana admin password (base64, 16 bytes = 128 bits)
    GRAFANA_ADMIN_PASSWORD=$(openssl rand -base64 16 | tr -d '\n')
    
    # Optional: Redis password
    REDIS_PASSWORD=$(openssl rand -base64 32 | tr -d '\n')
    
    # Encrypt all passwords and keys using MASTER_ENCRYPTION_KEY (Fernet)
    # MASTER_ENCRYPTION_KEY is now in Fernet key format (base64url encoded)
    # Fallback: If Python3 or cryptography is not available, use plain passwords
    local encryption_available=false
    if command -v python3 >/dev/null 2>&1 && python3 -c "import cryptography" >/dev/null 2>&1; then
        encryption_available=true
    fi
    
    if [ "$encryption_available" = true ]; then
        # Encrypt all values using Python (using heredoc for safer variable handling)
        # Use separate Python calls for each encrypted value to avoid bash variable escaping issues
        ENCRYPTED_ROOT_PASSWORD=$(MASTER_KEY="${MASTER_ENCRYPTION_KEY}" VALUE="${ROOT_PASSWORD}" python3 << 'PYEOF'
from cryptography.fernet import Fernet
import base64
import sys
import os
master_key = os.environ['MASTER_KEY']
value = os.environ['VALUE']
try:
    f = Fernet(master_key.encode('utf-8'))
    encrypted = base64.b64encode(f.encrypt(value.encode('utf-8'))).decode('utf-8')
    print(encrypted)
except Exception as e:
    print(f'Error: {e}', file=sys.stderr)
    sys.exit(1)
PYEOF
) || encryption_available=false
        
        if [ "$encryption_available" = true ]; then
            ENCRYPTED_POSTGRES_PASSWORD=$(MASTER_KEY="${MASTER_ENCRYPTION_KEY}" VALUE="${POSTGRES_PASSWORD}" python3 << 'PYEOF'
from cryptography.fernet import Fernet
import base64
import sys
import os
master_key = os.environ['MASTER_KEY']
value = os.environ['VALUE']
try:
    f = Fernet(master_key.encode('utf-8'))
    encrypted = base64.b64encode(f.encrypt(value.encode('utf-8'))).decode('utf-8')
    print(encrypted)
except Exception as e:
    print(f'Error: {e}', file=sys.stderr)
    sys.exit(1)
PYEOF
) || encryption_available=false
        fi
        
        if [ "$encryption_available" = true ]; then
            ENCRYPTED_GRAFANA_DB_PASSWORD=$(MASTER_KEY="${MASTER_ENCRYPTION_KEY}" VALUE="${GRAFANA_DB_PASSWORD}" python3 << 'PYEOF'
from cryptography.fernet import Fernet
import base64
import sys
import os
master_key = os.environ['MASTER_KEY']
value = os.environ['VALUE']
try:
    f = Fernet(master_key.encode('utf-8'))
    encrypted = base64.b64encode(f.encrypt(value.encode('utf-8'))).decode('utf-8')
    print(encrypted)
except Exception as e:
    print(f'Error: {e}', file=sys.stderr)
    sys.exit(1)
PYEOF
) || encryption_available=false
        fi
        
        if [ "$encryption_available" = true ]; then
            ENCRYPTED_GRAFANA_VMWARE_DB_PASSWORD=$(MASTER_KEY="${MASTER_ENCRYPTION_KEY}" VALUE="${GRAFANA_VMWARE_DB_PASSWORD}" python3 << 'PYEOF'
from cryptography.fernet import Fernet
import base64
import sys
import os
master_key = os.environ['MASTER_KEY']
value = os.environ['VALUE']
try:
    f = Fernet(master_key.encode('utf-8'))
    encrypted = base64.b64encode(f.encrypt(value.encode('utf-8'))).decode('utf-8')
    print(encrypted)
except Exception as e:
    print(f'Error: {e}', file=sys.stderr)
    sys.exit(1)
PYEOF
) || encryption_available=false
        fi
        
        if [ "$encryption_available" = true ]; then
            ENCRYPTED_SECRET_KEY=$(MASTER_KEY="${MASTER_ENCRYPTION_KEY}" VALUE="${SECRET_KEY}" python3 << 'PYEOF'
from cryptography.fernet import Fernet
import base64
import sys
import os
master_key = os.environ['MASTER_KEY']
value = os.environ['VALUE']
try:
    f = Fernet(master_key.encode('utf-8'))
    encrypted = base64.b64encode(f.encrypt(value.encode('utf-8'))).decode('utf-8')
    print(encrypted)
except Exception as e:
    print(f'Error: {e}', file=sys.stderr)
    sys.exit(1)
PYEOF
) || encryption_available=false
        fi
        
        if [ "$encryption_available" = true ]; then
            ENCRYPTED_ENCRYPTION_KEY=$(MASTER_KEY="${MASTER_ENCRYPTION_KEY}" VALUE="${ENCRYPTION_KEY}" python3 << 'PYEOF'
from cryptography.fernet import Fernet
import base64
import sys
import os
master_key = os.environ['MASTER_KEY']
value = os.environ['VALUE']
try:
    f = Fernet(master_key.encode('utf-8'))
    encrypted = base64.b64encode(f.encrypt(value.encode('utf-8'))).decode('utf-8')
    print(encrypted)
except Exception as e:
    print(f'Error: {e}', file=sys.stderr)
    sys.exit(1)
PYEOF
) || encryption_available=false
        fi
        
        if [ "$encryption_available" = true ]; then
            ENCRYPTED_INTERNAL_API_TOKEN=$(MASTER_KEY="${MASTER_ENCRYPTION_KEY}" VALUE="${INTERNAL_API_TOKEN}" python3 << 'PYEOF'
from cryptography.fernet import Fernet
import base64
import sys
import os
master_key = os.environ['MASTER_KEY']
value = os.environ['VALUE']
try:
    f = Fernet(master_key.encode('utf-8'))
    encrypted = base64.b64encode(f.encrypt(value.encode('utf-8'))).decode('utf-8')
    print(encrypted)
except Exception as e:
    print(f'Error: {e}', file=sys.stderr)
    sys.exit(1)
PYEOF
) || encryption_available=false
        fi
        
        if [ "$encryption_available" = true ]; then
            ENCRYPTED_GRAFANA_ADMIN_PASSWORD=$(MASTER_KEY="${MASTER_ENCRYPTION_KEY}" VALUE="${GRAFANA_ADMIN_PASSWORD}" python3 << 'PYEOF'
from cryptography.fernet import Fernet
import base64
import sys
import os
master_key = os.environ['MASTER_KEY']
value = os.environ['VALUE']
try:
    f = Fernet(master_key.encode('utf-8'))
    encrypted = base64.b64encode(f.encrypt(value.encode('utf-8'))).decode('utf-8')
    print(encrypted)
except Exception as e:
    print(f'Error: {e}', file=sys.stderr)
    sys.exit(1)
PYEOF
) || encryption_available=false
        fi
        
        if [ "$encryption_available" = true ]; then
            ENCRYPTED_REDIS_PASSWORD=$(MASTER_KEY="${MASTER_ENCRYPTION_KEY}" VALUE="${REDIS_PASSWORD}" python3 << 'PYEOF'
from cryptography.fernet import Fernet
import base64
import sys
import os
master_key = os.environ['MASTER_KEY']
value = os.environ['VALUE']
try:
    f = Fernet(master_key.encode('utf-8'))
    encrypted = base64.b64encode(f.encrypt(value.encode('utf-8'))).decode('utf-8')
    print(encrypted)
except Exception as e:
    print(f'Error: {e}', file=sys.stderr)
    sys.exit(1)
PYEOF
) || encryption_available=false
        fi
        
        # Verify all encrypted values were generated
        if [ "$encryption_available" = true ] && ([ -z "$ENCRYPTED_ROOT_PASSWORD" ] || [ -z "$ENCRYPTED_POSTGRES_PASSWORD" ] || \
           [ -z "$ENCRYPTED_GRAFANA_DB_PASSWORD" ] || [ -z "$ENCRYPTED_GRAFANA_VMWARE_DB_PASSWORD" ] || \
           [ -z "$ENCRYPTED_SECRET_KEY" ] || [ -z "$ENCRYPTED_ENCRYPTION_KEY" ] || \
           [ -z "$ENCRYPTED_INTERNAL_API_TOKEN" ] || [ -z "$ENCRYPTED_GRAFANA_ADMIN_PASSWORD" ] || \
           [ -z "$ENCRYPTED_REDIS_PASSWORD" ]); then
            encryption_available=false
        fi
    fi
    
    # Fallback: Use plain passwords if encryption is not available
    if [ "$encryption_available" = false ]; then
        echo ""
        printf "${YELLOW}⚠${NC} Warning: Password encryption is not available (Python3 or cryptography missing)\n" >&2
        printf "${YELLOW}⚠${NC} Passwords will be stored in plain text in .env file\n" >&2
        printf "${YELLOW}⚠${NC} This is not recommended for production environments\n" >&2
        echo "" >&2
        printf "${YELLOW}⚠${NC} To enable encryption, install:\n" >&2
        printf "    sudo dnf install python3 python3-cryptography -y\n" >&2
        echo "" >&2
        printf "${YELLOW}⚠${NC} Installation will continue with plain passwords...\n" >&2
        echo "" >&2
        
        # Set plain password variables (will be used in create_env_file)
        # ENCRYPTED_* variables will be empty, plain ones will be used
        ENCRYPTION_AVAILABLE=false
    else
        ENCRYPTION_AVAILABLE=true
    fi
    
    # Export encryption_available flag for use in create_env_file
    export ENCRYPTION_AVAILABLE
}

# ============================================================================
# CORS_ORIGINS for .env (browser Origin must match; aligned with APP_HOSTNAME)
# ============================================================================

build_cors_origins_json() {
    local -a origins=()
    _cors_add() {
        local o="$1"
        [ -z "$o" ] && return
        local e
        for e in "${origins[@]}"; do
            [ "$e" = "$o" ] && return
        done
        origins+=("$o")
    }
    _cors_add "http://localhost:3000"
    _cors_add "http://127.0.0.1:3000"
    _cors_add "http://frontend:3000"

    local h="${APP_HOSTNAME:-}"
    # trim whitespace
    h="${h#"${h%%[![:space:]]*}"}"
    h="${h%"${h##*[![:space:]]}"}"

    if [ -n "$h" ] && [ "$h" != "localhost" ] && [ "$h" != "localhost.localdomain" ]; then
        if [[ "$h" =~ ^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$ ]]; then
            _cors_add "https://${h}"
            _cors_add "http://${h}"
            _cors_add "http://${h}:3000"
        else
            _cors_add "https://${h}"
            _cors_add "http://${h}:3000"
        fi
    fi

    if command -v python3 >/dev/null 2>&1; then
        {
            for o in "${origins[@]}"; do
                printf '%s\n' "$o"
            done
        } | python3 -c 'import json,sys; print(json.dumps([l.strip() for l in sys.stdin if l.strip()]))'
    else
        printf '%s' '["http://localhost:3000","http://127.0.0.1:3000","http://frontend:3000"]'
    fi
}

# ============================================================================
# Create .env File
# ============================================================================

create_env_file() {
    local env_file="${PROJECT_ROOT}/.env"
    
    echo ""
    printf "${BLUE}%s${NC}\n" "$(t creating_env)"
    
    # Determine if encryption is available (from generate_secrets)
    local use_encryption="${ENCRYPTION_AVAILABLE:-false}"
    
    # Write header
    {
        echo "# ============================================================================"
        echo "# DttAdvance Enterprise Platform - Environment Variables"
        echo "# Generated automatically by installation script (scripts/install.sh)"
        echo "# Date: $(date '+%Y-%m-%d %H:%M:%S')"
        echo "# ============================================================================"
        echo ""
        echo "# ========== APPLICATION CONFIG =========="
        echo "APP_BASE_DIR=${APP_BASE_DIR}"
        echo "APP_NAME=${APP_NAME}"
        echo "REACT_APP_APP_NAME=${APP_NAME}"
        echo "APP_DOMAIN=${APP_DOMAIN}"
        echo "APP_HOSTNAME=${APP_HOSTNAME}"
        echo "APP_IP="
        echo ""
        
        # ROOT USER PASSWORD
        echo "# ========== ROOT USER PASSWORD =========="
        if [ "$use_encryption" = "true" ]; then
            echo "ENCRYPTED_ROOT_PASSWORD=${ENCRYPTED_ROOT_PASSWORD}"
        else
            echo "ROOT_PASSWORD=${ROOT_PASSWORD}"
        fi
        echo ""
        
        # DATABASE PASSWORDS
        echo "# ========== DATABASE PASSWORDS =========="
        echo "POSTGRES_USER=postgres"
        if [ "$use_encryption" = "true" ]; then
            echo "ENCRYPTED_POSTGRES_PASSWORD=${ENCRYPTED_POSTGRES_PASSWORD}"
        else
            echo "POSTGRES_PASSWORD=${POSTGRES_PASSWORD}"
        fi
        echo "POSTGRES_DB=datacop_db"
        echo "POSTGRES_HOST=postgres-auth-db"
        echo "POSTGRES_PORT=5432"
        echo ""
        echo "GRAFANA_DB_USER=grafana"
        if [ "$use_encryption" = "true" ]; then
            echo "ENCRYPTED_GRAFANA_DB_PASSWORD=${ENCRYPTED_GRAFANA_DB_PASSWORD}"
        else
            echo "GRAFANA_DB_PASSWORD=${GRAFANA_DB_PASSWORD}"
        fi
        echo "GRAFANA_DB_NAME=grafana_db"
        echo "GRAFANA_DB_HOST=postgres-grafana-db"
        echo "GRAFANA_DB_PORT=5432"
        echo ""
        echo "GRAFANA_VMWARE_DB_USER=grafana_vmware"
        if [ "$use_encryption" = "true" ]; then
            echo "ENCRYPTED_GRAFANA_VMWARE_DB_PASSWORD=${ENCRYPTED_GRAFANA_VMWARE_DB_PASSWORD}"
        else
            echo "GRAFANA_VMWARE_DB_PASSWORD=${GRAFANA_VMWARE_DB_PASSWORD}"
        fi
        echo "GRAFANA_VMWARE_DB_NAME=grafana_vmware_db"
        echo "GRAFANA_VMWARE_DB_HOST=postgres-grafana-vmware-db"
        echo "GRAFANA_VMWARE_DB_PORT=5432"
        echo ""
        
        # SECURITY KEYS
        echo "# ========== SECURITY KEYS =========="
        if [ "$use_encryption" = "true" ]; then
            echo "ENCRYPTED_SECRET_KEY=${ENCRYPTED_SECRET_KEY}"
            echo "ENCRYPTED_ENCRYPTION_KEY=${ENCRYPTED_ENCRYPTION_KEY}"
            echo "ENCRYPTED_INTERNAL_API_TOKEN=${ENCRYPTED_INTERNAL_API_TOKEN}"
        else
            echo "SECRET_KEY=${SECRET_KEY}"
            echo "ENCRYPTION_KEY=${ENCRYPTION_KEY}"
            echo "INTERNAL_API_TOKEN=${INTERNAL_API_TOKEN}"
        fi
        echo "MASTER_ENCRYPTION_KEY=${MASTER_ENCRYPTION_KEY}"
        echo "MASTER_KEY_FILE=/etc/datacop/master.key"
        echo ""
        
        # GRAFANA ADMIN
        echo "# ========== GRAFANA ADMIN =========="
        echo "GRAFANA_ADMIN_USER=admin"
        if [ "$use_encryption" = "true" ]; then
            echo "ENCRYPTED_GRAFANA_ADMIN_PASSWORD=${ENCRYPTED_GRAFANA_ADMIN_PASSWORD}"
        else
            echo "GRAFANA_ADMIN_PASSWORD=${GRAFANA_ADMIN_PASSWORD}"
        fi
        echo ""
        
        # REDIS
        echo "# ========== REDIS =========="
        # Plain REDIS_PASSWORD required for redis container --requirepass (cannot use Fernet).
        echo "REDIS_PASSWORD=${REDIS_PASSWORD}"
        if [ "$use_encryption" = "true" ]; then
            echo "ENCRYPTED_REDIS_PASSWORD=${ENCRYPTED_REDIS_PASSWORD}"
        fi
        echo "REDIS_HOST=redis"
        echo "REDIS_PORT=6379"
        echo "REDIS_DB=0"
        echo ""
        
        # NETWORK PORTS
        echo "# ========== NETWORK PORTS =========="
        echo "BACKEND_PORT=8000"
        echo "FRONTEND_PORT=3000"
        echo "GRAFANA_PORT=3001"
        echo "NGINX_HTTP_PORT=80"
        echo "NGINX_HTTPS_PORT=443"
        echo "POSTGRES_AUTH_PORT=5432"
        echo "POSTGRES_GRAFANA_PORT=5433"
        echo "POSTGRES_GRAFANA_VMWARE_PORT=5434"
        echo ""
        
        # CORS — auto from APP_HOSTNAME (https Nginx / http direct frontend); extend manually if needed
        echo "# ========== CORS (browser Origin whitelist; install.sh auto + dev defaults) =========="
        echo "CORS_ORIGINS=$(build_cors_origins_json)"
        echo ""
        
        # LICENSE
        echo "# ========== LICENSE =========="
        echo "LICENSE_PUBLIC_KEY="
    } > "$env_file"

    printf "${GREEN}✓${NC} %s %s\n" "$(t env_file_location)" "${env_file}"
}

# ============================================================================
# Create Directory Structure
# ============================================================================

create_directories() {
    echo ""
    printf "${BLUE}%s${NC}\n" "$(t creating_dirs)"
    
    # Create directories in APP_BASE_DIR
    mkdir -p "${APP_BASE_DIR}/backend/certs"
    mkdir -p "${APP_BASE_DIR}/docker/nginx/ssl"
    mkdir -p "${APP_BASE_DIR}/keytabs"
    mkdir -p "${APP_BASE_DIR}/backup"
    
    # Create directories in project root
    mkdir -p "${PROJECT_ROOT}/docker/prometheus/sd"
    mkdir -p "${PROJECT_ROOT}/backend/certs"
    
    # Clean up any existing certificate/CSR/backup files from old installations
    # This ensures a clean installation without old certificate data
    echo "  → Cleaning up old certificate files..."
    
    # Remove CSR files (not certificates) - user will create new CSR via UI
    find "${APP_BASE_DIR}/docker/nginx/ssl" -name "*.csr" -type f -delete 2>/dev/null || true
    find "${PROJECT_ROOT}/docker/nginx/ssl" -name "*.csr" -type f -delete 2>/dev/null || true
    
    # Remove backup certificate files (from previous installations)
    find "${APP_BASE_DIR}/backend/certs" -name "*.backup*" -type f -delete 2>/dev/null || true
    find "${PROJECT_ROOT}/backend/certs" -name "*.backup*" -type f -delete 2>/dev/null || true
    find "${APP_BASE_DIR}/docker/nginx/ssl" -name "*.backup*" -type f -delete 2>/dev/null || true
    find "${PROJECT_ROOT}/docker/nginx/ssl" -name "*.backup*" -type f -delete 2>/dev/null || true
    
    # Remove any existing certificate files (user will create new ones via UI or script)
    # Only remove if they exist to ensure clean installation
    # Note: Self-signed certificate will be created after this, so we clean old ones first
    [ -f "${APP_BASE_DIR}/docker/nginx/ssl/cert.pem" ] && rm -f "${APP_BASE_DIR}/docker/nginx/ssl/cert.pem" && echo "    → Removed old Nginx certificate"
    [ -f "${APP_BASE_DIR}/docker/nginx/ssl/key.pem" ] && rm -f "${APP_BASE_DIR}/docker/nginx/ssl/key.pem" && echo "    → Removed old Nginx private key"
    [ -f "${APP_BASE_DIR}/backend/certs/ad-ca.pem" ] && rm -f "${APP_BASE_DIR}/backend/certs/ad-ca.pem" && echo "    → Removed old AD certificate"
    [ -f "${PROJECT_ROOT}/backend/certs/ad-ca.pem" ] && rm -f "${PROJECT_ROOT}/backend/certs/ad-ca.pem" || true
    
    # VMware runtime config dosyaları (backend üretir, git'te takip edilmez).
    # Docker bind-mount dosya yoksa dizin oluşturur; bu yüzden şablondan başlat.
    for base in "${PROJECT_ROOT}" "${APP_BASE_DIR}"; do
        for cfg in prometheus-vmware.yml vmware-exporter-config.yml; do
            dest="${base}/docker/prometheus-vmware/${cfg}"
            src="${dest}.example"
            if [ -d "${base}/docker/prometheus-vmware" ] && [ ! -f "$dest" ] && [ -f "$src" ]; then
                cp "$src" "$dest" && echo "    → ${cfg} şablondan oluşturuldu"
            fi
        done
    done
    
    printf "${GREEN}✓${NC} Directory structure created and cleaned\n"
}

# ============================================================================
# Setup Syslog/rsyslog
# ============================================================================

setup_syslog() {
    local app_name_normalized=$(normalize_app_name "$APP_NAME")
    local log_dir="/var/log/$app_name_normalized"
    
    echo ""
    printf "${BLUE}%s${NC}\n" "$(t setup_syslog)"
    
    # Check if sudo is available
    if ! command -v sudo >/dev/null 2>&1; then
        printf "${YELLOW}Warning: sudo not available, skipping syslog setup${NC}\n" >&2
        return 0
    fi
    
    # Create log directory (sudo required)
    if ! [ -d "$log_dir" ]; then
        sudo mkdir -p "$log_dir"
        printf "${GREEN}✓${NC} %s: %s\n" "$(t syslog_dir_created)" "$log_dir"
    fi
    
    # Create audit.log file (sudo required)
    if ! [ -f "$log_dir/audit.log" ]; then
        sudo touch "$log_dir/audit.log"
        printf "${GREEN}✓${NC} %s: %s/audit.log\n" "$(t syslog_file_created)" "$log_dir"
    fi
    
    # Set permissions (sudo required)
    # Try syslog:syslog first, fallback to root:root
    if id "syslog" &>/dev/null; then
        sudo chown syslog:syslog "$log_dir/audit.log" 2>/dev/null || sudo chown root:root "$log_dir/audit.log"
    else
        sudo chown root:root "$log_dir/audit.log"
    fi
    sudo chmod 640 "$log_dir/audit.log"
    
    # Setup rsyslog configuration
    setup_rsyslog_config "$app_name_normalized" "$log_dir"
}

# ============================================================================
# Setup rsyslog Configuration
# ============================================================================

setup_rsyslog_config() {
    local app_name="$1"
    local log_dir="$2"
    local rsyslog_config="/etc/rsyslog.d/50-datacop.conf"
    
    # Check if rsyslog config already exists
    if [ -f "$rsyslog_config" ]; then
        printf "${YELLOW}⚠${NC} %s: %s\n" "$(t rsyslog_config_exists)" "$rsyslog_config"
        return 0
    fi
    
    # Create rsyslog config (sudo required)
    sudo tee "$rsyslog_config" > /dev/null <<EOF
# DataCop Enterprise Platform - Audit Log Configuration
# Generated automatically by installation script (scripts/install.sh)
# Date: $(date '+%Y-%m-%d %H:%M:%S')
# Log file: $log_dir/audit.log
# Program name: $app_name (normalized from APP_NAME)

# Template (legacy format)
\$template DatacopAuditLog,"$log_dir/audit.log"

# Audit log'ları yakala ve dosyaya yaz
if \$programname == "$app_name" then \$DatacopAuditLog
& stop
EOF

    printf "${GREEN}✓${NC} %s: %s\n" "$(t rsyslog_config_created)" "$rsyslog_config"
    
    # Reload rsyslog service if it's active
    if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet rsyslog 2>/dev/null; then
        sudo systemctl reload rsyslog
        printf "${GREEN}✓${NC} %s\n" "$(t rsyslog_reloaded)"
    elif command -v service >/dev/null 2>&1 && service rsyslog status >/dev/null 2>&1; then
        sudo service rsyslog reload
        printf "${GREEN}✓${NC} %s\n" "$(t rsyslog_reloaded)"
    fi
}

# ============================================================================
# Set Permissions
# ============================================================================

set_permissions() {
    echo ""
    printf "${BLUE}%s${NC}\n" "$(t setting_permissions)"
    
    local env_file="${PROJECT_ROOT}/.env"
    
    # Set .env file permissions (600 = rw-------)
    chmod 600 "$env_file"
    
    printf "${GREEN}✓${NC} File permissions set\n"
}

# ============================================================================
# Print Summary
# ============================================================================

print_summary() {
    echo ""
    printf "${GREEN}%s${NC}\n" "$(t completed)"
    echo ""
    echo "$(t env_file_location) ${PROJECT_ROOT}/.env"
    echo ""
    
    # Check if certificate exists
    if [ -f "${APP_BASE_DIR}/docker/nginx/ssl/cert.pem" ] && [ -f "${APP_BASE_DIR}/docker/nginx/ssl/key.pem" ]; then
        printf "${GREEN}✓${NC} Self-signed SSL certificate generated\n"
        echo ""
        echo "$(t next_steps)"
        echo "  $(t next_step_compose_https)"
        echo "  $(t next_step_https_access)"
        echo "  $(t next_step_replace_certificate)"
        echo ""
        printf "${YELLOW}NOTE:${NC} %s\n" "$(t certificate_note)"
        printf "      %s\n" "$(t certificate_warning)"
        echo "      $(t certificate_replace_note)"
    else
        echo "$(t next_steps)"
        echo "  $(t next_step_compose)"
        echo "  $(t next_step_http_access)"
        echo "  $(t next_step_certificates)"
        echo "  $(t next_step_nginx)"
        echo "  $(t next_step_https_access)"
        echo ""
        printf "${YELLOW}NOTE:${NC} No SSL certificate generated. Nginx will not start automatically.\n"
        echo "      Access the application via HTTP (port 3000 or 8000) to configure certificates."
    fi
    echo ""
}

# ============================================================================
# Main Execution
# ============================================================================

main() {
    select_language
    cleanup_existing_environment
    collect_user_input
    
    # Check and install Python dependencies before generating secrets
    check_and_install_python_dependencies
    
    generate_secrets
    
    # Create directories first (needed for certificate generation)
    create_directories
    
    # Generate self-signed certificate if domain/hostname is available
    CERTIFICATE_GENERATED=0
    if [ -n "$APP_DOMAIN" ] && [ "$APP_DOMAIN" != "localhost" ]; then
        if generate_self_signed_certificate "$APP_DOMAIN"; then
            CERTIFICATE_GENERATED=1
        fi
    else
        # Try to get hostname from system as fallback
        local system_hostname=$(hostname -f 2>/dev/null || hostname 2>/dev/null || echo "")
        if [ -n "$system_hostname" ] && [ "$system_hostname" != "localhost" ] && [ "$system_hostname" != "localhost.localdomain" ]; then
            if generate_self_signed_certificate "$system_hostname"; then
                CERTIFICATE_GENERATED=1
            fi
        else
            printf "${YELLOW}⚠${NC} No domain/hostname provided, skipping self-signed certificate generation\n"
            echo "    You can generate it later via UI (Settings → General → Nginx SSL Certificates)"
        fi
    fi
    
    create_env_file
    setup_syslog
    set_permissions
    print_summary
}

# Run main function
main "$@"

