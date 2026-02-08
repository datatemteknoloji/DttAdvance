# Lisans Test Senaryosu - Hızlı Başlangıç

Bu dokümantasyon, mevcut çalışan uygulama için lisans oluşturma ve test etme sürecini adım adım açıklar.

## Hızlı Test (Otomatik Script)

En kolay yol otomatik test scriptini kullanmaktır:

```bash
cd /datacop
./scripts/test_license.sh
```

Bu script:
1. ✅ Gerekli bağımlılıkları kontrol eder (cryptography)
2. ✅ RSA key pair oluşturur (yoksa)
3. ✅ LICENSE_PUBLIC_KEY'i .env'e ekler (yoksa)
4. ✅ Test lisansı oluşturur (`test_license.json`)

## Manuel Test Adımları

### Adım 1: Gerekli Bilgileri Toplama

Lisans oluştururken şu bilgileri girmeniz gerekir:

| Bilgi | Açıklama | Örnek Değer |
|-------|----------|-------------|
| **License ID** | Benzersiz lisans ID'si | `LIC-2026-001`, `TEST-20260202-001` |
| **Customer Name** | Müşteri adı | `DataCop Test Environment`, `Acme Corporation` |
| **License Type** | `trial`, `standard`, `enterprise` | `trial` (test için) |
| **Subscription Period** | `monthly` veya `yearly` | `monthly` (test için) |
| **Months** | Süre (ay/yıl sayısı) | `3` (3 ay test için) |
| **Grace Period Days** | Grace period süresi | `30` (varsayılan) |

### Adım 2: RSA Key Pair Oluşturma

```bash
cd /datacop

# Script ile otomatik oluştur
python3 scripts/generate_license.py --generate-keys
```

Bu komut şunları oluşturur:
- `license_private_key.pem` (GİZLİ - asla paylaşmayın!)
- `license_public_key.pem` (Backend'de kullanılacak)

Script ayrıca `.env` dosyasına eklenmesi gereken `LICENSE_PUBLIC_KEY` değerini gösterir.

### Adım 3: Backend'e Public Key Ekleme

```bash
# Public key'i base64 encode et
LICENSE_PUBLIC_KEY=$(base64 -w 0 < license_public_key.pem 2>/dev/null || base64 < license_public_key.pem)

# .env dosyasına ekle
echo "LICENSE_PUBLIC_KEY=${LICENSE_PUBLIC_KEY}" >> /datacop/.env

# Backend'i restart et
docker compose restart fastapi-backend
```

**ÖNEMLİ:** Backend restart edilmeden lisans doğrulama çalışmaz!

### Adım 4: Test Lisansı Oluşturma

Mevcut çalışan uygulama için test lisansı:

```bash
cd /datacop

python3 scripts/generate_license.py \
  --license-id "TEST-$(date +%Y%m%d)-001" \
  --customer "DataCop Test Environment" \
  --type "trial" \
  --period "monthly" \
  --months 3 \
  --private-key license_private_key.pem \
  --output test_license.json \
  --grace-period 30
```

**Girdiğiniz Bilgiler:**
- **License ID**: `TEST-20260202-001` (tarih bazlı, benzersiz)
- **Customer**: `DataCop Test Environment`
- **Type**: `trial` (test için)
- **Period**: `monthly` (aylık)
- **Months**: `3` (3 ay geçerli)
- **Grace Period**: `30` gün

Bu komut `test_license.json` dosyasını oluşturur.

### Adım 5: Lisans Dosyasını Yükleme

#### Yöntem 1: Frontend UI (Önerilen)

1. **Root kullanıcı ile giriş yapın**
   - URL: `https://your-domain/login` veya `http://localhost:3000/login`
   - Username: `root`
   - Password: Root şifreniz

2. **Settings → License tab'ına gidin**
   - Sol menüden **Settings** seçin
   - **License** tab'ına tıklayın

3. **"Upload License" butonuna tıklayın**
   - Dialog açılır
   - `test_license.json` dosyasını seçin
   - Dosya otomatik olarak doğrulanır ve yüklenir

4. **Lisans durumunu kontrol edin**
   - Status: **Active** görünmeli
   - Days Remaining: Kalan gün sayısı gösterilmeli
   - License Details: Lisans bilgileri görünmeli

#### Yöntem 2: API ile Yükleme

```bash
# 1. Root kullanıcı ile login yap ve token al
TOKEN=$(curl -X POST "http://localhost:8000/api/v1/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"username":"root","password":"your-root-password"}' \
  | jq -r '.access_token')

# 2. Lisans dosyasını yükle
curl -X POST "http://localhost:8000/api/v1/license/upload" \
  -H "Authorization: Bearer ${TOKEN}" \
  -F "file=@test_license.json"
```

### Adım 6: Lisans Durumunu Kontrol Etme

#### Frontend'den

Settings → License tab'ında:
- ✅ **Status**: Active (yeşil badge)
- ✅ **Days Remaining**: Kalan gün sayısı
- ✅ **License Details**: Tüm lisans bilgileri

#### API'den

```bash
# Public endpoint (auth gerekmez)
curl http://localhost:8000/api/v1/license/status | jq

# Detaylı bilgi (admin/root gerekir)
curl -X GET "http://localhost:8000/api/v1/license/info" \
  -H "Authorization: Bearer ${TOKEN}" | jq
```

**Beklenen Response:**
```json
{
  "status": "active",
  "days_remaining": 90,
  "message": "License is active. 90 days remaining.",
  "has_license": true
}
```

## Test Senaryoları

### Senaryo 1: Grace Period Testi (Lisans Yok)

1. **Durum**: Yeni kurulum, lisans yüklenmemiş
2. **Beklenen**: 30 gün grace period aktif
3. **Test**:
   ```bash
   curl http://localhost:8000/api/v1/license/status
   ```
   **Beklenen:**
   ```json
   {
     "status": "grace_period",
     "days_remaining": 30,
     "message": "System is in grace period. 30 days remaining. Please upload a valid license.",
     "has_license": false
   }
   ```

### Senaryo 2: Geçerli Lisans Testi

1. **Test**: Yukarıdaki adımları takip ederek lisans yükle
2. **Beklenen**: Status "active", kalan gün sayısı gösterilmeli
3. **Frontend**: Settings → License tab'ında yeşil "Active" badge görünmeli

### Senaryo 3: Geçersiz Lisans Testi

1. **Test**: Geçersiz JSON dosyası yükleme
   ```bash
   echo '{"invalid": "license"}' > invalid.json
   ```
2. **Beklenen**: 400 Bad Request - "Invalid license file format"

### Senaryo 4: İmza Doğrulama Testi

1. **Test**: Farklı private key ile lisans oluştur
   ```bash
   # Yeni key pair oluştur
   openssl genrsa -out wrong_private_key.pem 2048
   
   # Yanlış key ile lisans oluştur
   python3 scripts/generate_license.py \
     --license-id "WRONG-TEST" \
     --customer "Test" \
     --type "trial" \
     --period "monthly" \
     --months 1 \
     --private-key wrong_private_key.pem \
     --output wrong_license.json
   ```
2. **Beklenen**: 400 Bad Request - "License signature verification failed"

## Mevcut Uygulama İçin Örnek Komut

Tam test için hazır komut:

```bash
cd /datacop

# 1. Key pair oluştur (yoksa)
python3 scripts/generate_license.py --generate-keys

# 2. Public key'i .env'e ekle (script output'unu kullan)
LICENSE_PUBLIC_KEY=$(base64 -w 0 < license_public_key.pem 2>/dev/null || base64 < license_public_key.pem)
echo "LICENSE_PUBLIC_KEY=${LICENSE_PUBLIC_KEY}" >> .env

# 3. Backend'i restart et
docker compose restart fastapi-backend

# 4. Test lisansı oluştur
python3 scripts/generate_license.py \
  --license-id "TEST-$(date +%Y%m%d)-001" \
  --customer "DataCop Test Environment" \
  --type "trial" \
  --period "monthly" \
  --months 3 \
  --private-key license_private_key.pem \
  --output test_license.json

# 5. Frontend'den yükle veya API kullan
echo "✅ Test license created: test_license.json"
echo "   Upload via Frontend: Settings → License → Upload License"
```

## Sorun Giderme

### Hata: "cryptography library not found"

```bash
pip3 install cryptography
# veya
python3 -m pip install cryptography
```

### Hata: "LICENSE_PUBLIC_KEY not configured"

1. `.env` dosyasında `LICENSE_PUBLIC_KEY` olduğundan emin olun
2. Backend'i restart edin: `docker compose restart fastapi-backend`
3. Backend loglarını kontrol edin: `docker compose logs fastapi-backend`

### Hata: "License signature verification failed"

1. Private key ve public key'in eşleştiğinden emin olun
2. Backend'deki `LICENSE_PUBLIC_KEY` ile lisans oluştururken kullandığınız public key'in aynı olduğundan emin olun
3. Key pair'i yeniden oluşturun ve backend'i güncelleyin

### Lisans Yüklenemiyor

**Kontrol Listesi:**
- ✅ Root kullanıcı ile giriş yaptınız mı?
- ✅ JSON dosyası geçerli formatta mı?
- ✅ Tüm gerekli alanlar mevcut mu?
- ✅ Lisans süresi dolmamış mı?
- ✅ Backend loglarını kontrol edin: `docker compose logs fastapi-backend | grep -i license`

## Özet

**Gerekli Bilgiler (Test İçin):**
- License ID: `TEST-YYYYMMDD-001` (benzersiz)
- Customer: `DataCop Test Environment`
- Type: `trial`
- Period: `monthly`
- Months: `3`
- Grace Period: `30`

**Test Adımları:**
1. ✅ RSA key pair oluştur
2. ✅ Public key'i .env'e ekle ve backend'i restart et
3. ✅ Test lisansı oluştur
4. ✅ Frontend'den veya API'den yükle
5. ✅ Settings → License tab'ından durumu kontrol et

