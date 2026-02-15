# Offline Installation and Upgrade Guide

Bu kılavuz, internete çıkamayan müşteri ortamlarında DttAdvance Enterprise Platform'un offline kurulum ve upgrade işlemlerini açıklar.

## İçindekiler

- [Genel Bakış](#genel-bakış)
- [Offline Dependencies Hazırlama](#offline-dependencies-hazırlama)
- [Offline Kurulum](#offline-kurulum)
- [Offline Upgrade](#offline-upgrade)
- [Sorun Giderme](#sorun-giderme)

## Genel Bakış

Offline kurulum/upgrade için **tek bir paket** yeterlidir:

**Complete Offline Package**: `DttAdvance-vX.X.X-offline-full.tar.gz` (~6-12GB)
- **Kod**: Backend, frontend, docker configs, scripts
- **Dependencies**: Docker images, Python packages, npm packages, binaries
- **Dokümantasyon**: README, setup guides

**Not:** Artık iki ayrı paket gerekmez. Tek paket içinde hem kod hem dependencies bulunur.

## Offline Dependencies Hazırlama

**Not:** Bu adım **internete çıkabilen bir ortamda** (development ortamı) yapılmalıdır.

### 1. Gereksinimler

- Docker ve Docker Compose yüklü
- pip3 ve npm yüklü
- curl veya wget yüklü
- Yeterli disk alanı (~15-20GB)

### 2. Complete Offline Package Oluşturma

```bash
cd /datacop
chmod +x scripts/create_offline_dependencies.sh
./scripts/create_offline_dependencies.sh v2.0.0
```

**Parametreler:**
- `v2.0.0`: Versiyon numarası (opsiyonel, default: "latest")
- Timeout: 30 dakika (default, değiştirilebilir)

**Çıktı:**
- `deployment_packages/DttAdvance-v2.0.0-offline-full.tar.gz` (~6-12GB)

**İçerik:**
- **Kod**: `backend/`, `frontend/`, `docker/`, `scripts/`, `docker-compose.yml`
- **Dependencies**: 
  - `docker-images/docker-images.tar`: Tüm Docker image'leri
  - `python-packages/`: Python packages (pip download)
  - `npm-packages/`: npm packages (node_modules)
  - `binaries/`: Trivy ve Nuclei binary'leri
- **Dokümantasyon**: `README.md`, `docs/`

### 3. Paketi Müşteri Ortamına Transfer

**Seçenek A: Fiziksel Transfer (Air-Gapped)**
```bash
# USB/hard disk ile transfer
cp DttAdvance-v2.0.0-offline-full.tar.gz /media/usb/
```

**Seçenek B: Network Transfer (VPN/Güvenli Network)**
```bash
# SCP ile transfer
scp DttAdvance-v2.0.0-offline-full.tar.gz user@customer-server:/datacop/
```

**Seçenek C: Download Portal**
- Kendi sunucunuzda (S3, Azure Blob, FTP) barındırın
- Müşteri VPN üzerinden indirir

## Offline Kurulum

### 1. Complete Offline Package'i Extract Et

```bash
cd /datacop
tar -xzf DttAdvance-v2.0.0-offline-full.tar.gz
cd DttAdvance-v2.0.0-offline-full
```

**Dizin yapısı:**
```
DttAdvance-v2.0.0-offline-full/
├── backend/              (kod)
├── frontend/             (kod)
├── docker/               (kod)
├── scripts/              (install.sh, offline_install.sh)
├── docker-compose.yml    (kod)
├── README.md             (dokümantasyon)
├── docs/                 (dokümantasyon)
├── docker-images/        (dependencies)
│   ├── docker-images.tar
│   └── images.txt
├── python-packages/      (dependencies)
│   └── (pip packages)
├── npm-packages/         (dependencies)
│   └── node_modules/
└── binaries/             (dependencies)
    ├── trivy.tar.gz
    └── nuclei.zip
```

### 2. Offline Install Script'ini Çalıştır (Tek Komut)

```bash
chmod +x scripts/offline_install.sh
./scripts/offline_install.sh
```

**Bu script otomatik olarak:**
- `install.sh`'i çalıştırır (`.env` oluşturur, dizinleri hazırlar)
- Docker image'leri import eder
- Python packages'ları hazırlar
- npm packages'ları hazırlar
- Binary'leri kopyalar
- Docker image'leri build eder (offline)
- Container'ları başlatır

**Not:** Artık iki ayrı script çalıştırmanıza gerek yok. Tek komutla tüm kurulum tamamlanır.

### 3. Kurulum Sonrası

```bash
# Container durumunu kontrol et
docker compose ps

# Logları kontrol et
docker compose logs -f

# Frontend erişimi
http://IP:3000

# Backend API erişimi
http://IP:8000
```

## Offline Upgrade

### 1. Mevcut Versiyonu Tespit Et

```bash
# Backend config'den
grep APP_VERSION backend/app/core/config.py

# Veya VERSION dosyasından
cat VERSION
```

### 2. Backup Al (Önemli!)

```bash
# Database backup
docker compose exec -T postgres-auth-db pg_dump -U postgres datacop_db > backup_$(date +%Y%m%d).sql

# .env backup
cp .env .env.backup
```

### 3. Yeni Versiyon Paketini Extract Et

```bash
# Complete offline package
tar -xzf DttAdvance-v2.0.0-offline-full.tar.gz
cd DttAdvance-v2.0.0-offline-full
```

### 4. Offline Upgrade Script'ini Çalıştır

```bash
chmod +x scripts/offline_upgrade.sh
./scripts/offline_upgrade.sh v2.0.0
```

**Parametreler:**
- `v2.0.0`: Target version
- `--dry-run`: Test modu (değişiklik yapmaz)

**Not:** Dependencies dizini otomatik olarak bulunur (paket içinde).

Bu script:
- Backup oluşturur
- Docker image'leri import eder
- Offline dependencies hazırlar
- Docker image'leri build eder (offline)
- Database migration'ları çalıştırır
- Container'ları restart eder
- Health check yapar

### 5. Upgrade Sonrası Kontrol

```bash
# Container durumunu kontrol et
docker compose ps

# Logları kontrol et
docker compose logs -f

# Health check
curl http://localhost:8000/health
curl http://localhost:3000
```

### 6. Rollback (Gerekirse)

Eğer upgrade başarısız olursa:

```bash
# Database'i geri yükle
docker compose exec -T postgres-auth-db psql -U postgres datacop_db < backup_YYYYMMDD.sql

# .env'i geri yükle
cp .env.backup .env

# Önceki versiyona geri dön
git checkout v1.0.0  # veya deployment package'i tekrar extract et

# Container'ları rebuild et
docker compose build
docker compose up -d
```

## Sorun Giderme

### Problem: Docker image'leri yüklenmiyor

**Çözüm:**
```bash
# Image dosyasını kontrol et
ls -lh /datacop/offline-deps/DttAdvance-v2.0.0-offline-deps/docker-images/docker-images.tar

# Manuel yükleme
docker load -i /datacop/offline-deps/DttAdvance-v2.0.0-offline-deps/docker-images/docker-images.tar

# Image'leri kontrol et
docker images
```

### Problem: Python packages bulunamıyor

**Çözüm:**
```bash
# Pip cache dizinini kontrol et
ls -la /datacop/.pip-cache/

# Manuel kopyalama
cp -r /datacop/offline-deps/DttAdvance-v2.0.0-offline-deps/python-packages/* /datacop/.pip-cache/
```

### Problem: npm packages bulunamıyor

**Çözüm:**
```bash
# npm cache dizinini kontrol et
ls -la /datacop/.npm-cache/

# Manuel kopyalama
cp -r /datacop/offline-deps/DttAdvance-v2.0.0-offline-deps/npm-packages/node_modules /datacop/.npm-cache/
```

### Problem: Binary'ler çalışmıyor

**Çözüm:**
```bash
# Binary'leri kontrol et
ls -la /datacop/backend/bin/

# Execute permission ver
chmod +x /datacop/backend/bin/trivy
chmod +x /datacop/backend/bin/nuclei
```

### Problem: Migration'lar başarısız

**Çözüm:**
```bash
# Migration durumunu kontrol et
docker compose exec fastapi-backend alembic current

# Migration'ları manuel çalıştır
docker compose exec fastapi-backend alembic upgrade head

# Migration loglarını kontrol et
docker compose logs fastapi-backend | grep -i migration
```

### Problem: Container'lar başlamıyor

**Çözüm:**
```bash
# Container loglarını kontrol et
docker compose logs fastapi-backend
docker compose logs react-frontend

# Container'ları tek tek başlat
docker compose up -d postgres-auth-db
docker compose up -d redis
docker compose up -d fastapi-backend
docker compose up -d react-frontend
```

## Notlar

1. **Disk Alanı:** Offline dependencies package ~6-12GB yer kaplar. Extract edildiğinde ~15-20GB daha gerektirir.

2. **Build Süresi:** Offline build, online build'den daha uzun sürebilir (30-60 dakika).

3. **Versiyon Uyumluluğu:** Offline dependencies package'i, deployment package ile aynı versiyon olmalıdır.

4. **Backup:** Her upgrade öncesi mutlaka backup alın.

5. **Test:** Production'a geçmeden önce test ortamında offline upgrade'i test edin.

## Destek

Sorun yaşarsanız:
1. Log dosyalarını kontrol edin: `docker compose logs`
2. Script loglarını kontrol edin: `backup/upgrade_*/offline_upgrade.log`
3. Container durumunu kontrol edin: `docker compose ps`

