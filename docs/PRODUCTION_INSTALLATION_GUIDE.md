# DataCop Enterprise Platform - Production Kurulum Rehberi

Bu dokümantasyon, DataCop Enterprise Platform'un production ortamında yeni bir sunucuya kurulumu için detaylı bir kılavuzdur.

## 📋 İçindekiler

1. [Pre-Check Adımları](#1-pre-check-adımları)
2. [Sistem Gereksinimleri](#2-sistem-gereksinimleri)
3. [Uygulama Gereksinimleri](#3-uygulama-gereksinimleri)
4. [Kurulum Dosya İçeriği](#4-kurulum-dosya-içeriği)
5. [Port Gereksinimleri](#5-port-gereksinimleri)
6. [Disk Büyüme Yapısı](#6-disk-büyüme-yapısı)
7. [Sayfa Bazlı Ön/Son İşlemler](#7-sayfa-bazlı-önsün-işlemler)
8. [Kurulum Adımları](#8-kurulum-adımları)
9. [Post-Kurulum Yapılandırması](#9-post-kurulum-yapılandırması)
10. [Troubleshooting](#10-troubleshooting)

---

## 1. Pre-Check Adımları

### 1.1. Sistem Kontrolleri

#### 1.1.1. İşletim Sistemi
- [ ] **OS**: RHEL 9.4 veya uyumlu Linux dağıtımı (64-bit)
- [ ] **Mimari**: x86_64
- [ ] **Kernel**: Güncel ve Docker ile uyumlu
- [ ] **Sistem güncellemeleri**: `sudo dnf update -y` yapılmış

#### 1.1.2. Donanım Kontrolleri
- [ ] **Disk Alanı**: Minimum 20GB boş alan (50GB+ önerilir)
  - Kontrol: `df -h`
- [ ] **RAM**: Minimum 8GB (16GB+ önerilir)
  - Kontrol: `free -h`
- [ ] **CPU**: Minimum 4 core (8 core+ önerilir)
  - Kontrol: `nproc` veya `lscpu`

#### 1.1.3. Ağ Kontrolleri
- [ ] **DNS**: Sunucu FQDN ile erişilebilir olmalı
  - Kontrol: `hostname -f`
- [ ] **Port Kontrolleri**: Gerekli portlar açık olmalı (bkz. [Port Gereksinimleri](#5-port-gereksinimleri))
  - Kontrol: `netstat -tulpn | grep -E '80|443|8000|3000|5432|6379'`
- [ ] **Firewall**: Gerekli portlar için kurallar tanımlanmış
- [ ] **Network Erişimi**: Internal network'te servisler arası iletişim mümkün

#### 1.1.4. İzin Kontrolleri
- [ ] **Sudo Yetkisi**: Kurulum için sudo yetkisi gerekli
  - Kontrol: `sudo -v`
- [ ] **Dizin Oluşturma Yetkisi**: APP_BASE_DIR için yazma yetkisi
  - Kontrol: İstenen dizinde `mkdir -p test && rmdir test`
- [ ] **Syslog Yetkisi**: `/var/log` altında dizin oluşturma yetkisi (sudo ile)

#### 1.1.5. Paket Kontrolleri
- [ ] **Docker**: 24.0+ kurulu ve çalışıyor
  - Kontrol: `docker --version`
- [ ] **Docker Compose**: V2 plugin kurulu
  - Kontrol: `docker compose version`
- [ ] **Bash**: 4.0+ kurulu (genelde varsayılan)
  - Kontrol: `bash --version`
- [ ] **OpenSSL**: 1.1.1+ kurulu (genelde varsayılan)
  - Kontrol: `openssl version`
- [ ] **Python 3** (Opsiyonel ama önerilir): Kurulu
  - Kontrol: `python3 --version`
- [ ] **rsyslog**: Kurulu ve çalışıyor (audit loglar için)
  - Kontrol: `systemctl status rsyslog`

### 1.2. Docker Kontrolleri

- [ ] **Docker Servisi**: Aktif ve çalışıyor
  - Kontrol: `systemctl status docker`
- [ ] **Docker Daemon**: Erişilebilir
  - Kontrol: `docker info`
- [ ] **Port Çakışmaları**: Gerekli portlar kullanımda değil
  - Kontrol: Port listesi için bkz. [Port Gereksinimleri](#5-port-gereksinimleri)

### 1.3. Dış Bağımlılık Kontrolleri

- [ ] **vCenter Erişimi** (varsa): vCenter server'a network erişimi
  - Kontrol: `ping <vcenter-hostname>` veya `telnet <vcenter-hostname> 443`
- [ ] **AD Erişimi** (varsa): Active Directory server'a network erişimi
  - Kontrol: `ping <ad-server>` veya `telnet <ad-server> 389` / `636`
- [ ] **DNS Çözümleme**: vCenter/AD hostname'leri çözümleniyor
  - Kontrol: `nslookup <vcenter-hostname>` veya `nslookup <ad-server>`

---

## 2. Sistem Gereksinimleri

### 2.1. Donanım Gereksinimleri

| Kriter | Minimum | Önerilen |
|--------|---------|----------|
| **CPU** | 4 core | 8 core+ |
| **RAM** | 8GB | 16GB+ |
| **Disk Alanı** | 20GB boş | 50GB+ boş |
| **Network** | 1 Gbps (internal) | 1 Gbps+ (internal) |

### 2.2. Yazılım Gereksinimleri

| Yazılım | Minimum Versiyon | Kontrol Komutu |
|---------|-----------------|----------------|
| **OS** | RHEL 9.4 veya uyumlu | `cat /etc/os-release` |
| **Docker** | 24.0+ | `docker --version` |
| **Docker Compose** | V2 plugin | `docker compose version` |
| **Bash** | 4.0+ | `bash --version` |
| **OpenSSL** | 1.1.1+ | `openssl version` |

### 2.3. Sistem Servisleri

| Servis | Durum | Açıklama |
|--------|-------|----------|
| **rsyslog** | Aktif | Audit loglar için gerekli |
| **systemd** | Aktif | Docker servisi için gerekli |
| **Firewall** | Aktif/Pasif | Kurum politikasına göre (port kuralları tanımlanmalı) |

### 2.4. Paket Gereksinimleri (Script için)

#### 2.4.1. Zorunlu Paketler
- `bash` - Script execution (genelde varsayılan)
- `openssl` - Şifre/key generation (genelde varsayılan)
- `sudo` - Syslog dizin/izin ayarları için (genelde varsayılan)
- `rsyslog` - Audit loglar için (genelde varsayılan)

#### 2.4.2. Opsiyonel ama Önerilen Paketler
- `python3` - ENCRYPTION_KEY generation için (fallback var)
- `python3-cryptography` - Fernet key generation için

**Not:** Python yoksa script fallback yapar (openssl ile ENCRYPTION_KEY üretir), ancak `cryptography.fernet.Fernet` tercih edilir.

---

## 3. Uygulama Gereksinimleri

### 3.1. Container Bağımlılıkları

Uygulama Docker container'ları kullanır. Container'lar otomatik olarak şu yazılımları içerir:

| Container | İçerdiği Yazılım | Versiyon |
|-----------|------------------|----------|
| **fastapi-backend** | Python 3.11 | 3.11+ |
| **react-frontend** | Node.js 20 | 20+ |
| **postgres-auth-db** | PostgreSQL 15 | 15+ |
| **postgres-grafana-db** | PostgreSQL 15 | 15+ |
| **postgres-grafana-vmware-db** | PostgreSQL 15 | 15+ |
| **redis** | Redis 7 | 7+ |
| **grafana** | Grafana Latest | Latest |
| **grafana-vmware** | Grafana Latest | Latest |
| **prometheus** | Prometheus Latest | Latest |
| **prometheus-vmware** | Prometheus Latest | Latest |
| **nginx** | Nginx Alpine | Alpine |
| **vmware-exporter** | VMware Exporter | Latest |
| **node-exporter** | Node Exporter | Latest |
| **owasp-zap** | OWASP ZAP | Stable |

### 3.2. Dış Bağımlılıklar

#### 3.2.1. VMware/vCenter (Opsiyonel)
- **Amaç**: VM yönetimi ve monitoring
- **Gereksinimler**:
  - vCenter Server erişilebilir olmalı
  - Network erişimi (port 443)
  - vCenter kullanıcı hesabı (read-write yetkisi)
  - vCenter CA sertifikası (opsiyonel, SSL doğrulama için)

#### 3.2.2. Active Directory (Opsiyonel)
- **Amaç**: IAM (kullanıcı/grup yönetimi, SSO)
- **Gereksinimler**:
  - AD Server erişilebilir olmalı
  - Network erişimi (port 389 LDAP veya 636 LDAPS)
  - AD bind kullanıcı hesabı
  - AD CA sertifikası (opsiyonel, SSL doğrulama için)
  - Kerberos keytab dosyası (SSO için, opsiyonel)

#### 3.2.3. DNS (Önerilen)
- **Amaç**: Hostname çözümleme
- **Gereksinimler**:
  - DNS server erişilebilir olmalı
  - vCenter/AD hostname'leri DNS'de tanımlı olmalı
  - Production domain için DNS kayıtları (A record veya CNAME)

---

## 4. Kurulum Dosya İçeriği

### 4.1. Zorunlu Dosya ve Klasörler

Yeni sunucuya taşınması gereken dosyalar:

#### 4.1.1. Kök Dizin Dosyaları
```
/datacop/
├── docker-compose.yml          # ⚠️ ZORUNLU - Ana compose dosyası
├── .env.example                # ⚠️ ZORUNLU - Template dosyası (script için referans)
└── .gitignore                  # Opsiyonel (ignore pattern'leri için)
```

#### 4.1.2. Backend Dizini (Tamamen)
```
/datacop/backend/
├── Dockerfile                  # ⚠️ ZORUNLU - Container build için
├── requirements.txt            # ⚠️ ZORUNLU - Python dependencies
├── alembic.ini                 # ⚠️ ZORUNLU - Migration config
├── app/                        # ⚠️ ZORUNLU - Uygulama kodu
├── migrations/                 # ⚠️ ZORUNLU - Database migrations
└── scripts/                    # ⚠️ ZORUNLU - Init scripts (wait_for_db.py, vb.)
```

#### 4.1.3. Frontend Dizini (Tamamen)
```
/datacop/frontend/
├── Dockerfile                  # ⚠️ ZORUNLU - Container build için
├── package.json                # ⚠️ ZORUNLU - Node dependencies
├── package-lock.json           # Opsiyonel (lockfile varsa)
├── public/                     # ⚠️ ZORUNLU - Static files
├── src/                        # ⚠️ ZORUNLU - React kodu
└── tsconfig.json               # Opsiyonel (TypeScript config)
```

#### 4.1.4. Docker Dizini (Tamamen)
```
/datacop/docker/
├── nginx/                      # ⚠️ ZORUNLU
│   └── nginx.conf              # Nginx configuration
├── prometheus/                 # ⚠️ ZORUNLU
│   └── prometheus.yml          # Prometheus config
├── prometheus-vmware/          # ⚠️ ZORUNLU
│   └── prometheus-vmware.yml   # Prometheus VMware config (boş olabilir)
└── ansible-worker/             # ⚠️ ZORUNLU
    ├── Dockerfile
    └── ansible_worker.py
```

#### 4.1.5. Scripts Dizini (Tamamen)
```
/datacop/scripts/
├── install.sh                  # ⚠️ ZORUNLU - Kurulum scripti
└── (diğer script'ler)          # Opsiyonel
```

#### 4.1.6. Backup Dizini Script'leri (Opsiyonel ama Önerilir)
```
/datacop/backup/
├── backup.sh                   # ⚠️ ZORUNLU - Full backup script
├── online_backup.sh            # ⚠️ ZORUNLU - Online backup script
├── restore.sh                  # ⚠️ ZORUNLU - Full restore script
├── online_restore.sh           # ⚠️ ZORUNLU - Online restore script
└── README.md                   # ⚠️ Opsiyonel - Dokümantasyon
```

**Not:** Backup script'leri UI'daki backup/restore'den farklıdır. UI sadece database backup/restore yapar, script'ler full backup (kod + volumes + images + database) yapar.

### 4.2. Taşınmaması Gereken Dosyalar

Aşağıdaki dosyalar yeni sunucuya taşınmamalıdır:

- `.env` - Script tarafından oluşturulur
- `backup/*.zip` - Backup arşivleri (yeni sunucuda gerekmez)
- `backup/online_full_backup_*/` - Backup dizinleri
- `backup/nohup.out` - Log dosyaları
- `keytabs/` - Production'da ayrı yüklenir
- `backend/certs/` - Production'da sertifikalar sonradan eklenir
- `docker/volumes/`, `docker/containers/` - Docker volume'leri (Docker tarafından yönetilir)
- `node_modules/`, `__pycache__/` - Build çıktıları (container'da oluşur)
- `.git/` - Version control için gerekli değil (git clone için gerekir)
- Test dosyaları (`test_*.sh`, `test_*.py`) - Test dosyaları

### 4.3. Opsiyonel Dosyalar (Taşınması Önerilir)

- `README.md`, `INSTALLATION.md`, `PRODUCTION_DEPLOYMENT.md` - Dokümantasyon
- `docs/` - Dokümantasyon dizini
- `.cursorrules` - Proje kuralları (geliştirme için)

---

## 5. Port Gereksinimleri

### 5.1. Port Tablosu

| Port | Servis | Source | Destination | Yön | Açıklama |
|------|--------|--------|-------------|-----|----------|
| **80** | Nginx HTTP | External Client | nginx Container | Tek Yönlü (Inbound) | HTTP → HTTPS redirect (production) |
| **443** | Nginx HTTPS | External Client | nginx Container | Çift Yönlü | HTTPS trafiği (request/response, production) |
| **8000** | Backend API | Internal Network | fastapi-backend Container | Çift Yönlü | API istekleri (opsiyonel direct erişim) |
| **3000** | Frontend Dev | Internal Network | react-frontend Container | Çift Yönlü | Development server (opsiyonel, production'da Nginx kullanılır) |
| **3001** | Grafana | Internal Network | grafana Container | Çift Yönlü | Grafana UI (opsiyonel direct erişim, production'da Nginx kullanılır) |
| **5432** | PostgreSQL Auth | Internal Network | postgres-auth-db Container | Çift Yönlü | Database bağlantıları (backend, celery, vb.) |
| **5433** | PostgreSQL Grafana | Internal Network | postgres-grafana-db Container | Çift Yönlü | Grafana database bağlantıları |
| **5434** | PostgreSQL Grafana VMware | Internal Network | postgres-grafana-vmware-db Container | Çift Yönlü | Grafana VMware database bağlantıları |
| **6379** | Redis | Internal Network | redis Container | Çift Yönlü | Cache/Queue bağlantıları (backend, celery) |
| **9090** | Prometheus | Internal Network | prometheus Container | Çift Yönlü | Prometheus UI (opsiyonel direct erişim) |
| **9091** | Prometheus VMware | Internal Network | prometheus-vmware Container | Çift Yönlü | Prometheus VMware UI (opsiyonel direct erişim) |
| **9272** | VMware Exporter | prometheus-vmware Container | vmware-exporter Container | Tek Yönlü (Outbound) | Metrik toplama (prometheus-vmware → vmware-exporter) |
| **9100** | Node Exporter | prometheus Container | node-exporter Container | Tek Yönlü (Outbound) | VM metrikleri (prometheus → node-exporter) |
| **8080** | Ansible Worker | fastapi-backend Container | ansible-worker Container | Çift Yönlü | Ansible execution API (backend → ansible-worker) |
| **8090** | OWASP ZAP | Internal Network | owasp-zap Container | Çift Yönlü | Security scanner (opsiyonel, internal network) |

### 5.2. Port Kategorileri

#### 5.2.1. External Ports (Dışarıdan Erişilebilir)
- **80** (HTTP) - Nginx → HTTPS redirect
- **443** (HTTPS) - Nginx → Uygulama

**Not:** Production'da sadece 80/443 dışarıdan açık olmalı, diğer portlar internal network için.

#### 5.2.2. Internal Ports (Sadece Internal Network)
- **8000** - Backend API (opsiyonel direct erişim)
- **3000** - Frontend Dev (opsiyonel, production'da Nginx kullanılır)
- **3001** - Grafana (opsiyonel direct erişim, production'da Nginx kullanılır)
- **5432, 5433, 5434** - PostgreSQL databases
- **6379** - Redis
- **9090, 9091** - Prometheus instances (opsiyonel direct erişim)
- **9272** - VMware Exporter (prometheus-vmware → vmware-exporter)
- **9100** - Node Exporter (prometheus → node-exporter)
- **8080** - Ansible Worker (backend → ansible-worker)
- **8090** - OWASP ZAP (opsiyonel, internal network)

### 5.3. Container'lar Arası İletişim

Container'lar Docker bridge network (`datacop-network`) üzerinden iletişim kurar. Port mapping'e gerek yok, servis isimleri ile erişilir:

- `fastapi-backend` → `postgres-auth-db:5432`
- `fastapi-backend` → `redis:6379`
- `grafana` → `postgres-grafana-db:5432`
- `prometheus-vmware` → `vmware-exporter:9272`
- `prometheus` → `node-exporter:9100`
- vb.

**Not:** Container'lar arası iletişim için port mapping gerekmez, sadece network üzerinden servis isimleri ile erişilir.

### 5.4. Firewall Kuralları

Production'da firewall kuralları:

| Port | Source | Destination | Aksiyon | Açıklama |
|------|--------|-------------|---------|----------|
| **80** | External Network | nginx Container | Allow | HTTP → HTTPS redirect |
| **443** | External Network | nginx Container | Allow | HTTPS trafiği |
| **8000** | Internal Network | fastapi-backend Container | Allow | Backend API (opsiyonel) |
| **3000, 3001, 5432-5434, 6379, 9090-9091, 8080, 8090** | Internal Network Only | Container'lar | Allow | Internal servisler (dışarıdan erişilemez) |
| **Diğer tüm portlar** | Any | Any | Deny | Varsayılan deny |

**Not:** Internal network'teki servislerin dışarıdan erişilemediğinden emin olun.

---

## 6. Disk Büyüme Yapısı

### 6.1. APP_BASE_DIR İçinde Büyüyen Dizinler

Eğer `APP_BASE_DIR=/APP` ise, aşağıdaki dizinler `/APP` içinde büyür:

| Dizin | Büyüklük | Açıklama |
|-------|----------|----------|
| `./backend/` | ~1-2GB | Backend kod + logs (container içinde `/app`) |
| `./docker/prometheus/sd/` | ~10-50MB | Prometheus service discovery dosyaları |
| `./docker/prometheus-vmware/` | ~10-50MB | Prometheus VMware config (backend tarafından güncellenir) |
| `./docker/nginx/ssl/` | ~1-10MB | SSL sertifikaları (statik, büyümez) |
| `${APP_BASE_DIR}/keytabs/` | ~1-10MB | Kerberos keytab dosyaları (statik, büyümez) |
| `${APP_BASE_DIR}/backend/certs/` | ~1-10MB | CA sertifikaları (statik, büyümez) |
| `${APP_BASE_DIR}/backup/` | ~5-50GB+ | Backup dosyaları (script tarafından oluşturulur, kullanıma göre büyür) |
| `./docker-data/volumes/` (linkleme ile) | ~10-50GB+ | **Docker volumes (databases, cache, metrics)** |
| `./docker-data/image/` (linkleme ile) | ~5-10GB | Docker images |
| `./docker-data/containers/` (linkleme ile) | ~1-5GB | Container filesystems |

**Toplam `/APP` İçinde:** ~20-100GB+ (kullanıma göre değişir)

**Not:** Eğer `/var/lib/docker` → `/APP/docker-data` linklenirse, Docker volumes, images ve containers `/APP` içinde büyür.

### 6.2. APP_BASE_DIR Dışında Kullanılan Dizinler

Uygulama aşağıdaki sistem dizinlerini de kullanır:

| Dizin | Büyüklük | Açıklama |
|-------|----------|----------|
| `/var/log/<app-name>/` | ~1-2GB/ay | Audit log dosyaları (log rotation ile max 30 gün) |
| **Toplam `/var` İçinde:** | **~1-2GB/ay** | Log rotation ile sınırlı |

**Not:** `/var/log/<app-name>/` dizini rsyslog tarafından yönetilir. Log rotation ile sınırlıdır (max 30 gün, günlük rotate).

**Alternatif:** `/var/log/<app-name>/` dizini `/APP/logs/<app-name>/` içine mount edilebilir, bu durumda tüm büyüme `/APP` içinde olur. Ancak bu standart Unix/Linux log dizin yapısından sapar.

### 6.3. Docker Data Directory Linkleme

Eğer `/var/lib/docker` → `/APP/docker-data` linklenirse:

- **Docker volumes**: `/APP/docker-data/volumes/` altında saklanır
- **Docker images**: `/APP/docker-data/image/` altında saklanır
- **Docker containers**: `/APP/docker-data/containers/` altında saklanır

**Sonuç:** Neredeyse tüm büyüme `/APP` içinde olur (sadece `/var/log/<app-name>/` hariç).

### 6.4. Disk Kullanım Özeti

| Konum | Büyüklük | Açıklama |
|-------|----------|----------|
| **APP_BASE_DIR içinde** | ~20-100GB+ | Kod, volumes, images, backups |
| **/var/log içinde** | ~1-2GB/ay | Audit logs (log rotation ile sınırlı) |
| **Toplam** | **~20-100GB+** | Kullanıma göre değişir |

**Önerilen Disk Boyutu:** Minimum 50GB boş alan (production için).

---

## 7. Sayfa Bazlı Ön/Son İşlemler

### 7.1. Dashboard Sayfası

#### 7.1.1. Ön İşlemler (Kurulum Öncesi/Güncelleme)
- [ ] vCenter'lar eklenmiş ve aktif olmalı
  - Yapılacak: vCenter Management sayfasından vCenter ekleme

#### 7.1.2. Son İşlemler (Kurulum Sonrası/Güncelleme)
- [ ] Grafana datasource'ları yapılandırılmış
  - Yapılacak: Grafana UI'dan Prometheus datasource ekleme
- [ ] Dashboard'lar import edilmiş (opsiyonel)
  - Yapılacak: Grafana UI'dan dashboard import etme

**Not:** Dashboard sayfası vCenter'ları gösterir, alarm listesi gösterir, stat cards (Total VM, vCenters Count, Powered On/Off VMs) gösterir.

---

### 7.2. VM List Sayfası

#### 7.2.1. Ön İşlemler
- [ ] vCenter entegrasyonu yapılmış
  - Yapılacak: vCenter Management sayfasından vCenter ekleme ve test etme
- [ ] VM senkronizasyonu tamamlanmış
  - Yapılacak: vCenter Management sayfasından "Sync" butonu veya otomatik sync (5 dakika)
- [ ] IAM host target ataması yapılmış (customer için)
  - Yapılacak: IAM Module → Users/Groups → Host Targets ataması
- [ ] IAM host permissions yapılandırılmış (customer için)
  - Yapılacak: IAM Module → Users/Groups → Host Permissions yapılandırması

#### 7.2.2. Son İşlemler
- [ ] VM listesi görüntüleniyor
  - Kontrol: VM List sayfasında VM'ler listeleniyor
- [ ] Power operations çalışıyor (yetki kontrolü ile)
  - Kontrol: VM'ler üzerinde power on/off/restart işlemleri test edilmeli
- [ ] Console erişimi çalışıyor
  - Kontrol: VM console (VMRC, HTML5, Text) erişimi test edilmeli
- [ ] ISO mount/disconnect çalışıyor
  - Kontrol: ISO mount ve disconnect işlemleri test edilmeli

**Not:** VM List sayfası admin ve customer kullanıcıları için farklı yetkilendirmelerle çalışır (IAM host target ve host permissions).

---

### 7.3. VM Monitoring Sayfası

#### 7.3.1. Ön İşlemler
- [ ] vCenter entegrasyonu yapılmış
  - Yapılacak: vCenter Management sayfasından vCenter ekleme
- [ ] Prometheus-vmware config güncellenmiş
  - Yapılacak: vCenter CRUD işlemlerinde otomatik güncellenir
  - Manuel: Grafana Integration sayfasından "Update Prometheus VMware Config" butonu
- [ ] VMware exporter config güncellenmiş
  - Yapılacak: vCenter CRUD işlemlerinde otomatik güncellenir
- [ ] Prometheus-vmware servisi çalışıyor
  - Kontrol: `docker ps | grep prometheus-vmware`
- [ ] VMware exporter servisi çalışıyor
  - Kontrol: `docker ps | grep vmware-exporter`

#### 7.3.2. Son İşlemler
- [ ] VM metrikleri görüntüleniyor
  - Kontrol: VM Monitoring sayfasında grafikler gösteriliyor
- [ ] Prometheus-vmware bağlantısı çalışıyor
  - Kontrol: Metrics endpoint'i erişilebilir (`/api/v1/vms/monitoring/metrics/{vm_name}`)

**Not:** VM Monitoring sayfası Prometheus-vmware'dan metrikleri çeker. Rate limiting'den muaf tutulmuştur.

---

### 7.4. vCenter Management Sayfası

#### 7.4.1. Ön İşlemler
- [ ] vCenter erişim bilgileri hazır
  - Gerekli: vCenter hostname/IP, port (varsayılan: 443), kullanıcı adı, şifre
- [ ] vCenter CA sertifikası hazır (opsiyonel)
  - Yapılacak: `/backend/certs/vcenter-ca.pem` dosyasına sertifikayı kaydetme
  - Alternatif: SSL doğrulama devre dışı (varsayılan)

#### 7.4.2. Son İşlemler
- [ ] vCenter bağlantı testi başarılı
  - Yapılacak: vCenter Management sayfasından "Test Et" butonu
- [ ] VM senkronizasyonu başarılı
  - Yapılacak: vCenter Management sayfasından "Sync" butonu veya otomatik sync
- [ ] Prometheus-vmware config otomatik güncellenmiş
  - Yapılacak: vCenter CRUD işlemlerinde otomatik güncellenir (background)
- [ ] VMware exporter config otomatik güncellenmiş
  - Yapılacak: vCenter CRUD işlemlerinde otomatik güncellenir (background)

**Not:** vCenter eklendikten sonra Prometheus-vmware config ve VMware exporter config otomatik olarak güncellenir (background'da, `asyncio.create_task`).

---

### 7.5. IAM Module Sayfası

#### 7.5.1. Ön İşlemler
- [ ] AD erişim bilgileri hazır
  - Gerekli: AD server, port (varsayılan: 389 LDAP veya 636 LDAPS), base DN, bind kullanıcı adı, şifre
- [ ] AD CA sertifikası hazır (opsiyonel)
  - Yapılacak: `/backend/certs/ad-ca.pem` dosyasına sertifikayı kaydetme
  - Alternatif: SSL doğrulama devre dışı (varsayılan)

#### 7.5.2. Son İşlemler
- [ ] AD bağlantı testi başarılı
  - Yapılacak: IAM Module → AD Config → "Test Et" butonu
- [ ] User/Group sync başarılı
  - Yapılacak: IAM Module → Users/Groups → "Sync" butonu
- [ ] Host target atamaları yapılmış (customer için)
  - Yapılacak: IAM Module → Users/Groups → Host Targets ataması
- [ ] Host permissions yapılandırılmış (customer için)
  - Yapılacak: IAM Module → Users/Groups → Host Permissions yapılandırması
- [ ] Kerberos keytab yüklenmiş (SSO için, opsiyonel)
  - Yapılacak: IAM Module → AD Config → "Keytab Upload" butonu
- [ ] SSO yapılandırması yapılmış (SSO için, opsiyonel)
  - Yapılacak: Security Settings → SSO ayarları

**Not:** IAM Module kullanıcı ve grup yönetimi için Active Directory entegrasyonu sağlar. Host target ve host permissions customer kullanıcıları için VM erişim yetkilendirmesi yapar.

---

### 7.6. Automation Hub (Ansible Management) Sayfası

#### 7.6.1. Ön İşlemler
- [ ] Ansible script'leri tanımlı (opsiyonel)
  - Yapılacak: Automation Hub → Deployables → Script ekleme
- [ ] SSH key'leri yapılandırılmış (playbook'lar için)
  - Yapılacak: Host'taki SSH key'lerin `/root/.ssh` altında olması (docker-compose.yml'de mount edilir)

#### 7.6.2. Son İşlemler
- [ ] Ansible script execution çalışıyor
  - Kontrol: Automation Hub → Executions → Script çalıştırma testi
- [ ] Live logs görüntüleniyor
  - Kontrol: Execution detayında live log stream çalışıyor

**Not:** Automation Hub Ansible playbook'larını çalıştırmak için kullanılır. SSH key'leri container'a mount edilir (`/root/.ssh`).

---

### 7.7. Grafana Integration Sayfası

#### 7.7.1. Ön İşlemler
- [ ] Grafana servisi çalışıyor
  - Kontrol: `docker ps | grep grafana`
- [ ] Prometheus servisi çalışıyor (Node Exporter için)
  - Kontrol: `docker ps | grep prometheus`
- [ ] Prometheus-vmware servisi çalışıyor (VMware için)
  - Kontrol: `docker ps | grep prometheus-vmware`

#### 7.7.2. Son İşlemler
- [ ] Grafana datasource'ları yapılandırılmış
  - Yapılacak: Grafana UI'dan Prometheus datasource ekleme
- [ ] Dashboard'lar import edilmiş (opsiyonel)
  - Yapılacak: Grafana UI'dan dashboard import etme
- [ ] Prometheus targets güncellenmiş (Node Exporter için)
  - Yapılacak: Grafana Integration sayfasından "Update Prometheus Targets" butonu
- [ ] Prometheus-vmware config güncellenmiş (VMware için)
  - Yapılacak: Grafana Integration sayfasından "Update Prometheus VMware Config" butonu

**Not:** Grafana Integration sayfası Node Exporter (VM Guest OS metrikleri) ve VMware metrikleri için Grafana dashboard URL'leri sağlar.

---

### 7.8. VM Performance Sayfası

#### 7.8.1. Ön İşlemler
- [ ] vCenter entegrasyonu yapılmış
- [ ] Prometheus-vmware config güncellenmiş
- [ ] Prometheus-vmware servisi çalışıyor

#### 7.8.2. Son İşlemler
- [ ] Performance grafikleri görüntüleniyor
  - Kontrol: VM Performance sayfasında CPU, memory, network grafikleri gösteriliyor

**Not:** VM Performance sayfası Prometheus-vmware'dan performance metrikleri çeker ve Plotly grafikleri ile gösterir.

---

### 7.9. Settings (Security Settings) Sayfası

#### 7.9.1. Ön İşlemler
- [ ] SSL sertifikaları hazır (opsiyonel)
  - Yapılacak: `/docker/nginx/ssl/` dizinine `cert.pem` ve `key.pem` kaydetme
- [ ] AD CA sertifikası hazır (CSR için, opsiyonel)
  - Yapılacak: `/backend/certs/ad-ca.pem` dosyasına sertifikayı kaydetme

#### 7.9.2. Son İşlemler
- [ ] SSL sertifikaları yüklenmiş (opsiyonel)
  - Yapılacak: Settings → Security Settings → Nginx SSL → Certificate Upload
- [ ] CSR oluşturulmuş (AD signing için, opsiyonel)
  - Yapılacak: Settings → Security Settings → Nginx SSL → Generate CSR
- [ ] AD'den imzalı sertifika yüklenmiş (opsiyonel)
  - Yapılacak: Settings → Security Settings → Nginx SSL → Certificate Upload (AD'den imzalı sertifika)

**Not:** Nginx certificate upload sonrası Nginx restart gerekli değildir (sertifikalar dinamik olarak yüklenir).

---

### 7.10. Audit Logs Sayfası

#### 7.10.1. Ön İşlemler
- [ ] rsyslog servisi aktif
  - Kontrol: `systemctl status rsyslog`
- [ ] Syslog dizini oluşturulmuş
  - Yapılacak: Script tarafından otomatik oluşturulur (`/var/log/<app-name>/audit.log`)
- [ ] rsyslog config oluşturulmuş
  - Yapılacak: Script tarafından otomatik oluşturulur (`/etc/rsyslog.d/50-datacop.conf`)

#### 7.10.2. Son İşlemler
- [ ] Audit log'lar görüntüleniyor
  - Kontrol: Audit Logs sayfasında log'lar listeleniyor
- [ ] Syslog entegrasyonu çalışıyor
  - Kontrol: `/var/log/<app-name>/audit.log` dosyasına log'lar yazılıyor
- [ ] Log rotation çalışıyor (opsiyonel)
  - Kontrol: Eski log dosyaları rotate ediliyor

**Not:** Audit Logs sayfası database'deki audit log'ları gösterir. Syslog entegrasyonu Unix socket (`/dev/log`) üzerinden rsyslog'a gönderir.

---

## 8. Kurulum Adımları

### 8.1. Hızlı Kurulum (Önerilen - Script ile)

#### 8.1.1. Dosya Transferi

Yeni sunucuya proje dosyalarını taşıyın:

**Yöntem 1: rsync (Önerilen)**
```bash
# Eski sunucuda
rsync -av --exclude='.env' \
         --exclude='backup/*.zip' \
         --exclude='backup/online_full_backup_*/' \
         --exclude='backup/nohup.out' \
         --exclude='keytabs/' \
         --exclude='backend/certs/' \
         --exclude='node_modules/' \
         --exclude='__pycache__/' \
         --exclude='.git/' \
         --exclude='docker/volumes/' \
         --exclude='docker/containers/' \
         /datacop/ user@new-server:/APP/
```

**Yöntem 2: tar + scp**
```bash
# Eski sunucuda
cd /datacop
tar --exclude='.env' \
    --exclude='backup/*.zip' \
    --exclude='backup/online_full_backup_*/' \
    --exclude='keytabs' \
    --exclude='backend/certs' \
    --exclude='node_modules' \
    --exclude='__pycache__' \
    --exclude='.git' \
    --exclude='docker/volumes' \
    --exclude='docker/containers' \
    -czf datacop-deployment.tar.gz \
    docker-compose.yml .env.example .gitignore \
    backend/ frontend/ docker/ scripts/ backup/*.sh backup/README.md \
    README.md INSTALLATION.md docs/

# Yeni sunucuya kopyala
scp datacop-deployment.tar.gz user@new-server:/APP/
# Yeni sunucuda
cd /APP
tar -xzf datacop-deployment.tar.gz
```

**Yöntem 3: Git (En Temiz)**
```bash
# Yeni sunucuda
cd /APP
git clone <repo-url> .
# .env dosyası zaten .gitignore'da
```

#### 8.1.2. Kurulum Scripti Çalıştırma

```bash
# Yeni sunucuda
cd /APP
chmod +x scripts/install.sh
./scripts/install.sh
```

**Script Soracaklar:**
1. Dil seçimi (TR/EN) - Varsayılan: EN
2. Application base directory - Varsayılan: `/APP` (PROJECT_ROOT'tan alınır)
3. Application name - Varsayılan: `DataCop Enterprise Platform`
4. Application domain (FQDN) - Varsayılan: `hostname -f` (otomatik algılama)

**Script Otomatik Yapacaklar:**
- Şifre ve key'leri otomatik oluşturur (POSTGRES_PASSWORD, SECRET_KEY, ENCRYPTION_KEY, vb.)
- `.env` dosyasını oluşturur
- Dizin yapısını oluşturur (`APP_BASE_DIR/backend/certs`, `APP_BASE_DIR/docker/nginx/ssl`, vb.)
- Syslog/rsyslog yapılandırmasını oluşturur (`/var/log/<app-name>/audit.log`)
- Dosya izinlerini ayarlar (`.env` dosyası için `chmod 600`)

#### 8.1.3. Docker Compose ile Başlatma

```bash
cd /APP
docker compose up -d --build
```

**Not:** İlk build uzun sürebilir (image'lerin çekilmesi ve build edilmesi).

#### 8.1.4. Container Durumu Kontrolü

```bash
docker compose ps
```

Tüm container'ların "Up" durumunda olduğunu doğrulayın.

#### 8.1.5. Log Kontrolü

```bash
docker compose logs -f
```

Hata olup olmadığını kontrol edin.

---

### 8.2. Manuel Kurulum (Alternatif)

Manuel kurulum için `INSTALLATION.md` dosyasına bakın.

---

## 9. Post-Kurulum Yapılandırması

### 9.1. SSL Sertifikaları Yükleme

#### 9.1.1. Nginx SSL Sertifikaları

**Seçenek A: Self-Signed (Test için)**
- Yapılacak: Settings → Security Settings → Nginx SSL → Generate Self-Signed Certificate
- Sonuç: Test için kullanılabilir, production'da önerilmez

**Seçenek B: CSR Oluşturma ve AD Signing**
- Yapılacak: Settings → Security Settings → Nginx SSL → Generate CSR
- Sonuç: CSR dosyası oluşturulur, AD admin'e gönderilir ve imzalanır
- Yapılacak: AD'den imzalı sertifika Settings → Security Settings → Nginx SSL → Certificate Upload ile yüklenir

**Seçenek C: Let's Encrypt veya Kurumsal CA**
- Yapılacak: Sertifikalar `/APP/docker/nginx/ssl/` dizinine `cert.pem` ve `key.pem` olarak kaydedilir
- İzinler: `cert.pem` → `chmod 644`, `key.pem` → `chmod 600`

#### 9.1.2. AD CA Sertifikası (Opsiyonel)

- Yapılacak: `/APP/backend/certs/ad-ca.pem` dosyasına AD CA sertifikasını kaydetme
- Amaç: AD bağlantılarında SSL doğrulama

#### 9.1.3. vCenter CA Sertifikası (Opsiyonel)

- Yapılacak: `/APP/backend/certs/vcenter-ca.pem` dosyasına vCenter CA sertifikasını kaydetme
- Amaç: vCenter bağlantılarında SSL doğrulama

**Not:** Sertifika değişikliklerinden sonra container'ları yeniden başlatmak gerekebilir.

---

### 9.2. vCenter Entegrasyonu (Varsa)

#### 9.2.1. vCenter Ekleme

1. Admin panel → vCenter Management → "Yeni vCenter Ekle"
2. vCenter bilgilerini girin:
   - Environment Name
   - vCenter Name
   - Hostname/IP
   - Port (varsayılan: 443)
   - Username
   - Password
3. "Test Et" butonu ile bağlantıyı test edin
4. "Kaydet" butonu ile vCenter'ı ekleyin

**Not:** vCenter eklendikten sonra Prometheus-vmware config ve VMware exporter config otomatik olarak güncellenir (background'da).

#### 9.2.2. VM Senkronizasyonu

- **Otomatik**: Celery Beat her 5 dakikada bir otomatik sync yapar
- **Manuel**: vCenter Management sayfasından "Sync" butonu ile manuel sync

---

### 9.3. Active Directory Entegrasyonu (Varsa)

#### 9.3.1. AD Config Yapılandırması

1. Admin panel → IAM Module → AD Config
2. AD bilgilerini girin:
   - Domain
   - Server
   - Port (varsayılan: 389 LDAP veya 636 LDAPS)
   - Base DN
   - Bind Username
   - Bind Password
3. "Test Et" butonu ile bağlantıyı test edin
4. "Kaydet" butonu ile AD config'i kaydedin

#### 9.3.2. User/Group Sync

1. IAM Module → Users → "Sync" butonu ile user sync
2. IAM Module → Groups → "Sync" butonu ile group sync

#### 9.3.3. Host Target ve Permissions Yapılandırması

1. IAM Module → Users/Groups → Host Targets ataması
2. IAM Module → Users/Groups → Host Permissions yapılandırması

**Not:** Host target ve host permissions customer kullanıcıları için VM erişim yetkilendirmesi yapar.

#### 9.3.4. Kerberos Keytab (SSO için, Opsiyonel)

1. IAM Module → AD Config → "Keytab Upload" butonu
2. `http.keytab` dosyasını yükleyin
3. Security Settings → SSO ayarlarını yapılandırın

---

### 9.4. Grafana Yapılandırması

#### 9.4.1. Prometheus Datasource Ekleme

1. Grafana UI → Data Sources → Add Data Source → Prometheus
2. URL: `http://prometheus:9090` (internal network)
3. "Save & Test" butonu ile test edin

#### 9.4.2. Dashboard Import (Opsiyonel)

1. Grafana UI → Dashboards → Import
2. Dashboard JSON dosyasını import edin

**Not:** Grafana dashboard'ları VM Performance ve VM Monitoring sayfalarında iframe içinde gösterilir.

---

### 9.5. Monitoring ve Backup Yapılandırması

#### 9.5.1. Log Rotation (Opsiyonel)

1. Logrotate konfigürasyon dosyasını oluşturun:
   - Dosya: `/etc/logrotate.d/datacop-audit`
   - İçerik: Log rotation politikası (daily, retention 30 days)
2. Logrotate servisini test edin:
   ```bash
   sudo logrotate -d /etc/logrotate.d/datacop-audit
   ```

#### 9.5.2. Backup Yapılandırması (Opsiyonel)

1. Backup script'lerini çalıştırılabilir yapın:
   ```bash
   chmod +x /APP/backup/*.sh
   ```
2. Cron job ekleyin (günlük backup için):
   ```bash
   crontab -e
   # Şu satırı ekleyin:
   0 2 * * * /APP/backup/online_backup.sh
   ```

---

## 10. Troubleshooting

### 10.1. SSL Sertifika Hataları

**Problem:** SSL sertifika hatası
**Çözüm:**
- Sertifika geçerliliğini kontrol edin
- Sertifika süresini kontrol edin
- Private key ile sertifika uyumunu kontrol edin (Settings → Security Settings → Certificate Upload sırasında otomatik kontrol edilir)

### 10.2. AD Bağlantı Hataları

**Problem:** AD bağlantısı başarısız
**Çözüm:**
- AD CA sertifikasının varlığını kontrol edin: `ls -la /APP/backend/certs/ad-ca.pem`
- Backend loglarını kontrol edin: `docker logs fastapi-backend | grep -i "ad\|ldap"`
- AD bağlantısını test edin (IAM Module → AD Config → "Test Et")

### 10.3. vCenter Bağlantı Hataları

**Problem:** vCenter bağlantısı başarısız
**Çözüm:**
- vCenter CA sertifikasının varlığını kontrol edin: `ls -la /APP/backend/certs/vcenter-ca.pem`
- Backend loglarını kontrol edin: `docker logs fastapi-backend | grep -i "vcenter"`
- vCenter bağlantısını test edin (vCenter Management sayfasından "Test Et")

### 10.4. Container Başlatma Hataları

**Problem:** Container başlatılamıyor
**Çözüm:**
- Container loglarını kontrol edin: `docker logs <container-name>`
- Container durumunu kontrol edin: `docker ps -a`
- Docker compose loglarını kontrol edin: `docker compose logs`
- Port çakışması kontrol edin: `netstat -tulpn | grep <port>`

### 10.5. Database Bağlantı Hataları

**Problem:** Database bağlantısı başarısız
**Çözüm:**
- Database container'ının çalıştığını kontrol edin: `docker ps | grep postgres`
- Database loglarını kontrol edin: `docker logs postgres-auth-db`
- Database bağlantısını test edin: `docker exec -it postgres-auth-db psql -U postgres -d datacop_db`
- `.env` dosyasındaki şifreleri kontrol edin

### 10.6. Prometheus-vmware Config Sorunu

**Problem:** VM Monitoring metrikleri görüntülenmiyor
**Çözüm:**
- Prometheus-vmware config'in güncel olduğunu kontrol edin (Grafana Integration → "Update Prometheus VMware Config")
- Prometheus-vmware servisinin çalıştığını kontrol edin: `docker ps | grep prometheus-vmware`
- VMware exporter servisinin çalıştığını kontrol edin: `docker ps | grep vmware-exporter`
- vCenter CRUD işlemlerinden sonra config'in güncellendiğini kontrol edin (otomatik background update)

---

## 📝 Özet

### Kurulum Öncesi
1. Pre-check adımlarını tamamlayın
2. Sistem gereksinimlerini kontrol edin
3. Dış bağımlılıkları hazırlayın (vCenter, AD)

### Kurulum
1. Proje dosyalarını yeni sunucuya taşıyın
2. Kurulum scriptini çalıştırın (`./scripts/install.sh`)
3. Docker Compose ile başlatın (`docker compose up -d --build`)

### Post-Kurulum
1. SSL sertifikalarını yükleyin
2. vCenter/AD entegrasyonlarını yapın
3. Grafana yapılandırmasını yapın
4. Monitoring ve backup yapılandırmasını yapın

### Kontrol
1. Container durumlarını kontrol edin
2. Log'ları kontrol edin
3. Sayfa bazlı işlevleri test edin

---

**Son Güncelleme:** 2025-01-15
**Versiyon:** 1.0
**Hazırlayan:** DataCop Enterprise Platform Team

