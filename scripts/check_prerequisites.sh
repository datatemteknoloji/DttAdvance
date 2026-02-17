#!/bin/bash
#
# DataCop Enterprise Platform - Prerequisites Check Script
# Checks all prerequisites for offline/online installation
#
# Usage:
#   chmod +x scripts/check_prerequisites.sh
#   ./scripts/check_prerequisites.sh

set -euo pipefail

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

echo "=== DataCop Enterprise Platform - Ön Gereksinim Kontrolü ==="
echo

# 1. OS Kontrolü
echo "1. İşletim Sistemi:"
if [ -f /etc/os-release ]; then
    source /etc/os-release
    echo "   OS: $NAME $VERSION"
    echo "   ✓ OS release file found"
else
    echo "   ✗ OS release file not found"
fi
echo

# 2. Docker Kontrolü
echo "2. Docker:"
if command -v docker >/dev/null 2>&1; then
    DOCKER_VERSION=$(docker --version | awk '{print $3}' | sed 's/,//')
    echo "   ✓ Docker installed: $DOCKER_VERSION"
    
    # Docker servisi kontrolü
    if systemctl is-active --quiet docker 2>/dev/null; then
        echo "   ✓ Docker service is active"
    else
        echo "   ✗ Docker service is not active"
    fi
    
    # Docker daemon kontrolü
    if docker info >/dev/null 2>&1; then
        echo "   ✓ Docker daemon is accessible"
    else
        echo "   ✗ Docker daemon is not accessible"
    fi
else
    echo "   ✗ Docker not installed"
fi
echo

# 3. Docker Compose Kontrolü
echo "3. Docker Compose:"
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    COMPOSE_VERSION=$(docker compose version | awk '{print $4}')
    echo "   ✓ Docker Compose installed: $COMPOSE_VERSION"
else
    echo "   ✗ Docker Compose not installed"
fi
echo

# 4. Bash Kontrolü
echo "4. Bash:"
if command -v bash >/dev/null 2>&1; then
    BASH_VERSION=$(bash --version | head -1 | awk '{print $4}')
    echo "   ✓ Bash installed: $BASH_VERSION"
else
    echo "   ✗ Bash not installed"
fi
echo

# 5. OpenSSL Kontrolü
echo "5. OpenSSL:"
if command -v openssl >/dev/null 2>&1; then
    OPENSSL_VERSION=$(openssl version | awk '{print $2}')
    echo "   ✓ OpenSSL installed: $OPENSSL_VERSION"
else
    echo "   ✗ OpenSSL not installed"
fi
echo

# 6. Sudo Kontrolü
echo "6. Sudo:"
if command -v sudo >/dev/null 2>&1; then
    if sudo -v >/dev/null 2>&1; then
        echo "   ✓ Sudo installed and configured"
    else
        echo "   ⚠ Sudo installed but not configured for current user"
    fi
else
    echo "   ✗ Sudo not installed"
fi
echo

# 7. rsyslog Kontrolü
echo "7. rsyslog:"
if command -v rsyslogd >/dev/null 2>&1 || systemctl list-unit-files 2>/dev/null | grep -q rsyslog; then
    if systemctl is-active --quiet rsyslog 2>/dev/null; then
        echo "   ✓ rsyslog installed and active"
    else
        echo "   ⚠ rsyslog installed but not active"
    fi
    
    # Unix socket kontrolü
    if [ -e /dev/log ]; then
        echo "   ✓ Unix socket /dev/log exists"
    else
        echo "   ⚠ Unix socket /dev/log not found"
    fi
else
    echo "   ✗ rsyslog not installed"
fi
echo

# 8. Python 3 Kontrolü
echo "8. Python 3:"
if command -v python3 >/dev/null 2>&1; then
    PYTHON_VERSION=$(python3 --version | awk '{print $2}')
    echo "   ✓ Python 3 installed: $PYTHON_VERSION"
    
    # Version check (minimum 3.9)
    PYTHON_MAJOR=$(echo $PYTHON_VERSION | cut -d. -f1)
    PYTHON_MINOR=$(echo $PYTHON_VERSION | cut -d. -f2)
    if [ "$PYTHON_MAJOR" -ge 3 ] && [ "$PYTHON_MINOR" -ge 9 ]; then
        echo "   ✓ Python version sufficient (3.9+)"
    else
        echo "   ⚠ Python version insufficient (minimum: 3.9, current: $PYTHON_VERSION)"
    fi
    
    # cryptography paketi kontrolü
    if python3 -c "import cryptography" >/dev/null 2>&1; then
        CRYPTO_VERSION=$(python3 -c "import cryptography; print(cryptography.__version__)" 2>/dev/null)
        echo "   ✓ cryptography package installed: $CRYPTO_VERSION"
    else
        echo "   ⚠ cryptography package not installed (optional but recommended)"
    fi
else
    echo "   ⚠ Python 3 not installed (optional but recommended)"
fi
echo

# 9. curl/wget Kontrolü
echo "9. curl/wget:"
if command -v curl >/dev/null 2>&1; then
    CURL_VERSION=$(curl --version | head -1 | awk '{print $2}')
    echo "   ✓ curl installed: $CURL_VERSION"
else
    echo "   ⚠ curl not installed (optional but recommended)"
fi

if command -v wget >/dev/null 2>&1; then
    WGET_VERSION=$(wget --version | head -1 | awk '{print $3}')
    echo "   ✓ wget installed: $WGET_VERSION"
else
    echo "   ⚠ wget not installed (optional but recommended)"
fi
echo

# 10. Donanım Kontrolü
echo "10. Donanım:"
CPU_CORES=$(nproc)
RAM_GB=$(free -g | awk '/^Mem:/ {print $2}')
DISK_GB=$(df -BG / | awk 'NR==2 {print $4}' | sed 's/G//')

echo "   CPU Cores: $CPU_CORES (minimum: 4, recommended: 8+)"
if [ "$CPU_CORES" -ge 4 ]; then
    echo "   ✓ CPU cores sufficient"
else
    echo "   ✗ CPU cores insufficient (minimum: 4)"
fi

echo "   RAM: ${RAM_GB}GB (minimum: 8GB, recommended: 16GB+)"
if [ "$RAM_GB" -ge 8 ]; then
    echo "   ✓ RAM sufficient"
else
    echo "   ✗ RAM insufficient (minimum: 8GB)"
fi

echo "   Disk Space: ${DISK_GB}GB free (minimum: 20GB, recommended: 50GB+)"
if [ "$DISK_GB" -ge 20 ]; then
    echo "   ✓ Disk space sufficient"
else
    echo "   ✗ Disk space insufficient (minimum: 20GB)"
fi
echo

# 11. Port Kontrolü
echo "11. Port Kontrolü:"
PORTS=(8000 3000 3001 5432 5433 5434 6379 80 443 9090 9091 9272)
for port in "${PORTS[@]}"; do
    if netstat -tuln 2>/dev/null | grep -q ":$port " || ss -tuln 2>/dev/null | grep -q ":$port "; then
        echo "   ⚠ Port $port is in use"
    else
        echo "   ✓ Port $port is available"
    fi
done
echo

echo "=== Kontrol Tamamlandı ==="

