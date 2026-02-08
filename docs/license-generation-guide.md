# License Generation Guide

Bu dokümantasyon, DataCop Enterprise Platform için lisans dosyası oluşturma ve test etme sürecini açıklar.

## Gereksinimler

1. **Python 3.11+** (cryptography library ile)
2. **RSA Key Pair** (private key + public key)
3. **Backend .env dosyasında LICENSE_PUBLIC_KEY** tanımlı olmalı

## Adım 1: RSA Key Pair Oluşturma

Lisans dosyalarını imzalamak için RSA key pair oluşturulmalıdır.

### Yöntem 1: Script ile Otomatik Oluşturma

```bash
cd /datacop
python3 scripts/generate_license.py --generate-keys
```

Bu komut şu dosyaları oluşturur:
- `license_private_key.pem` (private key - GİZLİ TUTULMALI)
- `license_public_key.pem` (public key)

Script ayrıca `.env` dosyasına eklenmesi gereken `LICENSE_PUBLIC_KEY` değerini base64 formatında gösterir.

### Yöntem 2: OpenSSL ile Manuel Oluşturma

```bash
# Private key oluştur
openssl genrsa -out license_private_key.pem 2048

# Public key oluştur
openssl rsa -in license_private_key.pem -pubout -out license_public_key.pem

# Public key'i base64 encode et (.env için)
base64 -w 0 < license_public_key.pem
```

## Adım 2: Backend'e Public Key Ekleme

Backend'in lisans dosyalarını doğrulayabilmesi için public key'i `.env` dosyasına ekleyin:

```bash
# Public key'i base64 encode et
LICENSE_PUBLIC_KEY=$(base64 -w 0 < license_public_key.pem)

# .env dosyasına ekle
echo "LICENSE_PUBLIC_KEY=${LICENSE_PUBLIC_KEY}" >> /datacop/.env
```

**ÖNEMLİ:** Backend'i restart edin:
```bash
docker compose restart fastapi-backend
```

## Adım 3: Lisans Dosyası Oluşturma

### Gerekli Bilgiler

Lisans oluştururken şu bilgileri girmeniz gerekir:

1. **License ID**: Benzersiz lisans ID'si (örn: `LIC-2026-001`, `TRIAL-2026-001`)
2. **Customer Name**: Müşteri adı (örn: `Acme Corporation`, `Test Company`)
3. **License Type**: `trial`, `standard`, veya `enterprise`
4. **Subscription Period**: `monthly` veya `yearly`
5. **Months**: Süre (ay veya yıl sayısı)
   - Monthly için: 1-12 ay
   - Yearly için: 1-5 yıl
6. **Grace Period Days**: Lisans süresi dolduktan sonra grace period (varsayılan: 30 gün)

### Örnek Komutlar

#### 1. 1 Yıllık Enterprise Lisans

```bash
python3 scripts/generate_license.py \
  --license-id "LIC-2026-001" \
  --customer "Acme Corporation" \
  --type "enterprise" \
  --period "yearly" \
  --months 12 \
  --private-key license_private_key.pem \
  --output license.json \
  --grace-period 30
```

#### 2. 1 Aylık Trial Lisans

```bash
python3 scripts/generate_license.py \
  --license-id "TRIAL-2026-001" \
  --customer "Test Company" \
  --type "trial" \
  --period "monthly" \
  --months 1 \
  --private-key license_private_key.pem \
  --output trial_license.json \
  --grace-period 30
```

#### 3. 6 Aylık Standard Lisans

```bash
python3 scripts/generate_license.py \
  --license-id "STD-2026-001" \
  --customer "Example Corp" \
  --type "standard" \
  --period "monthly" \
  --months 6 \
  --private-key license_private_key.pem \
  --output standard_license.json \
  --grace-period 30
```

## Adım 4: Lisans Dosyasını Yükleme

### Yöntem 1: Frontend UI (Önerilen)

1. Root kullanıcı ile giriş yapın
2. **Settings** → **License** tab'ına gidin
3. **"Upload License"** butonuna tıklayın
4. Oluşturduğunuz JSON dosyasını seçin
5. Dosya otomatik olarak doğrulanır ve yüklenir

### Yöntem 2: API ile Yükleme

```bash
# Root kullanıcı token'ı alın (login sonrası)
TOKEN="your-root-user-token"

# Lisans dosyasını yükle
curl -X POST "http://localhost:8000/api/v1/license/upload" \
  -H "Authorization: Bearer ${TOKEN}" \
  -F "file=@license.json"
```

## Adım 5: Lisans Durumunu Kontrol Etme

### Frontend'den

Settings → License tab'ında lisans durumu görüntülenir:
- **Status**: Active, Grace Period, Expired, Locked
- **Days Remaining**: Kalan gün sayısı
- **License Details**: Lisans detayları (ID, customer, type, expiration date)

### API'den

```bash
# Lisans durumunu kontrol et (public endpoint)
curl http://localhost:8000/api/v1/license/status

# Detaylı lisans bilgisi (admin/root required)
curl -X GET "http://localhost:8000/api/v1/license/info" \
  -H "Authorization: Bearer ${TOKEN}"
```

## Test Senaryoları

### Senaryo 1: Yeni Kurulum - Grace Period Testi

1. **Durum**: Yeni kurulum, lisans yok
2. **Beklenen**: 30 gün grace period aktif
3. **Test**:
   ```bash
   # Lisans durumunu kontrol et
   curl http://localhost:8000/api/v1/license/status
   ```
   **Beklenen Response:**
   ```json
   {
     "status": "grace_period",
     "days_remaining": 30,
     "message": "System is in grace period. 30 days remaining. Please upload a valid license.",
     "has_license": false
   }
   ```

### Senaryo 2: Geçerli Lisans Testi

1. **Durum**: Geçerli lisans yüklü
2. **Test**:
   - Frontend'den lisans yükle
   - Settings → License tab'ında "Active" durumu görünmeli
   - Kalan gün sayısı gösterilmeli

### Senaryo 3: Lisans Doğrulama Testi

1. **Test**: Geçersiz lisans dosyası yükleme
   ```bash
   # Geçersiz JSON dosyası oluştur
   echo '{"invalid": "license"}' > invalid_license.json
   
   # Yükleme denemesi (hata vermeli)
   curl -X POST "http://localhost:8000/api/v1/license/upload" \
     -H "Authorization: Bearer ${TOKEN}" \
     -F "file=@invalid_license.json"
   ```
   **Beklenen**: 400 Bad Request - "Invalid license file format"

### Senaryo 4: İmza Doğrulama Testi

1. **Test**: Yanlış private key ile imzalanmış lisans
   - Farklı bir private key ile lisans oluştur
   - Backend'de farklı public key var
   - Yükleme denemesi (hata vermeli)
   **Beklenen**: 400 Bad Request - "License signature verification failed"

### Senaryo 5: Süresi Dolmuş Lisans Testi

1. **Test**: Geçmiş tarihli lisans oluştur
   ```bash
   # Script'i manuel olarak düzenleyerek expires_at'i geçmiş tarih yap
   # Veya test için kısa süreli lisans oluştur (1 gün)
   python3 scripts/generate_license.py \
     --license-id "EXPIRED-TEST" \
     --customer "Test" \
     --type "trial" \
     --period "monthly" \
     --months 1 \
     --private-key license_private_key.pem \
     --output expired_license.json
   ```
   **Beklenen**: 400 Bad Request - "License has expired"

## Mevcut Uygulama İçin Gerekli Bilgiler

### Test Ortamı İçin Örnek Değerler

```bash
# Test lisansı oluştur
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

### Production Ortamı İçin

1. **License ID**: Müşteriye özel benzersiz ID (örn: `LIC-2026-ACME-001`)
2. **Customer Name**: Gerçek müşteri adı
3. **License Type**: Müşteri paketine göre (`trial`, `standard`, `enterprise`)
4. **Subscription Period**: Müşteri tercihine göre (`monthly`, `yearly`)
5. **Months**: Abonelik süresi
6. **Grace Period**: Varsayılan 30 gün (değiştirilebilir)

## Sorun Giderme

### Hata: "LICENSE_PUBLIC_KEY not configured"

**Çözüm**: `.env` dosyasına `LICENSE_PUBLIC_KEY` ekleyin ve backend'i restart edin.

### Hata: "License signature verification failed"

**Çözüm**: 
- Private key ve public key'in eşleştiğinden emin olun
- Backend'deki `LICENSE_PUBLIC_KEY` ile lisans oluştururken kullandığınız public key'in aynı olduğundan emin olun

### Hata: "License version not supported"

**Çözüm**: Script'te `license_version: "1.0"` kullanıldığından emin olun (varsayılan).

### Lisans Yüklenemiyor

**Kontrol Listesi**:
1. Root kullanıcı ile giriş yaptınız mı?
2. JSON dosyası geçerli formatta mı?
3. Tüm gerekli alanlar mevcut mu?
4. Lisans süresi dolmamış mı?
5. Backend loglarını kontrol edin: `docker compose logs fastapi-backend`

## Güvenlik Notları

1. **Private Key'i GİZLİ TUTUN**: Private key asla paylaşılmamalı veya version control'e eklenmemelidir
2. **Public Key**: Backend'de saklanır, güvenli değildir (public)
3. **License Files**: Üretilen lisans dosyaları müşteriye özeldir
4. **Key Rotation**: Güvenlik için periyodik olarak key pair yenilenebilir (yeni lisanslar yeni key ile imzalanır)

## Özet

1. ✅ RSA key pair oluştur (`--generate-keys`)
2. ✅ Public key'i `.env`'e ekle ve backend'i restart et
3. ✅ Lisans dosyası oluştur (gerekli bilgileri gir)
4. ✅ Frontend'den veya API'den yükle
5. ✅ Settings → License tab'ından durumu kontrol et

