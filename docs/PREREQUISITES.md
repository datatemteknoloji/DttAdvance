# DataCop Enterprise Platform - Ön Gereksinimler (Prerequisites)

Bu dokümantasyon, DataCop Enterprise Platform'un offline veya online kurulumu için hedef sunucuda kurulu olması gereken tüm yazılımları ve sistem gereksinimlerini kapsamlı bir şekilde listeler.

## 📋 İçindekiler

1. [Sistem Gereksinimleri](#1-sistem-gereksinimleri)
2. [Zorunlu Yazılımlar](#2-zorunlu-yazılımlar)
3. [Opsiyonel ama Önerilen Yazılımlar](#3-opsiyonel-ama-önerilen-yazılımlar)
4. [Sistem Servisleri](#4-sistem-servisleri)
5. [Ağ Gereksinimleri](#5-ağ-gereksinimleri)
6. [Kurulum Kontrol Script'i](#6-kurulum-kontrol-scripti)

---

## 1. Sistem Gereksinimleri

### 1.1. İşletim Sistemi

| Kriter | Minimum | Önerilen | Kontrol Komutu |
|--------|---------|----------|----------------|
| **OS** | RHEL 9.4 veya uyumlu Linux dağıtımı | RHEL 9.4+ | `cat /etc/os-release` |
| **Mimari** | x86_64 (64-bit) | x86_64 | `uname -m` |
| **Kernel** | Güncel ve Docker ile uyumlu | Güncel | `uname -r` |

**Desteklenen Dağıtımlar:**
- RHEL 9.4+
- CentOS Stream 9
- Rocky Linux 9
- AlmaLinux 9
- Oracle Linux 9

### 1.2. Donanım Gereksinimleri

| Kriter | Minimum | Önerilen | Kontrol Komutu |
|--------|---------|----------|----------------|
| **CPU** | 4 core | 8 core+ | `nproc` veya `lscpu` |
| **RAM** | 8GB | 16GB+ | `free -h` |
| **Disk Alanı** | 20GB boş | 50GB+ boş | `df -h` |
| **Network** | 1 Gbps (internal) | 1 Gbps+ (internal) | `ethtool <interface>` |

**Not:** Disk alanı gereksinimleri:
- **Online Installation**: ~20GB (kod + container images)
- **Offline Installation**: ~50GB (kod + container images + offline dependencies)

---

## 2. Zorunlu Yazılımlar

### 2.1. Docker ve Docker Compose

| Yazılım | Minimum Versiyon | Önerilen | Kontrol Komutu |
|---------|-----------------|----------|----------------|
| **Docker Engine** | 24.0+ | En güncel | `docker --version` |
| **Docker Compose** | V2 plugin | En güncel | `docker compose version` |
| **containerd** | Docker ile birlikte gelir | - | `containerd --version` |

**Kurulum (RHEL 9.4):**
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

**Kontrol:**
```bash
# Docker servisi aktif mi?
sudo systemctl status docker

# Docker daemon erişilebilir mi?
docker info

# Docker Compose çalışıyor mu?
docker compose version
```

### 2.2. Bash

| Yazılım | Minimum Versiyon | Kontrol Komutu |
|---------|-----------------|----------------|
| **Bash** | 4.0+ | `bash --version` |

**Not:** Genelde tüm Linux dağıtımlarında varsayılan olarak kuruludur.

### 2.3. OpenSSL

| Yazılım | Minimum Versiyon | Kontrol Komutu |
|---------|-----------------|----------------|
| **OpenSSL** | 1.1.1+ | `openssl version` |

**Kullanım Alanları:**
- Şifre/key generation (`install.sh` script'inde)
- SSL sertifika oluşturma (self-signed certificate)
- CSR oluşturma

**Not:** Genelde tüm Linux dağıtımlarında varsayılan olarak kuruludur.

### 2.4. Sudo

| Yazılım | Durum | Kontrol Komutu |
|---------|-------|----------------|
| **Sudo** | Kurulu ve yapılandırılmış | `sudo -v` |

**Kullanım Alanları:**
- Syslog/rsyslog yapılandırması (`/etc/rsyslog.d/` dizinine yazma)
- `/var/log` altında dizin oluşturma
- Firewall kuralları ekleme

**Not:** Genelde tüm Linux dağıtımlarında varsayılan olarak kuruludur.

### 2.5. rsyslog

| Yazılım | Durum | Kontrol Komutu |
|---------|-------|----------------|
| **rsyslog** | Kurulu ve çalışıyor | `systemctl status rsyslog` |

**Kullanım Alanları:**
- Audit loglar için Unix socket (`/dev/log`) üzerinden log gönderimi
- `/var/log/$app_name/audit.log` dosyasına yazma

**Kurulum (RHEL 9.4):**
```bash
# rsyslog genelde varsayılan olarak kuruludur
# Eğer yoksa:
sudo dnf install rsyslog -y

# Servisi başlat ve otomatik başlatmayı etkinleştir
sudo systemctl start rsyslog
sudo systemctl enable rsyslog
```

**Kontrol:**
```bash
# rsyslog servisi aktif mi?
sudo systemctl status rsyslog

# Unix socket var mı?
ls -la /dev/log
```

### 2.6. systemd

| Yazılım | Durum | Kontrol Komutu |
|---------|-------|----------------|
| **systemd** | Aktif | `systemctl --version` |

**Kullanım Alanları:**
- Docker servisi yönetimi
- rsyslog servisi yönetimi
- Container'ların otomatik başlatılması (`restart: unless-stopped`)

**Not:** Modern Linux dağıtımlarında varsayılan init system'dir.

---

## 3. Opsiyonel ama Önerilen Yazılımlar

### 3.1. Python 3

| Yazılım | Minimum Versiyon | Önerilen | Kontrol Komutu |
|---------|-----------------|----------|----------------|
| **Python 3** | 3.9+ | 3.11+ | `python3 --version` |

**Kullanım Alanları:**
- `ENCRYPTION_KEY` generation (Fernet key için `cryptography.fernet.Fernet`)
- `ENCRYPTED_ROOT_PASSWORD` encryption (install.sh script'inde)

**Not:** Python yoksa script fallback yapar (openssl ile ENCRYPTION_KEY üretir), ancak `cryptography.fernet.Fernet` tercih edilir.

**Kurulum (RHEL 9.4):**
```bash
# Python 3 genelde varsayılan olarak kuruludur
# Eğer yoksa:
sudo dnf install python3 -y

# Python versiyonunu kontrol et
python3 --version
```

### 3.2. Python cryptography Paketi

| Yazılım | Durum | Kontrol Komutu |
|---------|-------|----------------|
| **python3-cryptography** | Kurulu | `python3 -c "import cryptography; print(cryptography.__version__)"` |

**Kullanım Alanları:**
- Fernet key generation (`cryptography.fernet.Fernet.generate_key()`)
- Password encryption (Fernet encryption)

**Kurulum (RHEL 9.4):**
```bash
# Python cryptography paketi kur
sudo dnf install python3-cryptography -y

# veya pip ile:
pip3 install cryptography
```

**Not:** Python yoksa veya cryptography paketi yoksa, script openssl ile fallback yapar.

### 3.3. curl veya wget

| Yazılım | Durum | Kontrol Komutu |
|---------|-------|----------------|
| **curl** | Kurulu | `curl --version` |
| **wget** | Kurulu | `wget --version` |

**Kullanım Alanları:**
- Health check (`curl http://localhost:8000/health`)
- Binary download (offline installation için, development ortamında)

**Kurulum (RHEL 9.4):**
```bash
# curl genelde varsayılan olarak kuruludur
# Eğer yoksa:
sudo dnf install curl -y

# wget genelde varsayılan olarak kuruludur
# Eğer yoksa:
sudo dnf install wget -y
```

---

## 4. Sistem Servisleri

### 4.1. Docker Servisi

| Servis | Durum | Kontrol Komutu |
|--------|-------|----------------|
| **docker** | Aktif ve çalışıyor | `sudo systemctl status docker` |

**Kontrol:**
```bash
# Docker servisi aktif mi?
sudo systemctl status docker

# Docker daemon erişilebilir mi?
docker info

# Docker Compose çalışıyor mu?
docker compose version
```

### 4.2. rsyslog Servisi

| Servis | Durum | Kontrol Komutu |
|--------|-------|----------------|
| **rsyslog** | Aktif ve çalışıyor | `sudo systemctl status rsyslog` |

**Kontrol:**
```bash
# rsyslog servisi aktif mi?
sudo systemctl status rsyslog

# Unix socket var mı?
ls -la /dev/log
```

### 4.3. Firewall (Opsiyonel)

| Servis | Durum | Açıklama |
|--------|-------|----------|
| **firewalld** | Aktif/Pasif | Kurum politikasına göre (port kuralları tanımlanmalı) |

**Port Kuralları (Gerekirse):**
```bash
# Gerekli portları aç
sudo firewall-cmd --permanent --add-port=8000/tcp  # Backend API
sudo firewall-cmd --permanent --add-port=3000/tcp  # Frontend (dev)
sudo firewall-cmd --permanent --add-port=3001/tcp  # Grafana
sudo firewall-cmd --permanent --add-port=5432/tcp  # PostgreSQL (Auth DB)
sudo firewall-cmd --permanent --add-port=5433/tcp  # PostgreSQL (Grafana DB)
sudo firewall-cmd --permanent --add-port=5434/tcp  # PostgreSQL (Grafana VMware DB)
sudo firewall-cmd --permanent --add-port=6379/tcp  # Redis
sudo firewall-cmd --permanent --add-port=80/tcp   # Nginx HTTP
sudo firewall-cmd --permanent --add-port=443/tcp   # Nginx HTTPS
sudo firewall-cmd --permanent --add-port=9090/tcp  # Prometheus (opsiyonel)
sudo firewall-cmd --permanent --add-port=9091/tcp  # Prometheus VMware (opsiyonel)
sudo firewall-cmd --reload
```

---

## 5. Ağ Gereksinimleri

### 5.1. Port Gereksinimleri

| Port | Servis | Açıklama |
|------|--------|----------|
| **8000** | Backend API | FastAPI backend |
| **3000** | Frontend (dev) | React frontend (development) |
| **3001** | Grafana | Grafana Node Exporter |
| **5432** | PostgreSQL | Auth/App database |
| **5433** | PostgreSQL | Grafana database |
| **5434** | PostgreSQL | Grafana VMware database |
| **6379** | Redis | Redis cache/queue |
| **80** | Nginx | HTTP (production) |
| **443** | Nginx | HTTPS (production) |
| **9090** | Prometheus | Prometheus (opsiyonel) |
| **9091** | Prometheus VMware | Prometheus VMware (opsiyonel) |
| **9272** | Node Exporter | Node Exporter metrics (opsiyonel) |

**Kontrol:**
```bash
# Portlar kullanımda mı?
sudo netstat -tulpn | grep -E '80|443|8000|3000|5432|5433|5434|6379|9090|9091|9272'

# veya
sudo ss -tulpn | grep -E '80|443|8000|3000|5432|5433|5434|6379|9090|9091|9272'
```

### 5.2. DNS Çözümleme

| Kriter | Durum | Kontrol Komutu |
|--------|-------|----------------|
| **FQDN Çözümleme** | Çalışıyor | `hostname -f` |
| **vCenter Erişimi** (varsa) | Network erişimi var | `ping <vcenter-hostname>` veya `telnet <vcenter-hostname> 443` |
| **AD Erişimi** (varsa) | Network erişimi var | `ping <ad-server>` veya `telnet <ad-server> 389` / `636` |

---

## 6. Kurulum Kontrol Script'i

Aşağıdaki script ile tüm ön gereksinimleri kontrol edebilirsiniz:

```bash
#!/bin/bash
# check_prerequisites.sh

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
if command -v rsyslogd >/dev/null 2>&1 || systemctl list-unit-files | grep -q rsyslog; then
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
```

**Kullanım:**
```bash
chmod +x check_prerequisites.sh
./check_prerequisites.sh
```

---

## Özet

### Zorunlu Gereksinimler

1. **Docker 24.0+** - Container runtime
2. **Docker Compose V2** - Container orchestration
3. **Bash 4.0+** - Script execution
4. **OpenSSL 1.1.1+** - Şifre/key generation
5. **Sudo** - Syslog yapılandırması için
6. **rsyslog** - Audit loglar için
7. **systemd** - Servis yönetimi

### Opsiyonel ama Önerilen

1. **Python 3.9+** (3.11+ önerilir) - ENCRYPTION_KEY generation için
2. **python3-cryptography** - Fernet key generation için
3. **curl/wget** - Health check ve binary download için

### Sistem Gereksinimleri

- **OS**: RHEL 9.4 veya uyumlu Linux dağıtımı (x86_64)
- **CPU**: Minimum 4 core (8 core+ önerilir)
- **RAM**: Minimum 8GB (16GB+ önerilir)
- **Disk**: Minimum 20GB boş (50GB+ önerilir, offline installation için)

### Notlar

- **Python 3.9+**: Kullanıcının belirttiği Python 3.9+ gereksinimi doğrudur, ancak **zorunlu değildir**. Script Python yoksa openssl ile fallback yapar.
- **Container İçi Bağımlılıklar**: Python 3.11 (backend), Node.js 20 (frontend), PostgreSQL 15, Redis 7 gibi bağımlılıklar Docker container'ları içinde otomatik olarak gelir, host sistemde kurulu olması gerekmez.

