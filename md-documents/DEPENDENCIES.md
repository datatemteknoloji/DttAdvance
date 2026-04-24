# DataCop - Bağımlılık Yönetimi

Bu dosya, projeyi başka bir sunucuya kurmak için gereken tüm bağımlılıkları listeler.

## Frontend Bağımlılıkları

Tüm frontend bağımlılıkları `frontend/package.json` dosyasında kayıtlıdır.

### Kurulum
```bash
cd frontend
npm install
```

### Paket Listesi
- **React & Core**: react, react-dom, react-router-dom
- **UI Framework**: @mui/material, @mui/icons-material, @emotion/react, @emotion/styled
- **Grafik Kütüphaneleri**: 
  - recharts (Grafana entegrasyonu için)
  - react-plotly.js, plotly.js (VM Monitoring için)
- **Type Definitions**: @types/react, @types/react-dom, @types/plotly.js, @types/react-plotly.js
- **Build Tools**: webpack, webpack-cli, webpack-dev-server, ts-loader, typescript

**Not**: `package-lock.json` dosyası da mevcuttur ve versiyonları sabitler.

## Backend Bağımlılıkları

Tüm backend bağımlılıkları `backend/requirements.txt` dosyasında kayıtlıdır.

### Kurulum
```bash
cd backend
pip install -r requirements.txt
```

### Paket Kategorileri

#### Core Framework
- fastapi==0.104.1
- uvicorn[standard]==0.24.0
- pydantic==2.5.0
- pydantic-settings==2.1.0

#### Database
- sqlalchemy==2.0.23
- alembic==1.12.1
- psycopg2-binary==2.9.9

#### Authentication & Security
- python-jose[cryptography]==3.3.0
- passlib[bcrypt]==1.7.4
- bcrypt==4.1.2
- cryptography==41.0.7

#### VMware Integration
- pyvmomi==8.0.2.0.1

#### Ansible (RHEL 9.4 uyumlu)
- ansible-core==2.14.10
- ansible-runner==2.3.4

#### HTTP & Network
- httpx==0.25.2
- requests==2.31.0
- websockets==12.0

#### LDAP/AD
- ldap3==2.9.1

#### SSH
- paramiko==3.4.0
- scp==0.14.5

#### Export & Data Processing
- python-docx==1.1.0
- openpyxl==3.1.2
- reportlab==4.0.7
- pandas==2.1.3

#### Cache & Queue
- redis==5.0.1
- celery==5.3.4

#### Utilities
- python-dotenv==1.0.0
- structlog==23.2.0
- prometheus-client==0.19.0

**Not**: RHEL 9.4 için özel bir `requirements-rhel9.txt` dosyası da mevcuttur.

## Docker Container Bağımlılıkları

Docker container'ları için bağımlılıklar `docker-compose.yml` dosyasında tanımlıdır.

### Container'lar
- **PostgreSQL**: Resmi PostgreSQL image
- **Redis**: Resmi Redis image
- **Prometheus**: prom/prometheus:latest
- **Grafana**: Resmi Grafana image
- **Backend**: Custom Python 3.11 image
- **Frontend**: Custom Node.js image

## Yeni Paket Ekleme

### Frontend
1. `cd frontend`
2. `npm install <package-name> --save` (veya `--save-dev`)
3. `package.json` otomatik güncellenir
4. `package-lock.json` otomatik güncellenir

### Backend
1. `cd backend`
2. `pip install <package-name>`
3. `pip freeze > requirements.txt` (manuel güncelleme gerekebilir)

## Versiyon Kontrolü

- **Frontend**: `package-lock.json` dosyası tüm versiyonları sabitler
- **Backend**: `requirements.txt` dosyası versiyonları belirtir (== kullanılır)

## Notlar

- Tüm bağımlılıklar kaynak kontrolünde (git) tutulmaktadır
- `node_modules` ve Python virtual environment klasörleri `.gitignore`'da olduğu için commit edilmez
- Yeni bir sunucuda kurulum yaparken sadece `package.json` ve `requirements.txt` dosyaları yeterlidir
- `npm install` ve `pip install -r requirements.txt` komutları tüm bağımlılıkları otomatik indirir

