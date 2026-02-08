# Frontend Sorun Giderme Kılavuzu

## Durum Kontrolü

### 1. Container Durumu
```bash
cd /datacop/docker
docker compose ps react-frontend
```

### 2. Webpack Logları
```bash
docker compose logs react-frontend --tail 50
```

### 3. Bundle.js Kontrolü
Tarayıcıda:
- F12 → Network tab
- `bundle.js` dosyasının yüklendiğini kontrol edin
- Status: 200 veya 304 olmalı

### 4. Console Hataları
Tarayıcıda:
- F12 → Console tab
- Kırmızı hataları kontrol edin

## Yaygın Sorunlar

### Bundle.js Yüklenmiyor
- Webpack dev server çalışıyor mu kontrol edin
- Port 3000 açık mı kontrol edin
- Firewall ayarlarını kontrol edin

### Sayfa Beyaz Ekran
- Console'da JavaScript hatası var mı kontrol edin
- React render edilemiyor olabilir
- API bağlantı hatası olabilir

### API Bağlantı Hatası
- Backend çalışıyor mu: `curl http://localhost:8000/health`
- CORS hatası olabilir
- Proxy ayarlarını kontrol edin

## Test Komutları

```bash
# Frontend erişilebilir mi?
curl http://localhost:3000

# Bundle.js yükleniyor mu?
curl http://localhost:3000/bundle.js | head -5

# Backend erişilebilir mi?
curl http://localhost:8000/health

# Container logları
docker compose logs react-frontend --tail 100
```

## Çözümler

### Frontend'i Yeniden Başlat
```bash
cd /datacop/docker
docker compose restart react-frontend
```

### Webpack'i Temizle ve Yeniden Derle
```bash
cd /datacop/docker
docker compose exec react-frontend rm -rf node_modules/.cache
docker compose restart react-frontend
```

### Tüm Servisleri Yeniden Başlat
```bash
cd /datacop/docker
docker compose down
docker compose up -d
```










