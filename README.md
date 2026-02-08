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
- **Vulnerability Scanning**: OWASP ZAP, Nuclei, Trivy entegrasyonu
- **Backup/Restore**: Database backup ve restore sistemi
- **DevTools**: Log viewing, vulnerability scan management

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
- RHEL 9.4 için: `RHEL9_SETUP.md` dosyasına bakın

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

Daha detaylı bilgi için: `INSTALLATION.md` ve `SETUP.md`

### Manuel Kurulum

1. `.env` dosyası oluşturun (`.env.example` örneğini kullanın)
2. Encryption key oluşturun:
   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
3. Docker Compose ile başlatın:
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
- `develop`: Staging/development branch (default branch)
- `feature/*`: Yeni özellikler
- `hotfix/*`: Acil production düzeltmeleri
- `release/*`: Release hazırlığı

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

## 🔗 İlgili Dokümantasyon

- [Installation Guide](INSTALLATION.md)
- [Setup Guide](SETUP.md)
- [Production Deployment](PRODUCTION_DEPLOYMENT.md)
- [Contributing Guidelines](CONTRIBUTING.md)
- [License Generation Guide](docs/license-generation-guide.md)

## 📞 Destek

Sorularınız için GitHub Issues kullanın veya dokümantasyon dosyalarına bakın.

