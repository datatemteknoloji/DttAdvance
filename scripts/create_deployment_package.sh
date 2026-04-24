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

# Güvenlik kontrolü: .env dosyası varsa uyarı ver
if [ -f .env ]; then
    echo "⚠️  UYARI: .env dosyası bulundu!"
    echo "   .env dosyası pakete dahil edilmeyecek (güvenlik nedeniyle)."
    echo "   Kurulum scripti (.env) dosyasını otomatik oluşturacak."
    echo ""
fi

# Güvenlik kontrolü: Private key'ler varsa uyarı ver
if [ -f license_private_key.pem ] || [ -f scripts/license_private_key.pem ]; then
    echo "⚠️  UYARI: License private key dosyaları bulundu!"
    echo "   Private key'ler pakete dahil edilmeyecek (güvenlik nedeniyle)."
    echo ""
fi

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
echo "  → scripts/"
mkdir -p "${OUTPUT_DIR}/${PACKAGE_NAME}/scripts"
cp scripts/install.sh "${OUTPUT_DIR}/${PACKAGE_NAME}/scripts/"
cp scripts/offline_install.sh "${OUTPUT_DIR}/${PACKAGE_NAME}/scripts/" 2>/dev/null || warning "offline_install.sh not found"
cp scripts/offline_upgrade.sh "${OUTPUT_DIR}/${PACKAGE_NAME}/scripts/" 2>/dev/null || warning "offline_upgrade.sh not found"
cp scripts/upgrade.sh "${OUTPUT_DIR}/${PACKAGE_NAME}/scripts/" 2>/dev/null || warning "upgrade.sh not found"
if [ -f scripts/version.py ]; then
    cp scripts/version.py "${OUTPUT_DIR}/${PACKAGE_NAME}/scripts/"
fi

# Backup script'leri ve README.md (backup dosyaları hariç)
echo "  → backup/ (script'ler ve README.md)"
mkdir -p "${OUTPUT_DIR}/${PACKAGE_NAME}/backup"
if [ -f backup/backup.sh ]; then
    cp backup/backup.sh "${OUTPUT_DIR}/${PACKAGE_NAME}/backup/"
fi
if [ -f backup/online_backup.sh ]; then
    cp backup/online_backup.sh "${OUTPUT_DIR}/${PACKAGE_NAME}/backup/"
fi
if [ -f backup/restore.sh ]; then
    cp backup/restore.sh "${OUTPUT_DIR}/${PACKAGE_NAME}/backup/"
fi
if [ -f backup/online_restore.sh ]; then
    cp backup/online_restore.sh "${OUTPUT_DIR}/${PACKAGE_NAME}/backup/"
fi
if [ -f backup/README.md ]; then
    cp backup/README.md "${OUTPUT_DIR}/${PACKAGE_NAME}/backup/"
fi
# Backup dosyalarını hariç tut (*.zip, online_full_backup_*/, nohup.out)

# Dokümantasyon (müşteri için gerekli olanlar)
echo "  → Dokümantasyon..."
cp README.md "${OUTPUT_DIR}/${PACKAGE_NAME}/"
cp md-documents/INSTALLATION.md "${OUTPUT_DIR}/${PACKAGE_NAME}/"
cp md-documents/SETUP.md "${OUTPUT_DIR}/${PACKAGE_NAME}/"
cp md-documents/PRODUCTION_DEPLOYMENT.md "${OUTPUT_DIR}/${PACKAGE_NAME}/"
if [ -f CHANGELOG.md ]; then
    cp CHANGELOG.md "${OUTPUT_DIR}/${PACKAGE_NAME}/"
fi

# Docs dizini (kullanıcı için gerekli dokümantasyon)
echo "  → docs/ (kullanıcı dokümantasyonu)"
if [ -d docs ]; then
    mkdir -p "${OUTPUT_DIR}/${PACKAGE_NAME}/docs"
    # Kullanıcı için gerekli dokümantasyonları kopyala
    # Development dokümantasyonlarını hariç tut (cursor_*.md, LICENSE_TEST_SCENARIO.md, phase5_*.md)
    find docs -type f \( -name "*.md" -o -name "*.txt" \) \
        ! -name "cursor_*.md" \
        ! -name "LICENSE_TEST_SCENARIO.md" \
        ! -name "phase5_*.md" \
        -exec cp --parents {} "${OUTPUT_DIR}/${PACKAGE_NAME}/" \; 2>/dev/null || true
fi

# .gitignore (deployment için)
cp .gitignore "${OUTPUT_DIR}/${PACKAGE_NAME}/"

# Version bilgisi dosyası oluştur
echo "${VERSION}" > "${OUTPUT_DIR}/${PACKAGE_NAME}/VERSION"

# DEPLOYMENT_PACKAGE_INFO.txt oluştur
echo "📝 Paket bilgisi dosyası oluşturuluyor..."
cat > "${OUTPUT_DIR}/${PACKAGE_NAME}/DEPLOYMENT_PACKAGE_INFO.txt" << EOF
================================================================================
DataCop Enterprise Platform - Deployment Package Information
================================================================================

Package Name: ${PACKAGE_NAME}
Version: ${VERSION}
Created: $(date '+%Y-%m-%d %H:%M:%S')
Created By: $(whoami)@$(hostname)

================================================================================
Package Contents
================================================================================

Zorunlu Dosyalar:
- docker-compose.yml (Ana compose dosyası)
- scripts/install.sh (Kurulum scripti)
- backend/ (Backend kaynak kodları)
- frontend/ (Frontend kaynak kodları)
- docker/ (Docker konfigürasyonları)
- backup/*.sh (Backup/restore script'leri)
- backup/README.md (Backup dokümantasyonu)
- docs/ (Kullanıcı dokümantasyonu)

Dokümantasyon:
- README.md
- INSTALLATION.md
- SETUP.md
- PRODUCTION_DEPLOYMENT.md
- CHANGELOG.md (varsa)

================================================================================
Dahil Edilmeyen Dosyalar (Güvenlik ve Boyut Optimizasyonu)
================================================================================

Güvenlik Dosyaları:
- .env (Kurulum scripti oluşturur)
- license_private_key.pem (Private key'ler)
- license_public_key.pem (Public key'ler)
- *.license (License dosyaları)
- keytabs/ (Kerberos keytab dosyaları)
- backend/certs/ (CA sertifikaları - kullanıcı yükler)

Volume'ler ve Build Artifact'lar:
- docker/volumes/ (Docker volume'leri)
- docker/containers/ (Container data)
- backup/*.zip (Backup dosyaları - çok büyük)
- backup/online_full_backup_*/ (Online backup dizinleri)
- node_modules/ (Build sırasında oluşturulur)
- __pycache__/ (Python cache)
- dist/, build/, .next/ (Build output'ları)

Development/Test Dosyaları:
- test_*.py, test_*.sh (Test dosyaları)
- TEST_*.md (Test dokümantasyonu)
- cursor_*.md (Development dokümantasyonu)
- .cursorrules, .cursorignore (IDE dosyaları)

================================================================================
Kurulum Talimatları
================================================================================

1. Paketi çıkartın:
   tar -xzf ${PACKAGE_NAME}.tar.gz
   cd ${PACKAGE_NAME}

2. Kurulum scriptini çalıştırın:
   chmod +x scripts/install.sh
   ./scripts/install.sh

3. Container'ları başlatın:
   docker compose up -d --build

4. İlk giriş:
   - Username: root
   - Password: Kurulum scriptinde belirlediğiniz şifre

5. SSL Sertifikası:
   - İlk kurulumda self-signed sertifika otomatik oluşturulur
   - Daha sonra CA-signed sertifika ile değiştirebilirsiniz (UI'dan)

Detaylı kurulum talimatları için: INSTALLATION.md veya SETUP.md

================================================================================
Notlar
================================================================================

- Bu paket yeni sunucuya sıfırdan kurulum için hazırlanmıştır
- .env dosyası kurulum scripti tarafından otomatik oluşturulur
- Güvenlik dosyaları (key'ler, certs) pakete dahil edilmemiştir
- Backup script'leri production'da kullanılmak üzere dahil edilmiştir
- Dokümantasyon kullanıcı için gerekli dosyaları içerir

================================================================================
EOF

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

# Güvenlik dosyalarını temizle (eğer kopyalandıysa)
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name ".env" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "license_private_key.pem" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "license_public_key.pem" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -name "*.license" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -type d -name "keytabs" -exec rm -rf {} + 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}" -type d -name "backend/certs" -exec rm -rf {} + 2>/dev/null || true

# Backup dosyalarını temizle (eğer kopyalandıysa)
find "${OUTPUT_DIR}/${PACKAGE_NAME}/backup" -name "*.zip" -delete 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}/backup" -type d -name "online_full_backup_*" -exec rm -rf {} + 2>/dev/null || true
find "${OUTPUT_DIR}/${PACKAGE_NAME}/backup" -name "nohup.out" -delete 2>/dev/null || true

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

# Zorunlu dosyaların varlığını kontrol et
echo "🔍 Zorunlu dosyalar kontrol ediliyor..."
MISSING_FILES=0
if [ ! -f "${OUTPUT_DIR}/${PACKAGE_NAME}/docker-compose.yml" ]; then
    echo "  ❌ docker-compose.yml bulunamadı!"
    MISSING_FILES=1
fi
if [ ! -f "${OUTPUT_DIR}/${PACKAGE_NAME}/scripts/install.sh" ]; then
    echo "  ❌ scripts/install.sh bulunamadı!"
    MISSING_FILES=1
fi
if [ ! -d "${OUTPUT_DIR}/${PACKAGE_NAME}/backend" ]; then
    echo "  ❌ backend/ dizini bulunamadı!"
    MISSING_FILES=1
fi
if [ ! -d "${OUTPUT_DIR}/${PACKAGE_NAME}/frontend" ]; then
    echo "  ❌ frontend/ dizini bulunamadı!"
    MISSING_FILES=1
fi
if [ ! -d "${OUTPUT_DIR}/${PACKAGE_NAME}/docker" ]; then
    echo "  ❌ docker/ dizini bulunamadı!"
    MISSING_FILES=1
fi

if [ $MISSING_FILES -eq 1 ]; then
    echo ""
    echo "❌ HATA: Bazı zorunlu dosyalar eksik! Paket oluşturulamadı."
    exit 1
else
    echo "  ✅ Tüm zorunlu dosyalar mevcut"
fi

# Docker build için gerekli dizinleri oluştur (boş olsa bile)
# Bu dizinler Dockerfile'larda COPY komutları için gereklidir
echo "  → Docker build dizinleri oluşturuluyor..."
mkdir -p "${OUTPUT_DIR}/${PACKAGE_NAME}/backend/binaries"
mkdir -p "${OUTPUT_DIR}/${PACKAGE_NAME}/backend/.pip-cache"
mkdir -p "${OUTPUT_DIR}/${PACKAGE_NAME}/frontend/.npm-cache"
touch "${OUTPUT_DIR}/${PACKAGE_NAME}/backend/binaries/.gitkeep"
touch "${OUTPUT_DIR}/${PACKAGE_NAME}/backend/.pip-cache/.gitkeep"
touch "${OUTPUT_DIR}/${PACKAGE_NAME}/frontend/.npm-cache/.gitkeep"
echo "  ✅ Docker build dizinleri oluşturuldu"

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
echo "📋 Paket İçeriği:"
echo "   - docker-compose.yml"
echo "   - scripts/install.sh (kurulum scripti)"
echo "   - backend/ (backend kaynak kodları)"
echo "   - frontend/ (frontend kaynak kodları)"
echo "   - docker/ (Docker konfigürasyonları)"
echo "   - backup/*.sh ve backup/README.md (backup script'leri)"
echo "   - docs/ (kullanıcı dokümantasyonu)"
echo "   - DEPLOYMENT_PACKAGE_INFO.txt (paket bilgisi)"
echo ""
echo "🚀 Müşteri ortamına göndermek için:"
echo "   scp ${OUTPUT_DIR}/${PACKAGE_NAME}.tar.gz user@customer-server:/path/to/deploy/"
echo ""
echo "📝 Müşteri tarafında kurulum:"
echo "   tar -xzf ${PACKAGE_NAME}.tar.gz"
echo "   cd ${PACKAGE_NAME}"
echo "   chmod +x scripts/install.sh"
echo "   ./scripts/install.sh"
echo "   docker compose up -d --build"
echo ""
echo "⚠️  ÖNEMLİ NOTLAR:"
echo "   - .env dosyası kurulum scripti tarafından otomatik oluşturulur"
echo "   - Güvenlik dosyaları (key'ler, certs) pakete dahil edilmemiştir"
echo "   - Backup script'leri production'da kullanılmak üzere dahil edilmiştir"
echo "   - İlk kurulumda self-signed SSL sertifikası otomatik oluşturulur"

