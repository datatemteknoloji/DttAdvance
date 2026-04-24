# DttAdvance Enterprise Platform

[![CI](https://github.com/datatemteknoloji/DttAdvance/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/datatemteknoloji/DttAdvance/actions/workflows/ci-cd.yml)
[![License: Proprietary](https://img.shields.io/badge/License-Proprietary-red.svg)](https://github.com/datatemteknoloji/DttAdvance)

<!-- GitHub Actions CI/CD test -->

Container-native, modüler monolit yapıda (microservice-ready), VMware/vCenter entegrasyonlu, Ansible destekli, FastAPI + React tabanlı enterprise platform.

## 📋 İçindekiler

- [Özellikler](#özellikler)
- [Teknoloji Stack](#teknik-stack)
- [Kurulum](#kurulum)
- [Geliştirme](#geliştirme)
- [Versiyonlama](#versiyonlama)
- [Katkıda Bulunma](#katkıda-bulunma)
- [Lisans](#lisans)

## ✨ Özellikler

- **vCenter/vSphere Entegrasyonu**: pyVmomi ile tam VMware entegrasyonu
- **RBAC**: Role-based access control (Admin/Customer) + IAM (Active Directory)
- **VM Yönetimi**: Power on/off, snapshot, console (VMRC/HTML5/SSH), ISO mount/disconnect/upload
- **Ansible Automation**: Script yönetimi ve execution
- **Patch Automation**: OS patch workflow (snapshot → patch → reboot)
- **Grafana Integration**: VM monitoring ve metrics (Prometheus-vmware)
- **Export**: PDF, Word, Excel, CSV formatlarında export
- **Audit Logging**: Tüm işlemlerin loglanması (DB + Syslog)
- **WebSocket**: Canlı log streaming ve real-time notifications
- **MFA/SSO**: Multi-factor authentication (TOTP) ve Single Sign-On (Kerberos)
- **License Management**: RSA imzalı lisans sistemi
- **Key Management**: Encryption key versioning ve rotation
- **Backup/Restore**: Database backup ve restore sistemi
- **DevTools**: Log görüntüleme (root/developer)

## 🛠 Teknoloji Stack

- **Backend**: Python 3.11+, FastAPI, SQLAlchemy, Alembic
- **Frontend**: React 18, TypeScript, Material-UI
- **Database**: PostgreSQL (3 instance - app, grafana, grafana-vmware)
- **Cache/Queue**: Redis
- **Scheduler**: Celery + Celery Beat
- **Container**: Docker Compose
- **Reverse Proxy**: Nginx (SSL termination, Grafana subpath routing)
- **Monitoring**: Prometheus + Grafana (VMware performance monitoring)

## 🚀 Kurulum

### Gereksinimler

- Docker 24.0+
- Docker Compose 2.0+ (V2 plugin)
- RHEL 9.4 için: `md-documents/RHEL9_SETUP.md` dosyasına bakın

### Otomatik Kurulum (Önerilen)

```bash
cd /datacop
chmod +x scripts/install.sh
./scripts/install.sh
```

Script:
- TR/EN dil desteği sunar
- Kullanıcıdan sadece gerekli bilgileri alır (APP_BASE_DIR, APP_NAME, APP_DOMAIN)
- Şifreleri ve key'leri otomatik oluşturur
- `.env` dosyasını oluşturur
- Gerekli dizinleri oluşturur
- Syslog/rsyslog yapılandırmasını yapar

Daha detaylı bilgi için: `md-documents/INSTALLATION.md` ve `md-documents/SETUP.md`

### Manuel Kurulum

1. `.env.example` dosyasını `.env` olarak kopyalayın:
   ```bash
   cp .env.example .env
   ```
2. `.env` dosyasını düzenleyin ve tüm `CHANGE_ME_*` değerlerini doldurun
3. Şifreleri ve key'leri oluşturun (`.env.example` dosyasındaki yorumlara bakın):
   ```bash
   # Secret key
   openssl rand -hex 32
   
   # Encryption key
   python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   
   # Database passwords
   openssl rand -base64 32
   ```
4. Docker Compose ile başlatın:
   ```bash
   docker compose up -d --build
   ```

### İlk Kullanıcı

Varsayılan admin kullanıcı:
- **Username**: root
- **Password**: root123

## 💻 Geliştirme

### Branch Strategy

- `main`: Production branch (korunmalı, sadece release'ler)
  - Branch protection: PR + review zorunlu
  - Sadece `develop` branch'inden merge edilebilir
- `develop`: Staging/development branch (opsiyonel)
  - Feature branch'lerden merge edilir
  - Test edildikten sonra `main`'e merge edilir
- `feature/*`: Yeni özellikler
- `hotfix/*`: Acil production düzeltmeleri (doğrudan `main`'e)
- `release/*`: Release hazırlığı

**Not:** Tek repo kullanılır, development ve production ayrımı environment variable'lar ile yapılır (`.env` dosyası).

Detaylar için: `CONTRIBUTING.md`

### Backend Development

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload
```

### Frontend Development

```bash
cd frontend
npm install
npm start
```

### Database Migrations

```bash
cd backend
alembic revision --autogenerate -m "migration message"
alembic upgrade head
```

### Testing

```bash
# Backend tests
cd backend
pytest

# Frontend tests
cd frontend
npm test

# E2E tests
cd frontend
npm run test:e2e
```

### Version Management

```bash
# Mevcut versiyonu göster
python scripts/version.py get

# Versiyonu artır
python scripts/version.py bump patch   # 1.0.0 -> 1.0.1
python scripts/version.py bump minor    # 1.0.0 -> 1.1.0
python scripts/version.py bump major    # 1.0.0 -> 2.0.0

# Versiyonu manuel set et
python scripts/version.py set 1.2.3
```

## 📦 Versiyonlama

Bu proje [Semantic Versioning](https://semver.org/) (SemVer) kullanır.

Format: `vMAJOR.MINOR.PATCH`

- **MAJOR**: Breaking changes (API değişiklikleri)
- **MINOR**: Yeni özellikler (geriye uyumlu)
- **PATCH**: Bug fix'ler, hotfix'ler

Release'ler GitHub Releases'da tag'lenir: https://github.com/datatemteknoloji/DttAdvance/releases

Versiyon bilgisi `backend/app/core/config.py` dosyasında `APP_VERSION` olarak saklanır.

## 🔄 Upgrade

### Online Upgrade

Müşteri ortamında versiyon upgrade'i için:

```bash
cd /datacop
chmod +x scripts/upgrade.sh
./scripts/upgrade.sh v2.0.0
```

**Özellikler:**
- Otomatik versiyon tespiti
- Backup oluşturma (database + .env)
- Environment variable kontrolü
- Database migration'ları
- Container rebuild
- Health check
- Rollback desteği

**Dry-run modu:**
```bash
./scripts/upgrade.sh v2.0.0 --dry-run
```

### Offline Upgrade

İnternete çıkamayan ortamlar için offline upgrade:

1. **Development ortamında offline dependencies hazırla:**
   ```bash
   ./scripts/create_offline_dependencies.sh v2.0.0
   ```

2. **Müşteri ortamına transfer et** (USB, network, download portal)

3. **Müşteri ortamında upgrade yap:**
   ```bash
   # Extract packages
   tar -xzf DttAdvance-v2.0.0.tar.gz
   tar -xzf DttAdvance-v2.0.0-offline-deps.tar.gz -C /datacop/offline-deps/
   
   # Run offline upgrade
   ./scripts/offline_upgrade.sh v2.0.0 /datacop/offline-deps/DttAdvance-v2.0.0-offline-deps
   ```

Detaylı bilgi için: `docs/OFFLINE_INSTALLATION.md`

## 🔌 Offline Installation

İnternete çıkamayan ortamlar için offline kurulum:

1. **Development ortamında offline dependencies hazırla:**
   ```bash
   ./scripts/create_offline_dependencies.sh v2.0.0
   ```

2. **Müşteri ortamına transfer et** (USB, network, download portal)

3. **Müşteri ortamında kurulum yap:**
   ```bash
   # Extract packages
   tar -xzf DttAdvance-v2.0.0.tar.gz
   tar -xzf DttAdvance-v2.0.0-offline-deps.tar.gz -C /datacop/offline-deps/
   
   # Normal installation
   ./scripts/install.sh
   
   # Offline installation
   ./scripts/offline_install.sh /datacop/offline-deps/DttAdvance-v2.0.0-offline-deps
   ```

**Offline Dependencies Package İçeriği:**
- Docker images (~5-8GB)
- Python packages (~500MB-1GB)
- npm packages (~200-500MB)
- Optional legacy `binaries/` placeholder (offline layout; vulnerability scanners removed)

**Toplam boyut:** ~6-12GB (compressed)

Detaylı bilgi için: `docs/OFFLINE_INSTALLATION.md`

## 🤝 Katkıda Bulunma

1. `develop` branch'inden yeni bir feature branch oluşturun: `git checkout -b feature/VM-123-description`
2. Değişikliklerinizi commit edin
3. GitHub'a push edin: `git push origin feature/VM-123-description`
4. Pull Request oluşturun (base: `develop`)
5. Code review bekleyin
6. Merge edildikten sonra branch'i silin

Detaylar için: `CONTRIBUTING.md`

## 📄 Lisans

Proprietary - Tüm hakları saklıdır.

Lisans sistemi hakkında: `docs/license-generation-guide.md`

## 📚 Dokümantasyon

- **Kurulum**: `md-documents/SETUP.md` - Yeni sunucu kurulum kılavuzu
- **Offline Kurulum**: `docs/OFFLINE_INSTALLATION.md` - Offline installation ve upgrade kılavuzu
- **Production Deployment**: `docs/PRODUCTION_INSTALLATION_GUIDE.md` - Production deployment kılavuzu
- **License Generation**: `docs/license-generation-guide.md` - License oluşturma kılavuzu

## 🔗 İlgili Dokümantasyon

- [Installation Guide](md-documents/INSTALLATION.md)
- [Setup Guide](md-documents/SETUP.md)
- [Production Deployment](md-documents/PRODUCTION_DEPLOYMENT.md)
- [Contributing Guidelines](CONTRIBUTING.md)
- [License Generation Guide](docs/license-generation-guide.md)
- [Offline Installation Guide](docs/OFFLINE_INSTALLATION.md)

## 📞 Destek

Sorularınız için GitHub Issues kullanın veya dokümantasyon dosyalarına bakın.

