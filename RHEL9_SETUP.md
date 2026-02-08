# RHEL 9.4 Kurulum Kılavuzu

Bu dokümantasyon, DataCop Enterprise Platform'un RHEL 9.4 üzerinde çalıştırılması için özel talimatlar içerir.

## Önemli Notlar

RHEL 9.4'te Ansible paketi `ansible-core` olarak adlandırılır ve standart `ansible` paketinden farklıdır.

## Sistem Gereksinimleri

- RHEL 9.4
- Python 3.9 veya 3.11
- Docker 24.0+ (veya en güncel sürüm)
- Docker Compose V2 plugin

## RHEL 9.4'te Ansible Kurulumu

### Seçenek 1: EPEL Repository'den (Önerilen)

```bash
# EPEL repository'yi etkinleştir
sudo dnf install epel-release

# ansible-core'u yükle
sudo dnf install ansible-core

# Versiyonu kontrol et
ansible-core --version
```

### Seçenek 2: pip ile

```bash
# Python 3.11 kullanıyorsanız
python3.11 -m pip install ansible-core==2.14.10 ansible-runner==2.3.4
```

## Docker Container İçinde

Docker container'ları kullanıyorsanız, `requirements.txt` dosyası RHEL 9.4 uyumlu sürümleri içerir:

- `ansible-core==2.14.10` (ansible paketi yerine)
- `ansible-runner==2.3.4`

## Requirements.txt Kullanımı

### Container İçinde (Otomatik)

```bash
cd /datacop/docker
docker compose build
```

### Host Sistemde (Manuel)

Eğer backend'i doğrudan RHEL 9.4 host'unda çalıştırıyorsanız:

```bash
cd /datacop/backend
pip install -r requirements.txt
```

## Ansible Core vs Ansible

RHEL 9.4'te:
- ❌ `ansible` paketi yok
- ✅ `ansible-core` paketi var
- ✅ `ansible-runner` pip ile kurulabilir

## Sorun Giderme

### Ansible Import Hatası

Eğer `import ansible` hatası alıyorsanız:

```bash
# ansible-core'un kurulu olduğunu kontrol edin
python3 -c "import ansible; print(ansible.__version__)"

# Eğer hata varsa
pip install ansible-core==2.14.10
```

### ansible-runner Hatası

```bash
# ansible-runner'ı kontrol edin
pip install --upgrade ansible-runner==2.3.4
```

### Python Sürüm Uyumsuzluğu

RHEL 9.4 genellikle Python 3.9 ile gelir. Python 3.11 kullanmak için:

```bash
# Python 3.11'i yükleyin (AppStream repository'den)
sudo dnf install python3.11 python3.11-pip

# Virtual environment oluşturun
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Docker Compose ile Başlatma

```bash
cd /datacop/docker
docker compose up -d --build
```

Container'lar otomatik olarak RHEL 9.4 uyumlu sürümleri kullanacaktır.

## Test

Ansible'ın çalıştığını test edin:

```bash
# Container içinde
docker compose exec fastapi-backend python -c "import ansible; print('Ansible OK')"

# Host'ta
python3 -c "import ansible; print('Ansible OK')"
```

## Ek Notlar

- RHEL 9.4'te `ansible-core` minimal bir pakettir
- Ansible collections ayrı olarak yüklenmelidir (gerekirse)
- `ansible-runner` pip ile kurulabilir ve `ansible-core` ile uyumludur

## Destek

Sorun yaşarsanız:
1. `ansible-core --version` çıktısını kontrol edin
2. Python sürümünü kontrol edin: `python3 --version`
3. Logları kontrol edin: `docker compose logs fastapi-backend`










