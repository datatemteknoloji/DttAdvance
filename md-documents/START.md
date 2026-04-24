# DataCop Enterprise Platform - Başlangıç Kılavuzu

## 10 Adımlık Başlangıç Listesi

### 1. Proje Klasör Yapısını Kontrol Edin
```bash
cd /datacop
ls -la
```
Tüm klasörlerin oluşturulduğunu doğrulayın:
- `backend/` - FastAPI uygulaması
- `frontend/` - React uygulaması
- `docker/` - Docker Compose dosyaları ve konfigürasyonlar
- `docker/docker-compose.yml` - Ana compose dosyası

### 2. Environment Variables Dosyası Oluşturun
```bash
cd /datacop/docker
cat > .env << EOF
ENCRYPTION_KEY=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
SECRET_KEY=$(openssl rand -hex 32)
EOF
```

### 3. Docker ve Docker Compose Versiyonlarını Kontrol Edin
```bash
docker --version  # En güncel versiyon olmalı
docker compose version  # V2 plugin olmalı
```

**ÖNEMLİ**: Tüm `docker compose` komutlarını `/datacop/docker` klasöründen çalıştırın!

### 4. Docker Compose ile Servisleri Başlatın
```bash
cd /datacop/docker
docker compose up -d --build
```

### 5. Servislerin Durumunu Kontrol Edin
```bash
cd /datacop/docker
docker compose ps
```
Tüm servislerin "Up" durumunda olduğunu doğrulayın.

### 6. Database Migration'ları Çalıştırın (Otomatik)
Backend container'ı başlatıldığında otomatik olarak migration'lar çalışır.
Manuel kontrol için:
```bash
cd /datacop/docker
docker compose exec fastapi-backend alembic upgrade head
```

### 7. Default Admin Kullanıcısını Kontrol Edin
Backend container'ı başlatıldığında otomatik olarak oluşturulur.
Manuel kontrol için:
```bash
cd /datacop/docker
docker compose exec fastapi-backend python scripts/init_db.py
```

### 8. Backend API'yi Test Edin
```bash
curl http://localhost:8000/health
# Beklenen: {"status":"healthy"}

curl http://localhost:8000/
# Beklenen: {"message":"DataCop Enterprise Platform API","version":"1.0.0"}
```

### 9. Frontend'i Tarayıcıda Açın
- **Frontend**: http://localhost:3000
- **Backend API**: http://localhost:8000
- **Backend API Docs**: http://localhost:8000/docs
- **Grafana**: http://localhost:3001
- **Nginx** (Opsiyonel - Production için): http://localhost:80

### 10. İlk Giriş Yapın
1. Tarayıcıda http://localhost:3000 veya http://localhost adresine gidin
2. Login sayfasında:
   - **Username**: root
   - **Password**: root123
3. Giriş yaptıktan sonra Admin paneline yönlendirileceksiniz

## Sonraki Adımlar

### vCenter Ekleme
1. Admin panelde "vCenter Yönetimi" sekmesine gidin
2. "Yeni vCenter Ekle" butonuna tıklayın
3. vCenter bilgilerini girin:
   - Environment Name
   - Hostname/IP
   - Port (varsayılan: 443)
   - Username
   - Password
4. "Test Et" butonu ile bağlantıyı test edin

### VM Senkronizasyonu
- Celery Beat otomatik olarak 5 dakikada bir tüm vCenter'lardan VM'leri senkronize eder
- Manuel senkronizasyon için backend API'yi kullanabilirsiniz

### Ansible Script Ekleme
1. Admin panelde "Ansible Scripts" sekmesine gidin
2. "Yeni Script" butonuna tıklayın
3. Playbook içeriğini yazın ve kaydedin
4. Script'i seçip VM'ler üzerinde çalıştırın

### Grafana Dashboard

**ÖNEMLİ:** 
- Anonymous access kapatıldı, bu yüzden Grafana'ya giriş yapmanız gerekiyor
- Giriş bilgileri: **admin** / **admin123**
- Giriş yaptıktan sonra Configuration menüsünü görebilirsiniz
- Logout için sağ üst köşedeki kullanıcı menüsünden "Sign out" seçeneğini kullanın

#### Otomatik Yapılandırma (Önerilen):

1. **Grafana'yı otomatik yapılandırmak için script çalıştırın:**
   ```bash
   cd /datacop/docker
   docker compose exec fastapi-backend python scripts/init_grafana.py
   ```
   
   Bu script otomatik olarak:
   - Prometheus datasource'u oluşturur
   - Node Exporter dashboard'unu import eder

#### Manuel Yapılandırma:

1. **Grafana'da Admin Olarak Giriş Yapın:**
   - Grafana'yı açın: http://localhost:3001
   - **ÖNEMLİ:** Eğer zaten giriş yaptıysanız, **logout yapın** (sağ üst köşedeki kullanıcı menüsünden)
   - Giriş yapın: **admin** / **admin123**
   - Artık "Configuration" menüsünü görebilmelisiniz

2. **Prometheus Datasource Ekleme:**
   - Sol menüden "Configuration" > "Data sources" seçin
   - "Add data source" butonuna tıklayın
   - "Prometheus" seçin
   - URL: `http://prometheus:9090` (Prometheus varsa) veya `http://localhost:9090`
   - "Save & Test" butonuna tıklayın

3. **Node Exporter Dashboard Import:**
   - Sol menüden "+" > "Import" seçin
   - Dashboard ID: `1860` (Grafana.com'dan Node Exporter dashboard)
   - "Load" butonuna tıklayın
   - Prometheus datasource'u seçin
   - "Import" butonuna tıklayın
   - Dashboard UID'inin "node-exporter" olduğundan emin olun

#### Dashboard Kullanımı:

- Admin veya Customer panelde "Grafana" sekmesine gidin
- VM seçin (Power On ve IP adresi olan VM'ler gösterilir)
- Grafana dashboard iframe'de görüntülenecektir

**Not:** Eğer "Dashboard not found" hatası alırsanız, yukarıdaki adımları takip ederek Grafana'yı yapılandırın.

## Sorun Giderme

### Servisler Başlamıyor
```bash
cd /datacop/docker
# Logları kontrol edin
docker compose logs

# Belirli bir servisin loglarını görün
docker compose logs fastapi-backend
docker compose logs react-frontend
```

### Database Bağlantı Hatası
```bash
cd /datacop/docker
# PostgreSQL'in çalıştığını kontrol edin
docker compose ps postgres-auth-db

# Database'e bağlanın
docker compose exec postgres-auth-db psql -U postgres -d datacop_db
```

### Frontend API Bağlantı Hatası
- Frontend'in `REACT_APP_API_URL` environment variable'ını kontrol edin
- Backend'in çalıştığını doğrulayın: `curl http://localhost:8000/health`

### vCenter Bağlantı Hatası
- vCenter hostname/IP'nin erişilebilir olduğundan emin olun
- SSL sertifika hataları için pyVmomi adapter'ı self-signed cert'leri kabul edecek şekilde yapılandırılmıştır

## Production Deployment

Production ortamı için:
1. `.env` dosyasındaki tüm secret'ları değiştirin
2. SSL sertifikaları ekleyin ve nginx'i yapılandırın
3. Database backup stratejisi oluşturun
4. Monitoring ve alerting kurun
5. Resource limitleri ayarlayın (docker-compose.yml'de)

## Destek

Sorunlar için logları kontrol edin ve gerekirse issue açın.

