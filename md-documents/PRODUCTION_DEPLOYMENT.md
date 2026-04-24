# Production Deployment Checklist

Bu dokümantasyon, DataCop uygulamasının production ortamına geçişi için gerekli tüm adımları içerir.

## 📋 İçindekiler

1. [SSL/TLS Sertifikaları](#1-ssltls-sertifikaları)
2. [Güvenlik Yapılandırmaları](#2-güvenlik-yapılandırmaları)
3. [Ortam Değişkenleri](#3-ortam-değişkenleri)
4. [Veritabanı Yedekleme](#4-veritabanı-yedekleme)
5. [İzleme ve Loglama](#5-izleme-ve-loglama)
6. [Performans Optimizasyonları](#6-performans-optimizasyonları)
7. [Ağ Yapılandırması](#7-ağ-yapılandırması)
8. [AD ve vCenter Sertifikaları](#8-ad-ve-vcenter-sertifikaları)
9. [Pre-Deployment Checklist](#9-pre-deployment-checklist)
10. [Post-Deployment Validation](#10-post-deployment-validation)
11. [Troubleshooting](#11-troubleshooting)
12. [Destek](#12-destek)

---

## 1. SSL/TLS Sertifikaları

### 1.1 Nginx SSL Sertifikaları

**Mevcut Durum:**
- Development'ta self-signed sertifikalar kullanılıyor (`/datacop/docker/nginx/ssl/`)
- Production'da Let's Encrypt veya kurumsal CA sertifikaları kullanılmalı

**Yapılacaklar:**

#### Seçenek A: Let's Encrypt (Önerilen - Ücretsiz)
```bash
# Certbot kurulumu
sudo yum install certbot python3-certbot-nginx -y

# Sertifika oluşturma (domain adınızı değiştirin)
sudo certbot certonly --standalone -d datacop.yourdomain.com

# Sertifikaları Nginx dizinine kopyala
sudo cp /etc/letsencrypt/live/datacop.yourdomain.com/fullchain.pem /datacop/docker/nginx/ssl/cert.pem
sudo cp /etc/letsencrypt/live/datacop.yourdomain.com/privkey.pem /datacop/docker/nginx/ssl/key.pem
sudo chmod 644 /datacop/docker/nginx/ssl/cert.pem
sudo chmod 600 /datacop/docker/nginx/ssl/key.pem

# Otomatik yenileme için cron job ekle
sudo crontab -e
# Şu satırı ekleyin:
0 0 * * * certbot renew --quiet && cp /etc/letsencrypt/live/datacop.yourdomain.com/fullchain.pem /datacop/docker/nginx/ssl/cert.pem && cp /etc/letsencrypt/live/datacop.yourdomain.com/privkey.pem /datacop/docker/nginx/ssl/key.pem && docker restart nginx
```

#### Seçenek B: Kurumsal CA Sertifikaları
```bash
# Kurumsal CA'dan aldığınız sertifikaları kopyalayın
sudo cp /path/to/your/certificate.pem /datacop/docker/nginx/ssl/cert.pem
sudo cp /path/to/your/private-key.pem /datacop/docker/nginx/ssl/key.pem
sudo chmod 644 /datacop/docker/nginx/ssl/cert.pem
sudo chmod 600 /datacop/docker/nginx/ssl/key.pem
```

**Önemli Notlar:**
- Sertifikaların geçerlilik süresini düzenli kontrol edin
- Let's Encrypt sertifikaları 90 günde bir yenilenmelidir
- Private key dosyasının izinleri `600` olmalıdır

---

## 2. Güvenlik Yapılandırmaları

### 2.1 Firewall Yapılandırması

**ÖNEMLİ:** Production sunucuda firewall kapalı kalacak çünkü kurumun kendi firewall mekanizması mevcut. Ancak aşağıdaki kontrolleri yapın:

- [ ] Kurum firewall'unda gerekli portların açık olduğunu doğrulayın:
  - `80` (HTTP - HTTPS'e yönlendirme için)
  - `443` (HTTPS)
  - `8000` (Backend API - sadece internal network)
  - `3000` (Frontend - sadece internal network)
  - `5432` (PostgreSQL - sadece internal network)
  - `6379` (Redis - sadece internal network)

### 2.2 Nginx Güvenlik Başlıkları

`/datacop/docker/nginx/nginx.conf` dosyasında aşağıdaki başlıklar zaten mevcut:
- `Strict-Transport-Security`
- `X-Frame-Options`
- `X-Content-Type-Options`
- `X-XSS-Protection`

**Kontrol:**
- [ ] Tüm güvenlik başlıklarının aktif olduğunu doğrulayın
- [ ] `Strict-Transport-Security` max-age değerini production için uygun şekilde ayarlayın (örn: `31536000` = 1 yıl)

### 2.3 Ortam Değişkenleri Güvenliği

- [ ] `SECRET_KEY` değerini güçlü, rastgele bir değerle değiştirin
- [ ] `ENCRYPTION_KEY` değerini güçlü, rastgele bir değerle değiştirin
- [ ] Tüm şifrelerin güçlü olduğundan emin olun (min. 16 karakter, karmaşık)
- [ ] `.env` dosyasının izinlerini `600` yapın: `chmod 600 .env`

### 2.4 Database Güvenliği

- [ ] PostgreSQL şifrelerini güçlü değerlerle değiştirin
- [ ] Database bağlantılarının sadece internal network'ten erişilebilir olduğundan emin olun
- [ ] Redis şifresini ayarlayın (şu anda şifresiz)

---

## 3. Ortam Değişkenleri

### 3.1 Backend Ortam Değişkenleri

`docker-compose.yml` dosyasında kontrol edilmesi gereken değişkenler:

```yaml
environment:
  SECRET_KEY: your-secret-key-change-in-production  # ⚠️ DEĞİŞTİRİN
  ENCRYPTION_KEY: ${ENCRYPTION_KEY:-}  # ⚠️ AYARLAYIN
  GRAFANA_EXTERNAL_URL: https://your-domain.com/grafana  # ⚠️ GÜNCELLEYİN
  GRAFANA_VMWARE_EXTERNAL_URL: https://your-domain.com/grafana-vmware  # ⚠️ GÜNCELLEYİN
```

**Yapılacaklar:**
- [ ] `SECRET_KEY` için güçlü bir değer oluşturun
- [ ] `ENCRYPTION_KEY` için güçlü bir değer oluşturun
- [ ] Grafana URL'lerini production domain'inize göre güncelleyin
- [ ] Tüm şifreleri güçlü değerlerle değiştirin

### 3.2 Frontend Ortam Değişkenleri

`docker-compose.yml` dosyasında:
```yaml
environment:
  REACT_APP_API_URL: https://your-domain.com/api/v1  # ⚠️ GÜNCELLEYİN
```

**Yapılacaklar:**
- [ ] `REACT_APP_API_URL` değerini production domain'inize göre güncelleyin

### 3.3 Grafana Ortam Değişkenleri

`docker-compose.yml` dosyasında Grafana servisleri için:
```yaml
GF_SERVER_ROOT_URL: "https://your-domain.com/grafana"  # ⚠️ GÜNCELLEYİN
```

**Yapılacaklar:**
- [ ] Grafana root URL'lerini production domain'inize göre güncelleyin

---

## 4. Veritabanı Yedekleme

### 4.1 Otomatik Yedekleme Scripti

Production'da düzenli yedekleme yapılmalıdır. Örnek script:

```bash
#!/bin/bash
# /datacop/scripts/backup.sh

BACKUP_DIR="/datacop/backup"
DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="$BACKUP_DIR/backup_$DATE.tar.gz"

# Backup dizinini oluştur
mkdir -p $BACKUP_DIR

# Backup al (volumes hariç)
tar -czf $BACKUP_FILE \
  --exclude='node_modules' \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='.git' \
  --exclude='docker/nginx/ssl' \
  --exclude='backend/certs' \
  --exclude='*.log' \
  --exclude='backup' \
  -C /datacop .

# Eski yedekleri temizle (30 günden eski)
find $BACKUP_DIR -name "backup_*.tar.gz" -mtime +30 -delete

echo "Backup completed: $BACKUP_FILE"
```

**Yapılacaklar:**
- [ ] Backup scriptini oluşturun
- [ ] Cron job ekleyin (günlük yedekleme için)
- [ ] Yedekleme dosyalarının güvenli bir yere kopyalandığından emin olun
- [ ] Yedekleme dosyalarının şifrelendiğinden emin olun (hassas veriler için)

### 4.2 Database Dump

PostgreSQL veritabanlarını ayrı ayrı yedeklemek için:

```bash
# Auth DB
docker exec postgres-auth-db pg_dump -U postgres datacop_db > /datacop/backup/auth_db_$(date +%Y%m%d).sql

# Grafana DB
docker exec postgres-grafana-db pg_dump -U grafana grafana_db > /datacop/backup/grafana_db_$(date +%Y%m%d).sql

# Grafana VMware DB
docker exec postgres-grafana-vmware-db pg_dump -U grafana_vmware grafana_vmware_db > /datacop/backup/grafana_vmware_db_$(date +%Y%m%d).sql
```

---

## 5. İzleme ve Loglama

### 5.1 Log Yönetimi

#### 5.1.1 Log Rotation Yapılandırması

**ÖNEMLİ:** Audit log dosyaları için logrotate konfigürasyonu kurulmalıdır.

**Log Dosyası Konumu:**
- Audit log: `/var/log/<app-name>/audit.log` (dinamik path, APP_NAME'e göre)
- Security log: `/var/log/<app-name>/security.log` (varsa)
- Örnek: `/var/log/datacop-enterprise-platform/audit.log`

**Logrotate Konfigürasyonu:**

1. Logrotate konfigürasyon dosyasını oluşturun:
```bash
sudo cp /datacop/docker/logrotate/datacop-audit /etc/logrotate.d/datacop-audit
sudo chmod 644 /etc/logrotate.d/datacop-audit
```

2. Konfigürasyonu test edin:
```bash
sudo logrotate -d /etc/logrotate.d/datacop-audit
```

3. Manuel rotate testi (opsiyonel):
```bash
sudo logrotate -f /etc/logrotate.d/datacop-audit
```

**Logrotate Politikası:**
- **Rotate Frequency:** Daily (günlük)
- **Retention:** 30 gün (30 rotated file saklanır)
- **Compression:** Evet (gzip ile sıkıştırılır)
- **Delay Compression:** Evet (bir gün sonra sıkıştırılır)
- **Date Extension:** Evet (tarih uzantısı eklenir: `audit.log-20260114.gz`)
- **File Permissions:** 0640 (root:root)
- **Post-rotate:** rsyslog servisi HUP sinyali ile yeniden yüklenir

**Örnek Rotated Dosyalar:**
```
/var/log/datacop-enterprise-platform/
├── audit.log                    # Aktif log dosyası
├── audit.log-20260113.gz       # 1 gün önceki (sıkıştırılmış)
├── audit.log-20260112.gz       # 2 gün önceki (sıkıştırılmış)
└── ...
```

**Notlar:**
- Logrotate her gün otomatik çalışır (cron job: `/etc/cron.daily/logrotate`)
- 30 günden eski log dosyaları otomatik silinir
- Log dosyası yoksa hata vermez (`missingok`)
- Boş log dosyası rotate edilmez (`notifempty`)
- rsyslog servisi rotate sonrası yeniden yüklenir (yeni log dosyasına yazmaya devam eder)

**Kontrol:**
- [x] Log rotation yapılandırması hazır (`/datacop/docker/logrotate/datacop-audit`)
- [ ] Logrotate konfigürasyonu kuruldu (`/etc/logrotate.d/datacop-audit`)
- [ ] Logrotate test edildi
- [ ] Log dosyalarının maksimum boyutunu belirleyin (opsiyonel: `size` parametresi eklenebilir)
- [ ] Eski log dosyalarının otomatik temizlendiğini doğrulayın (30 gün sonra)
- [ ] Kritik hatalar için alerting mekanizması kurun

### 5.2 Monitoring

- [ ] Prometheus metriklerinin düzenli toplandığını doğrulayın
- [ ] Grafana dashboard'larının çalıştığını kontrol edin
- [ ] Disk kullanımını izleyin
- [ ] Memory ve CPU kullanımını izleyin
- [ ] Database bağlantı sayısını izleyin

### 5.3 Alerting

- [ ] Kritik hatalar için email/SMS alerting kurun
- [ ] Disk doluluk uyarıları ayarlayın
- [ ] Service down uyarıları ayarlayın
- [ ] Database bağlantı hatası uyarıları ayarlayın

---

## 6. Performans Optimizasyonları

### 6.1 Database Optimizasyonları

- [ ] PostgreSQL connection pool ayarlarını optimize edin
- [ ] Gerekli index'leri oluşturun
- [ ] Query performansını analiz edin
- [ ] VACUUM ve ANALYZE işlemlerini düzenli çalıştırın

### 6.2 Frontend Optimizasyonları

- [ ] Production build için optimizasyonları aktif edin
- [ ] CDN kullanımını değerlendirin
- [ ] Asset compression'ı aktif edin
- [ ] Browser caching stratejisi uygulayın

### 6.3 Backend Optimizasyonları

- [ ] Celery worker sayısını optimize edin
- [ ] Redis cache stratejisini optimize edin
- [ ] API response time'ları izleyin
- [ ] Database query'lerini optimize edin

---

## 7. Ağ Yapılandırması

### 7.1 DNS Yapılandırması

- [ ] Production domain için DNS kayıtları oluşturun
- [ ] A record veya CNAME kaydı ekleyin
- [ ] DNS propagation'ı kontrol edin

### 7.2 Load Balancer (Opsiyonel)

Eğer birden fazla instance çalıştırıyorsanız:
- [ ] Load balancer yapılandırması yapın
- [ ] Health check endpoint'lerini ayarlayın
- [ ] Session stickiness ayarlarını yapın

### 7.3 Network Security

- [ ] Internal network'teki servislerin dışarıdan erişilemediğinden emin olun
- [ ] VPN veya bastion host kullanımını değerlendirin
- [ ] Network segmentation uygulayın

---

## 8. AD ve vCenter Sertifikaları

### 8.1 Otomatik Sertifika Mount Sistemi

**Yeni Özellik:** Production'da CA sertifikaları otomatik olarak mount edilir.

**Sertifika Dizini:**
```
/datacop/backend/certs/
├── ad-ca.pem          # AD CA sertifikası (varsa otomatik kullanılır)
└── vcenter-ca.pem     # vCenter CA sertifikası (varsa otomatik kullanılır)
```

**Nasıl Çalışır:**
1. Production sunucuda `/datacop/backend/certs/` dizinine CA sertifikalarını yerleştirin
2. Docker container'ları yeniden başlatın
3. Uygulama otomatik olarak sertifikaları algılar ve kullanır
4. Sertifikalar yoksa, mevcut davranış devam eder (SSL doğrulama devre dışı)

**AD CA Sertifikası:**
- [ ] AD domain controller'dan CA sertifikasını alın
- [ ] `/datacop/backend/certs/ad-ca.pem` olarak kaydedin
- [ ] İzinleri kontrol edin: `chmod 644 /datacop/backend/certs/ad-ca.pem`
- [ ] Backend container'ını yeniden başlatın
- [ ] AD bağlantısını test edin

**vCenter CA Sertifikası:**
- [ ] vCenter server'dan CA sertifikasını alın
- [ ] `/datacop/backend/certs/vcenter-ca.pem` olarak kaydedin
- [ ] İzinleri kontrol edin: `chmod 644 /datacop/backend/certs/vcenter-ca.pem`
- [ ] Backend container'ını yeniden başlatın
- [ ] vCenter bağlantısını test edin

**Sertifika Alma Yöntemleri:**

#### AD CA Sertifikası:
```bash
# Windows AD'den CA sertifikasını export edin:
# 1. Certificate Authority (CA) konsolunu açın
# 2. CA sertifikasını sağ tıklayın → All Tasks → Export
# 3. Base-64 encoded X.509 (.CER) formatında export edin
# 4. Dosyayı Linux sunucuya kopyalayın ve ad-ca.pem olarak kaydedin

# Veya OpenSSL ile:
openssl s_client -connect ad-server.domain.com:636 -showcerts < /dev/null 2>/dev/null | openssl x509 -outform PEM > /datacop/backend/certs/ad-ca.pem
```

#### vCenter CA Sertifikası:
```bash
# vCenter'dan CA sertifikasını alın:
# 1. vCenter Web UI → Administration → Certificate Management
# 2. CA sertifikasını export edin
# 3. Dosyayı Linux sunucuya kopyalayın ve vcenter-ca.pem olarak kaydedin

# Veya OpenSSL ile:
openssl s_client -connect vcenter.domain.com:443 -showcerts < /dev/null 2>/dev/null | openssl x509 -outform PEM > /datacop/backend/certs/vcenter-ca.pem
```

**Önemli Notlar:**
- Sertifikalar PEM formatında olmalıdır
- Sertifikalar yoksa, uygulama mevcut davranışı sürdürür (SSL doğrulama devre dışı)
- Sertifikalar varsa, SSL doğrulama otomatik olarak aktif olur
- Sertifika değişikliklerinden sonra container'ları yeniden başlatın

---

## 9. Pre-Deployment Checklist

Production'a geçmeden önce aşağıdaki kontrolleri yapın:

### 9.1 Kod Kontrolleri
- [ ] Tüm testler geçiyor mu?
- [ ] Linter hataları var mı?
- [ ] Security scan yapıldı mı?
- [ ] Code review tamamlandı mı?

### 9.2 Yapılandırma Kontrolleri
- [ ] Tüm ortam değişkenleri doğru mu?
- [ ] Database migration'ları hazır mı?
- [ ] SSL sertifikaları hazır mı?
- [ ] AD ve vCenter sertifikaları hazır mı?

### 9.3 Altyapı Kontrolleri
- [ ] Sunucu kaynakları yeterli mi? (CPU, RAM, Disk)
- [ ] Network yapılandırması doğru mu?
- [ ] Firewall kuralları ayarlandı mı?
- [ ] DNS kayıtları oluşturuldu mu?

### 9.4 Yedekleme Kontrolleri
- [ ] Yedekleme scripti hazır mı?
- [ ] Yedekleme dizini oluşturuldu mu?
- [ ] Yedekleme testi yapıldı mı?
- [ ] Restore testi yapıldı mı?

### 9.5 Monitoring Kontrolleri
- [ ] Monitoring araçları kuruldu mu?
- [ ] Alerting yapılandırması hazır mı?
- [ ] Log rotation ayarlandı mı?

---

## 10. Post-Deployment Validation

Deployment sonrası aşağıdaki kontrolleri yapın:

### 10.1 Servis Kontrolleri
- [ ] Tüm Docker container'ları çalışıyor mu?
- [ ] Backend API erişilebilir mi?
- [ ] Frontend erişilebilir mi?
- [ ] Grafana erişilebilir mi?
- [ ] Database bağlantıları çalışıyor mu?

### 10.2 SSL/TLS Kontrolleri
- [ ] HTTPS bağlantısı çalışıyor mu?
- [ ] Sertifika geçerli mi?
- [ ] HTTP → HTTPS yönlendirmesi çalışıyor mu?
- [ ] SSL Labs testi yapıldı mı? (https://www.ssllabs.com/ssltest/)

### 10.3 Fonksiyonel Kontroller
- [ ] Kullanıcı girişi çalışıyor mu?
- [ ] AD senkronizasyonu çalışıyor mu?
- [ ] vCenter bağlantısı çalışıyor mu?
- [ ] VM listesi görüntüleniyor mu?
- [ ] Host target ataması çalışıyor mu?
- [ ] Host function permissions çalışıyor mu?

### 10.4 Performans Kontrolleri
- [ ] Sayfa yükleme süreleri kabul edilebilir mi?
- [ ] API response time'ları kabul edilebilir mi?
- [ ] Database query'leri optimize mi?
- [ ] Memory ve CPU kullanımı normal mi?

### 10.5 Güvenlik Kontrolleri
- [ ] Güvenlik başlıkları aktif mi?
- [ ] SSL sertifikası doğru mu?
- [ ] AD ve vCenter sertifikaları kullanılıyor mu?
- [ ] Hassas bilgiler loglanmıyor mu?

---

## 11. Troubleshooting

### 11.1 SSL Sertifika Hataları

**Problem:** SSL sertifika hatası
**Çözüm:**
```bash
# Sertifika geçerliliğini kontrol edin
openssl x509 -in /datacop/docker/nginx/ssl/cert.pem -text -noout

# Sertifika süresini kontrol edin
openssl x509 -in /datacop/docker/nginx/ssl/cert.pem -noout -dates
```

### 11.2 AD Bağlantı Hataları

**Problem:** AD bağlantısı başarısız
**Çözüm:**
```bash
# AD CA sertifikasının varlığını kontrol edin
ls -la /datacop/backend/certs/ad-ca.pem

# Backend loglarını kontrol edin
docker logs fastapi-backend | grep -i "ad\|ldap"

# AD bağlantısını test edin (IAM Module'den)
```

### 11.3 vCenter Bağlantı Hataları

**Problem:** vCenter bağlantısı başarısız
**Çözüm:**
```bash
# vCenter CA sertifikasının varlığını kontrol edin
ls -la /datacop/backend/certs/vcenter-ca.pem

# Backend loglarını kontrol edin
docker logs fastapi-backend | grep -i "vcenter"

# vCenter bağlantısını test edin (vCenter Management sayfasından)
```

### 11.4 Container Başlatma Hataları

**Problem:** Container başlatılamıyor
**Çözüm:**
```bash
# Container loglarını kontrol edin
docker logs <container-name>

# Container durumunu kontrol edin
docker ps -a

# Docker compose loglarını kontrol edin
docker-compose logs
```

### 11.5 Database Bağlantı Hataları

**Problem:** Database bağlantısı başarısız
**Çözüm:**
```bash
# Database container'ının çalıştığını kontrol edin
docker ps | grep postgres

# Database loglarını kontrol edin
docker logs postgres-auth-db

# Database bağlantısını test edin
docker exec -it postgres-auth-db psql -U postgres -d datacop_db
```

---

## 12. Destek

### 12.1 Log Dosyaları

Önemli log dosyaları:
- Backend: `docker logs fastapi-backend`
- Frontend: `docker logs react-frontend`
- Nginx: `docker logs nginx`
- Database: `docker logs postgres-auth-db`

### 12.2 Yaygın Sorunlar

1. **SSL Sertifika Hatası:** Sertifika süresi dolmuş olabilir, yenileyin
2. **AD Bağlantı Hatası:** AD CA sertifikası eksik veya yanlış olabilir
3. **vCenter Bağlantı Hatası:** vCenter CA sertifikası eksik veya yanlış olabilir
4. **Container Başlatma Hatası:** Port çakışması veya volume mount hatası olabilir
5. **Database Bağlantı Hatası:** Şifre yanlış veya network problemi olabilir

### 12.3 İletişim

Sorun yaşadığınızda:
1. Log dosyalarını toplayın
2. Hata mesajlarını not edin
3. Sistem bilgilerini toplayın (OS, Docker versiyonu, vb.)
4. Destek ekibiyle iletişime geçin

---

## 📝 Notlar

- Bu checklist production deployment için hazırlanmıştır
- Her adımı dikkatle takip edin
- Production'a geçmeden önce staging ortamında test edin
- Düzenli olarak yedekleme yapın
- Güvenlik güncellemelerini takip edin
- Monitoring ve alerting sistemlerini aktif tutun

**Son Güncelleme:** 2024
**Versiyon:** 1.0


