# DataCop Enterprise Platform - Kurulum Kılavuzu

Bu kılavuz, yeni bir sunucuda DataCop Enterprise Platform'un kurulumunu adım adım açıklar.

## Ön Gereksinimler

- Docker ve Docker Compose yüklü olmalı
- En az 4GB RAM
- En az 50GB disk alanı
- Root veya sudo yetkisi
- Port 80, 443, 3000, 8000, 5432-5434, 6379, 9090, 9091, 9272 açık olmalı

## Kurulum Adımları

### 1. Proje Dosyalarını Çıkartma

```bash
# Docker dosyalarının bulunduğu dizine gidin (örn: /app)
cd /app

# Tar dosyasını çıkartın
tar -xzf datacop-enterprise-platform.tar.gz

# Proje dizinine gidin
cd datacop-enterprise-platform
```

### 2. Kurulum Script'ini Çalıştırma (Önerilen)

```bash
# Kurulum script'ini çalıştırın
chmod +x scripts/install.sh
./scripts/install.sh
```

Script sırasında şu bilgileri gireceksiniz:
- **Application base directory**: Proje dosyalarının bulunduğu dizin (varsayılan: mevcut dizin)
- **Application name**: Uygulama adı (örn: "DataCop Enterprise Platform")
- **Domain (FQDN)**: Tam domain adı (örn: "datacop.example.com") veya IP adresi
- **Root user password**: Root kullanıcı şifresi

Script otomatik olarak:
- Güvenli şifreler ve key'ler oluşturur
- `.env` dosyasını oluşturur
- Gerekli dizinleri oluşturur
- Syslog/rsyslog yapılandırmasını yapar

**Alternatif: Manuel Kurulum**

Eğer kurulum script'ini kullanmak istemiyorsanız:

1. `.env.example` dosyasını `.env` olarak kopyalayın:
   ```bash
   cp .env.example .env
   ```

2. `.env` dosyasını düzenleyin ve tüm `CHANGE_ME_*` değerlerini doldurun (`.env.example` dosyasındaki yorumlara bakın)

3. Docker Compose ile başlatın:
   ```bash
   docker compose up -d --build --scale nginx=0
   ```

### 3. Container'ları Başlatma (Nginx Olmadan)

**ÖNEMLİ:** İlk kurulumda Nginx başlatılmaz çünkü SSL sertifikaları henüz yoktur.

```bash
# Nginx olmadan container'ları başlatın
docker compose up -d --build --scale nginx=0
```

Bu komut şu container'ları başlatır:
- PostgreSQL (3 instance: auth, grafana, grafana-vmware)
- Redis
- FastAPI Backend
- React Frontend
- Celery Worker
- Celery Beat
- Ansible Worker
- Prometheus
- Grafana
- Prometheus VMware
- Grafana VMware
- Node Exporter
- VMware Exporter

**Nginx başlatılmaz** çünkü SSL sertifikaları henüz yoktur.

### 4. HTTP Üzerinden Erişim

Container'lar başladıktan sonra (yaklaşık 2-3 dakika), uygulamaya HTTP üzerinden erişebilirsiniz:

- **Frontend**: `http://SUNUCU-IP:3000` veya `http://DOMAIN:3000`
- **Backend API**: `http://SUNUCU-IP:8000` veya `http://DOMAIN:8000`

**Örnek:**
```bash
# IP ile erişim
http://192.168.1.64:3000

# Domain ile erişim (DNS yapılandırılmışsa)
http://datacop.example.com:3000
```

### 5. İlk Giriş

1. Tarayıcınızda `http://SUNUCU-IP:3000` adresine gidin
2. Login sayfasında:
   - **Username**: `root`
   - **Password**: Kurulum script'inde belirlediğiniz root şifresi

### 6. Sertifika Yönetimi

#### 6.1. AD CA Sertifikası Yükleme

1. Login olduktan sonra **Settings** → **Security Settings** sayfasına gidin
2. **AD CA Certificate** bölümünde **Upload** butonuna tıklayın
3. AD admin'den aldığınız CA sertifikasını yükleyin

#### 6.2. Nginx SSL Sertifikası Oluşturma

1. **Settings** → **General** sayfasına gidin
2. **Nginx SSL Certificates** bölümünde:

   **Seçenek A: CSR Oluşturma (Önerilen - Production)**
   - **Generate CSR** butonuna tıklayın
   - Domain bilgilerini girin
   - CSR dosyasını indirin
   - CSR'ı AD admin'e gönderin ve imzalatın
   - İmzalanmış sertifikayı **Upload Certificate** ile yükleyin

   **Seçenek B: Self-Signed Certificate (Test/Development)**
   - **Generate Self-Signed Certificate** butonuna tıklayın
   - Domain bilgilerini girin
   - Self-signed sertifika otomatik oluşturulur

### 7. Nginx'i Başlatma

Sertifikalar yüklendikten sonra Nginx'i başlatın:

```bash
docker compose up -d nginx
```

Nginx başladıktan sonra (yaklaşık 10-20 saniye), uygulamaya HTTPS üzerinden erişebilirsiniz.

### 8. HTTPS Üzerinden Erişim

- **HTTPS**: `https://SUNUCU-IP` veya `https://DOMAIN`

**Örnek:**
```bash
# IP ile erişim
https://192.168.1.64

# Domain ile erişim (DNS yapılandırılmışsa)
https://datacop.example.com
```

**NOT:** HTTP (port 80) üzerinden gelen tüm istekler otomatik olarak HTTPS'e yönlendirilir.

## Kurulum Sonrası Kontroller

### Container Durumunu Kontrol Etme

```bash
# Tüm container'ların durumunu kontrol edin
docker compose ps

# Nginx loglarını kontrol edin
docker compose logs nginx

# Backend loglarını kontrol edin
docker compose logs fastapi-backend
```

### Sertifika Durumunu Kontrol Etme

1. **Settings** → **General** sayfasına gidin
2. **Nginx SSL Certificates** bölümünde sertifika durumunu kontrol edin
3. **AD CA Certificate** bölümünde AD sertifikası durumunu kontrol edin

## Sorun Giderme

### Nginx Başlamıyor

**Sorun:** Nginx container'ı `restarting` durumunda kalıyor.

**Çözüm:**
1. Nginx loglarını kontrol edin: `docker compose logs nginx`
2. SSL sertifikalarının doğru yüklendiğini kontrol edin:
   ```bash
   ls -la docker/nginx/ssl/
   # Şu dosyalar olmalı: cert.pem, key.pem
   ```
3. Sertifikalar eksikse, UI'dan tekrar yükleyin
4. Nginx'i yeniden başlatın: `docker compose restart nginx`

### HTTP Erişim Çalışmıyor

**Sorun:** `http://SUNUCU-IP:3000` adresine erişilemiyor.

**Çözüm:**
1. Container'ların çalıştığını kontrol edin: `docker compose ps`
2. Firewall kurallarını kontrol edin:
   ```bash
   # Port 3000'in açık olduğunu kontrol edin
   sudo firewall-cmd --list-ports
   # veya
   sudo ufw status
   ```
3. Port 3000'i açın (gerekirse):
   ```bash
   sudo firewall-cmd --add-port=3000/tcp --permanent
   sudo firewall-cmd --reload
   ```

### Backend Başlamıyor

**Sorun:** Backend container'ı `restarting` durumunda kalıyor.

**Çözüm:**
1. Backend loglarını kontrol edin: `docker compose logs fastapi-backend`
2. Database bağlantısını kontrol edin:
   ```bash
   docker compose exec postgres-auth-db psql -U postgres -d datacop_db -c "SELECT 1;"
   ```
3. Migration'ların tamamlandığını kontrol edin:
   ```bash
   docker compose logs fastapi-backend | grep "Running upgrade"
   ```

## Güvenlik Notları

1. **Production ortamında** mutlaka AD CA'dan imzalanmış sertifika kullanın
2. **Self-signed sertifikalar** sadece test/development için kullanılmalıdır
3. **Root şifresini** güçlü bir şifre ile değiştirin
4. **Firewall kurallarını** yapılandırın (sadece gerekli portları açın)
5. **Regular backup** alın (Settings → Backup bölümünden)

## Destek

Sorun yaşarsanız:
1. Log dosyalarını kontrol edin: `docker compose logs`
2. Container durumunu kontrol edin: `docker compose ps`
3. Sertifika durumunu UI'dan kontrol edin

## Ek Bilgiler

- **Backend API Docs**: `http://SUNUCU-IP:8000/docs` (HTTP erişim)
- **Grafana**: `https://SUNUCU-IP/grafana` (HTTPS erişim, Nginx başladıktan sonra)
- **Grafana VMware**: `https://SUNUCU-IP/grafana-vmware` (HTTPS erişim, Nginx başladıktan sonra)

