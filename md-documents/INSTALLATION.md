# DataCop Enterprise Platform - Yeni Sunucu Kurulum Kılavuzu

Bu dokümantasyon, DataCop Enterprise Platform'un yeni bir sunucuya kurulumu için gereken tüm adımları içerir.

## ⚡ Hızlı Kurulum (Önerilen)

Installation script'i kullanarak otomatik kurulum yapın. Script TR/EN dil desteği sunar ve sadece gerekli bilgileri sorar.

### Script ile Kurulum

```bash
cd /datacop
chmod +x scripts/install.sh
./scripts/install.sh
```

**Script ne yapar:**
1. Dil seçimi (TR/EN)
2. Kullanıcıdan bilgi alma (APP_BASE_DIR, APP_NAME, APP_DOMAIN)
3. Şifre ve key'leri otomatik oluşturma (POSTGRES_PASSWORD, SECRET_KEY, ENCRYPTION_KEY, vb.)
4. `.env` dosyası oluşturma
5. Gerekli dizinleri oluşturma (`APP_BASE_DIR/backend/certs`, `APP_BASE_DIR/docker/nginx/ssl`, vb.)
6. Syslog/rsyslog yapılandırması (`/var/log/$app_name/audit.log`)
7. Dosya izinlerini ayarlama (`.env` dosyası için `chmod 600`)

**Script'ten sonra:**
```bash
docker compose up -d --build
```

**Not:** Manuel kurulum için aşağıdaki adımları takip edin.

---

## Manuel Kurulum

## Ön Gereksinimler

### Sistem Gereksinimleri
- **OS**: RHEL 9.4 veya uyumlu Linux dağıtımı
- **Docker**: 24.0+ (veya en güncel sürüm)
- **Docker Compose**: V2 plugin
- **Disk Alanı**: Minimum 20GB boş alan
- **RAM**: Minimum 8GB (16GB önerilir)
- **CPU**: Minimum 4 core (8 core önerilir)

### Ağ Gereksinimleri
- **Portlar**:
  - 8000: Backend API
  - 3000: Frontend (development)
  - 3001: Grafana
  - 5432: PostgreSQL (Auth DB)
  - 5433: PostgreSQL (Grafana DB)
  - 6379: Redis
  - 9090: Prometheus (opsiyonel)
  - 80/443: Nginx (production için)

## 1. Sistem Hazırlığı

### 1.1. Sistem Güncellemeleri
```bash
sudo dnf update -y
```

### 1.2. Docker Kurulumu
```bash
# Docker repository ekle
sudo dnf config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo

# Docker Engine ve Docker Compose V2 kur
sudo dnf install docker-ce docker-ce-cli containerd.io docker-compose-plugin -y

# Docker servisini başlat ve otomatik başlatmayı etkinleştir
sudo systemctl start docker
sudo systemctl enable docker

# Docker versiyonunu kontrol et
docker --version
docker compose version
```

### 1.3. Firewall Ayarları
```bash
# Gerekli portları aç
sudo firewall-cmd --permanent --add-port=8000/tcp
sudo firewall-cmd --permanent --add-port=3000/tcp
sudo firewall-cmd --permanent --add-port=3001/tcp
sudo firewall-cmd --permanent --add-port=5432/tcp
sudo firewall-cmd --permanent --add-port=5433/tcp
sudo firewall-cmd --permanent --add-port=6379/tcp
sudo firewall-cmd --reload
```

### 1.4. SELinux Ayarları (Opsiyonel)
```bash
# SELinux'u permissive moda al (gerekirse)
sudo setenforce 0
sudo sed -i 's/SELINUX=enforcing/SELINUX=permissive/' /etc/selinux/config
```

## 2. Proje Dosyalarını Kopyalama

### 2.1. Proje Klasörünü Oluştur
```bash
sudo mkdir -p /datacop
sudo chown $USER:$USER /datacop
```

### 2.2. Proje Dosyalarını Kopyala
```bash
# Proje dosyalarını /datacop klasörüne kopyala
# (Git, SCP, veya başka bir yöntemle)
```

### 2.3. Klasör Yapısını Kontrol Et
```bash
cd /datacop
ls -la
# Şu klasörler olmalı:
# - backend/
# - frontend/
# - docker/
# - docker-compose.yml
```

## 3. Environment Variables

### 3.1. .env Dosyası Oluştur
```bash
cd /datacop/docker
cat > .env << EOF
# Encryption Key (Fernet key)
ENCRYPTION_KEY=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")

# Secret Key (32 byte hex)
SECRET_KEY=$(openssl rand -hex 32)

# Database Passwords
POSTGRES_AUTH_PASSWORD=$(openssl rand -base64 32)
POSTGRES_GRAFANA_PASSWORD=$(openssl rand -base64 32)

# Redis Password (opsiyonel)
REDIS_PASSWORD=$(openssl rand -base64 32)

# Backend Settings
BACKEND_HOST=0.0.0.0
BACKEND_PORT=8000

# Frontend Settings
FRONTEND_PORT=3000

# Grafana Settings
GRAFANA_PORT=3001
GRAFANA_ADMIN_PASSWORD=admin123

# Prometheus Settings
PROMETHEUS_PORT=9090
EOF
```

### 3.2. .env Dosyasını Düzenle
```bash
nano /datacop/docker/.env
# Gerekli değerleri düzenle
```

## 4. Python Bağımlılıkları (Backend)

### 4.1. Requirements.txt Kontrolü
Backend için tüm bağımlılıklar `backend/requirements.txt` dosyasında tutulur:

```bash
cd /datacop/backend
cat requirements.txt
```

**Önemli Bağımlılıklar:**
- `fastapi==0.104.1`
- `uvicorn[standard]==0.24.0`
- `sqlalchemy==2.0.23`
- `alembic==1.12.1`
- `psycopg2-binary==2.9.9`
- `pyvmomi==8.0.2.0.1` (VMware entegrasyonu)
- `ansible-core==2.14.10` (RHEL 9.4 uyumlu)
- `ansible-runner==2.3.4`
- `ldap3==2.9.1` (AD entegrasyonu)
- `paramiko==3.4.0` (SSH console için)
- `websockets==12.0`
- `httpx==0.25.2`
- `redis==5.0.1`
- `celery==5.3.4`

**Not:** Docker container içinde otomatik olarak yüklenir. Manuel kurulum için:
```bash
cd /datacop/backend
pip install -r requirements.txt
```

### 4.2. Offline kurulumda eksik Python wheel’leri (`psycopg2-binary`, `weasyprint`, vb.)

Bu paketler **backend** bağımlılığıdır; React (`npm`) ile karıştırmayın. Offline `create_offline_dependencies.sh` bazı ortamlarda bu paketleri PyPI’dan indiremeyebilir; `backend/.pip-cache/failed-packages.txt` içinde listelenir.

**Seçenek A — İnternetli makinede toplu indirme (önerilen):**

```bash
cd /datacop
./scripts/fetch_backend_wheels_online.sh
# veya sadece sık eksilen ikili:
./scripts/fetch_backend_wheels_online.sh --only-missing
```

Docker yüklüyse script `python:3.11-slim` ile indirir (imajdaki Python sürümüyle uyumlu wheel’ler). Ardından offline paket hazırlarken `backend/.pip-cache` içeriğini `deployment_packages/.../python-packages/` altına da kopyalayın veya `offline_install.sh` akışını kullanın.

**Seçenek B — Çalışan production `fastapi-backend` konteynerinden dışa aktarma:**

Konteyner ayakta ve paket kurulu olmalı:

```bash
cd /datacop
./scripts/export_package_from_production.sh psycopg2-binary 2.9.9
./scripts/export_package_from_production.sh weasyprint 67.0
```

Çıktı varsayılan olarak `deployment_packages/DttAdvance-latest-offline-full/python-packages/` altına yazılır; `offline_install.sh` bunları `backend/.pip-cache` içine kopyalar.

**Seçenek C — Manuel `pip download` (Python 3.11):**

```bash
cd /datacop/backend
mkdir -p .pip-cache
python3.11 -m pip download "psycopg2-binary==2.9.9" "weasyprint==67.0" -d .pip-cache
```

`weasyprint` için bağımlılıkların da inmesi gerekir; yukarıdaki komut varsayılan olarak bağımlılıkları indirir.

## 5. Frontend Bağımlılıkları

### 5.1. package.json Kontrolü
Frontend için tüm bağımlılıklar `frontend/package.json` dosyasında tutulur:

```bash
cd /datacop/frontend
cat package.json
```

**Önemli Bağımlılıklar:**
- `react==^18.2.0`
- `react-dom==^18.2.0`
- `react-router-dom==^6.20.1`
- `axios==^1.6.2`
- `@mui/material==^5.15.0`
- `@mui/icons-material==^5.15.0`
- `xterm==^5.3.0` (Text console için)
- `xterm-addon-fit==^0.8.0`
- `xterm-addon-web-links==^0.9.0`

**Not:** Docker container içinde otomatik olarak yüklenir. Manuel kurulum için:
```bash
cd /datacop/frontend
npm install
```

## 6. Docker Container'ları Build Etme

### 6.1. Docker Compose ile Build
```bash
cd /datacop/docker
docker compose build --no-cache
```

### 6.2. Build Durumunu Kontrol Et
```bash
docker compose images
```

## 7. Database Migration'ları

### 7.1. Migration Dosyalarını Kontrol Et
```bash
cd /datacop/backend
ls -la migrations/versions/
```

**Mevcut Migration'lar:**
- `001_initial.py` - İlk schema
- `002_add_ansible_tables.py` - Ansible tabloları
- `003_add_audit_logs.py` - Audit log tablosu
- `004_make_script_id_nullable.py` - Script ID nullable
- `005_add_ad_tables.py` - AD tabloları
- `006_make_audit_user_id_nullable.py` - Audit user_id nullable
- `007_create_admin_and_customer_audit_tables.py` - Ayrı audit log tabloları

### 7.2. Migration'ları Çalıştır
```bash
cd /datacop/docker
docker compose up -d postgres-auth-db
sleep 5
docker compose exec fastapi-backend alembic upgrade head
```

Depo kökünde (`/datacop`) tek `docker-compose.yml` kullanıyorsanız veya host’ta Python 3.9 gibi imajdaki (3.11) ortamdan farklı bir sürüm varken Alembic’i **doğrudan host’ta** çalıştırmak istemiyorsanız, aynı işi sarmalayan betik:

```bash
cd /datacop
./backend/scripts/run_alembic_docker.sh          # varsayılan: upgrade head
./backend/scripts/run_alembic_docker.sh current
```

İsteğe bağlı: `DATACOP_COMPOSE_FILE` (compose dosya yolu), `DATACOP_BACKEND_CONTAINER` (varsayılan `fastapi-backend`).

## 8. Servisleri Başlatma

### 8.1. Tüm Servisleri Başlat
```bash
cd /datacop/docker
docker compose up -d
```

### 8.2. Servis Durumunu Kontrol Et
```bash
docker compose ps
```

Tüm servislerin "Up" durumunda olduğunu doğrulayın:
- `fastapi-backend`
- `react-frontend`
- `postgres-auth-db`
- `postgres-grafana-db`
- `redis`
- `grafana`
- `prometheus` (opsiyonel)
- `ansible-worker`

### 8.3. Logları Kontrol Et
```bash
docker compose logs -f
```

## 9. İlk Yapılandırma

### 9.1. Default Admin Kullanıcı
Backend container'ı başlatıldığında otomatik olarak oluşturulur:
- **Username**: root
- **Password**: root123

Manuel kontrol için:
```bash
cd /datacop/docker
docker compose exec fastapi-backend python scripts/init_db.py
```

### 9.2. Grafana Yapılandırması
```bash
cd /datacop/docker
docker compose exec fastapi-backend python scripts/init_grafana.py
```

Bu script:
- Prometheus datasource'u oluşturur
- Node Exporter dashboard'unu import eder

## 10. Servis Erişim Kontrolleri

### 10.1. Backend API
```bash
curl http://localhost:8000/health
# Beklenen: {"status":"healthy"}

curl http://localhost:8000/
# Beklenen: {"message":"DataCop Enterprise Platform API","version":"1.0.0"}
```

### 10.2. Frontend
Tarayıcıda açın: http://localhost:3000

### 10.3. Grafana
Tarayıcıda açın: http://localhost:3001
- **Username**: admin
- **Password**: admin123

### 10.4. API Documentation
Tarayıcıda açın: http://localhost:8000/docs

## 11. vCenter Entegrasyonu

### 11.1. vCenter Ekleme
1. Admin panelde "vCenter Yönetimi" sekmesine gidin
2. "Yeni vCenter Ekle" butonuna tıklayın
3. vCenter bilgilerini girin:
   - Environment Name
   - Hostname/IP
   - Port (varsayılan: 443)
   - Username
   - Password
4. "Test Et" butonu ile bağlantıyı test edin

### 11.2. VM Senkronizasyonu
- Celery Beat otomatik olarak 5 dakikada bir tüm vCenter'lardan VM'leri senkronize eder
- Manuel senkronizasyon için Admin panelde "VM Listesi" > "Yenile" butonunu kullanın

## 12. Production Yapılandırması

### 12.1. SSL Sertifikaları
```bash
# SSL sertifikalarını ekle
sudo mkdir -p /datacop/docker/nginx/ssl
# Sertifikaları kopyala
```

### 12.2. Nginx Yapılandırması
```bash
cd /datacop/docker/nginx
# nginx.conf dosyasını düzenle
```

### 12.3. Environment Variables Güncelleme
```bash
cd /datacop/docker
nano .env
# Production değerlerini güncelle
```

### 12.4. Resource Limitleri
```bash
cd /datacop/docker
nano docker-compose.yml
# Resource limitlerini ayarla
```

## 13. Backup Stratejisi

### 13.1. Database Backup
```bash
# PostgreSQL backup script
cat > /datacop/scripts/backup_db.sh << 'EOF'
#!/bin/bash
BACKUP_DIR="/datacop/backups"
DATE=$(date +%Y%m%d_%H%M%S)
mkdir -p $BACKUP_DIR

# Auth DB backup
docker compose exec -T postgres-auth-db pg_dump -U postgres datacop_db > $BACKUP_DIR/auth_db_$DATE.sql

# Grafana DB backup
docker compose exec -T postgres-grafana-db pg_dump -U postgres grafana > $BACKUP_DIR/grafana_db_$DATE.sql
EOF

chmod +x /datacop/scripts/backup_db.sh
```

### 13.2. Cron Job Ekleme
```bash
# Günlük backup
crontab -e
# Şu satırı ekle:
0 2 * * * /datacop/scripts/backup_db.sh
```

## 14. Audit Log Dizini ve Log Rotation

### 14.1. Audit Log Dizini Oluşturma

**ÖNEMLİ:** Yeni sunucu kurulumunda audit log dizini ve dosyaları OS seviyesinde oluşturulmalıdır.

**Adımlar:**
```bash
# Audit log dizinini oluştur (APP_NAME normalize edilmiş hali)
sudo mkdir -p /var/log/datacop-enterprise-platform

# Log dosyalarını oluştur
sudo touch /var/log/datacop-enterprise-platform/audit.log
sudo touch /var/log/datacop-enterprise-platform/security.log

# İzinleri ayarla (rsyslog servisi için)
sudo chown syslog:syslog /var/log/datacop-enterprise-platform/*.log
sudo chmod 640 /var/log/datacop-enterprise-platform/*.log
```

**Not:** Dizin adı dinamiktir ve `APP_NAME` environment variable'ına göre değişir. Normalize edilmiş hali genellikle `datacop-enterprise-platform` olur.

### 14.2. Log Rotation Yapılandırması

Audit log dosyalarının otomatik olarak rotate edilmesi için logrotate konfigürasyonu kurulmalıdır.

**Kurulum:**
```bash
# Logrotate konfigürasyon dosyasını kopyala
sudo cp /datacop/docker/logrotate/datacop-audit /etc/logrotate.d/datacop-audit
sudo chmod 644 /etc/logrotate.d/datacop-audit

# Konfigürasyonu test et
sudo logrotate -d /etc/logrotate.d/datacop-audit

# Manuel rotate testi (opsiyonel)
sudo logrotate -f /etc/logrotate.d/datacop-audit
```

**Logrotate Politikası:**
- **Rotate Frequency:** Daily (günlük)
- **Retention:** 30 gün (30 rotated file saklanır)
- **Compression:** Evet (gzip ile sıkıştırılır)
- **Delay Compression:** Evet (bir gün sonra sıkıştırılır)
- **Date Extension:** Evet (tarih uzantısı: `audit.log-20260114.gz`)
- **File Permissions:** 0640 (root:root)

**Örnek Rotated Dosyalar:**
```
/var/log/datacop-enterprise-platform/
├── audit.log                    # Aktif log dosyası
├── audit.log-20260113.gz       # 1 gün önceki (sıkıştırılmış)
├── audit.log-20260112.gz       # 2 gün önceki (sıkıştırılmış)
└── ...
```

**Notlar:**
- Logrotate her gün otomatik çalışır (`/etc/cron.daily/logrotate`)
- 30 günden eski log dosyaları otomatik silinir
- Log dosyası yoksa hata vermez (`missingok`)
- Boş log dosyası rotate edilmez (`notifempty`)
- rsyslog servisi rotate sonrası yeniden yüklenir

## 15. Monitoring ve Alerting

### 15.1. Log Monitoring
```bash
# Docker loglarını takip et
docker compose logs -f fastapi-backend

# Audit log dosyasını takip et
sudo tail -f /var/log/datacop-enterprise-platform/audit.log
```

### 15.2. Resource Monitoring
```bash
# Container resource kullanımı
docker stats
```

## 16. Sorun Giderme

### 15.1. Servisler Başlamıyor
```bash
cd /datacop/docker
docker compose logs
docker compose ps
```

### 15.2. Database Bağlantı Hatası
```bash
docker compose exec postgres-auth-db psql -U postgres -d datacop_db
```

### 15.3. Migration Hataları
```bash
docker compose exec fastapi-backend alembic current
docker compose exec fastapi-backend alembic history
```

### 15.4. Port Çakışmaları
```bash
# Port kullanımını kontrol et
sudo netstat -tulpn | grep -E '8000|3000|3001|5432|5433|6379'
```

## 16. Güncelleme

### 16.1. Kod Güncellemesi
```bash
cd /datacop
# Yeni kodları kopyala

# Container'ları rebuild et
cd /datacop/docker
docker compose build --no-cache
docker compose up -d
```

### 16.2. Migration Güncellemesi
```bash
cd /datacop/docker
docker compose exec fastapi-backend alembic upgrade head
```

## 17. Destek ve Dokümantasyon

- **README.md**: Genel proje dokümantasyonu (depo kökünde: `../README.md`)
- **START.md**: Başlangıç kılavuzu (bu klasörde)
- **RHEL9_SETUP.md**: RHEL 9.4 özel kurulum talimatları (bu klasörde)
- **NGINX.md**: Nginx yapılandırması (bu klasörde)
- **FRONTEND_TROUBLESHOOTING.md**: Frontend sorun giderme (bu klasörde)

## Notlar

- Tüm bağımlılıklar `requirements.txt` ve `package.json` dosyalarında tutulur
- Docker container'ları otomatik olarak bağımlılıkları yükler
- Migration'lar otomatik olarak çalışır (backend container başlatıldığında)
- Default admin kullanıcı otomatik olarak oluşturulur
- Grafana yapılandırması script ile otomatik yapılabilir


