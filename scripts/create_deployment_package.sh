#!/bin/bash
# scripts/create_deployment_package.sh
# Müşteri ortamına temiz deployment package oluşturur
# Kullanım: bash scripts/create_deployment_package.sh [VERSION] [TIMEOUT_SECONDS]
# Örnek: bash scripts/create_deployment_package.sh v1.1.0 300

set -e

VERSION=${1:-"latest"}
TIMEOUT=${2:-600}  # Default 10 dakika timeout
OUTPUT_DIR="deployment_packages"
PACKAGE_NAME="DttAdvance-${VERSION}"

# Timeout function
timeout_cmd() {
    timeout "${TIMEOUT}" "$@" || {
        echo "❌ İşlem timeout'a uğradı (${TIMEOUT} saniye)"
        exit 1
    }
}

echo "📦 Deployment package oluşturuluyor: ${PACKAGE_NAME}"
echo "⏱️  Timeout: ${TIMEOUT} saniye"
echo ""

# Eski package'ı temizle (varsa)
if [ -d "${OUTPUT_DIR}/${PACKAGE_NAME}" ]; then
    echo "🧹 Eski package temizleniyor..."
    rm -rf "${OUTPUT_DIR}/${PACKAGE_NAME}"
fi

# Çıktı dizini oluştur
mkdir -p "${OUTPUT_DIR}/${PACKAGE_NAME}"

# Gerekli dosyaları kopyala (exclude ile)
echo "📋 Dosyalar kopyalanıyor (node_modules, __pycache__, .git hariç)..."

# rsync kullan (daha hızlı ve exclude desteği var)
if command -v rsync &> /dev/null; then
    # Backend (__pycache__ hariç)
    echo "  → backend/"
    timeout_cmd rsync -a --exclude='__pycache__' --exclude='*.pyc' --exclude='.pytest_cache' --exclude='.coverage' --exclude='htmlcov' --exclude='test_*.py' --exclude='*.log' backend/ "${OUTPUT_DIR}/${PACKAGE_NAME}/backend/"
    
    # Frontend (node_modules hariç)
    echo "  → frontend/"
    timeout_cmd rsync -a --exclude='node_modules' --exclude='.next' --exclude='out' --exclude='dist' --exclude='build' --exclude='*.log' --exclude='.pnp' --exclude='.pnp.js' frontend/ "${OUTPUT_DIR}/${PACKAGE_NAME}/frontend/"
    
    # Docker (volumes hariç)
    echo "  → docker/"
    timeout_cmd rsync -a --exclude='volumes' --exclude='containers' --exclude='rootfs' --exclude='buildkit' docker/ "${OUTPUT_DIR}/${PACKAGE_NAME}/docker/"
else
    # rsync yoksa tar kullan (daha yavaş ama çalışır)
    echo "  ⚠️  rsync bulunamadı, tar kullanılıyor (daha yavaş olabilir)..."
    
    # Backend
    echo "  → backend/"
    timeout_cmd tar --exclude='__pycache__' --exclude='*.pyc' --exclude='.pytest_cache' --exclude='.coverage' --exclude='htmlcov' --exclude='test_*.py' --exclude='*.log' -cf - backend/ | tar -xf - -C "${OUTPUT_DIR}/${PACKAGE_NAME}/"
    
    # Frontend
    echo "  → frontend/"
    timeout_cmd tar --exclude='node_modules' --exclude='.next' --exclude='out' --exclude='dist' --exclude='build' --exclude='*.log' --exclude='.pnp' --exclude='.pnp.js' -cf - frontend/ | tar -xf - -C "${OUTPUT_DIR}/${PACKAGE_NAME}/"
    
    # Docker
    echo "  → docker/"
    timeout_cmd tar --exclude='volumes' --exclude='containers' --exclude='rootfs' --exclude='buildkit' -cf - docker/ | tar -xf - -C "${OUTPUT_DIR}/${PACKAGE_NAME}/"
fi

# Konfigürasyon
cp docker-compose.yml "${OUTPUT_DIR}/${PACKAGE_NAME}/"
if [ -f .env.example ]; then
    cp .env.example "${OUTPUT_DIR}/${PACKAGE_NAME}/"
fi

# Scripts (sadece production için gerekli olanlar)
mkdir -p "${OUTPUT_DIR}/${PACKAGE_NAME}/scripts"
cp scripts/install.sh "${OUTPUT_DIR}/${PACKAGE_NAME}/scripts/"
cp scripts/version.py "${OUTPUT_DIR}/${PACKAGE_NAME}/scripts/"

# Dokümantasyon (müşteri için gerekli olanlar)
cp README.md "${OUTPUT_DIR}/${PACKAGE_NAME}/"
cp INSTALLATION.md "${OUTPUT_DIR}/${PACKAGE_NAME}/"
cp SETUP.md "${OUTPUT_DIR}/${PACKAGE_NAME}/"
cp PRODUCTION_DEPLOYMENT.md "${OUTPUT_DIR}/${PACKAGE_NAME}/"
if [ -f CHANGELOG.md ]; then
    cp CHANGELOG.md "${OUTPUT_DIR}/${PACKAGE_NAME}/"
fi

# .gitignore (deployment için)
cp .gitignore "${OUTPUT_DIR}/${PACKAGE_NAME}/"

# Version bilgisi dosyası oluştur
echo "${VERSION}" > "${OUTPUT_DIR}/${PACKAGE_NAME}/VERSION"

# .git klasörünü hariç tut (deployment package'da .git olmamalı)
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name ".git" -type d -exec rm -rf {} + 2>/dev/null || true

# Test dosyalarını temizle
echo "🧹 Gereksiz dosyalar temizleniyor..."
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "test_*.py" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "test_*.sh" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "TEST_*.md" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "cursor_*.md" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name ".cursorignore" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name ".cursorrules" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "restore_*.sh" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "vms.json" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "dummy" -delete 2>/dev/null || true

# Development dokümantasyonlarını temizle
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "CHROME_EXTENSION_ERRORS.md" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "FRONTEND_TROUBLESHOOTING.md" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "WEBSOCKET_FIX_PLAN.md" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "TEST_CORS_HARDENING.md" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "TEST_CSRF_*.md" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "TEST_WEBSOCKET_SECURITY.md" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "DEPENDENCIES.md" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "NGINX.md" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "START.md" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "RHEL9_SETUP.md" -delete 2>/dev/null || true

# HTML/PDF guides temizle
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "PRODUCTION_INSTALLATION_GUIDE.html" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "PRODUCTION_INSTALLATION_GUIDE.pdf" -delete 2>/dev/null || true

# Son kontrol: __pycache__ ve node_modules temizle (eğer kopyalandıysa)
echo "🧹 Son temizlik kontrolü..."
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -type d -name "node_modules" -exec rm -rf {} + 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -type d -name ".coverage" -exec rm -rf {} + 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -type d -name ".git" -exec rm -rf {} + 2>/dev/null || true

# Tar.gz oluştur (timeout ile)
echo "📦 Tar.gz arşivi oluşturuluyor..."
cd "${OUTPUT_DIR}"
timeout_cmd tar -czf "${PACKAGE_NAME}.tar.gz" "${PACKAGE_NAME}"
cd ..

# Boyut bilgisi
PACKAGE_SIZE=$(du -h "${OUTPUT_DIR}/${PACKAGE_NAME}.tar.gz" | cut -f1)
DIR_SIZE=$(du -sh "${OUTPUT_DIR}/${PACKAGE_NAME}" | cut -f1)

echo ""
echo "✅ Deployment package oluşturuldu!"
echo "📦 Paket: ${OUTPUT_DIR}/${PACKAGE_NAME}.tar.gz"
echo "📊 Paket boyutu: ${PACKAGE_SIZE}"
echo "📁 Dizin boyutu: ${DIR_SIZE}"
echo ""
echo "🚀 Müşteri ortamına göndermek için:"
echo "   scp ${OUTPUT_DIR}/${PACKAGE_NAME}.tar.gz user@customer-server:/path/to/deploy/"
echo ""
echo "📝 Müşteri tarafında kurulum:"
echo "   tar -xzf ${PACKAGE_NAME}.tar.gz"
echo "   cd ${PACKAGE_NAME}"
echo "   bash scripts/install.sh"

