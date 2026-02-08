# Internal Domain için SSL Sertifikası Çözümleri

## Durum
`datacop.datatem.local` internal bir domain olduğu için Let's Encrypt kullanılamaz. Let's Encrypt sadece public domain'ler için çalışır.

## Çözüm Seçenekleri

### 1. Kurumsal CA Sertifikası (Önerilen)
Eğer kurumunuzda bir Active Directory Certificate Services (AD CS) veya başka bir CA varsa:

1. CA'dan bir sertifika talebi (CSR) oluşturun (UI üzerinden veya manuel)
2. CSR'ı AD CA'ya gönderin ve imzalatın
3. İmzalanmış sertifikayı ve private key'i nginx'e yükleyin

#### 1.1. CSR (Certificate Signing Request) Oluşturma

**UI Üzerinden:**
1. Settings → Nginx SSL Sertifikaları bölümüne gidin
2. "CSR Oluştur" butonuna tıklayın
3. Aşağıdaki bilgileri girin:
   - **Domain**: Uygulamanın FQDN'i (örn: `datacop.datatem.local`)
   - **IP Address** (opsiyonel): Uygulamanın IP adresi (örn: `192.168.1.64`)
   - **SAN (Subject Alternative Names)** (opsiyonel): Ek domain'ler veya wildcard'lar
     - Örnek: `DNS:*.datatem.local` (tüm subdomain'leri kapsar)
     - Örnek: `DNS:*.abc.local` (ikinci domain için wildcard)
     - Örnek: `DNS:test.abc.local` (spesifik subdomain)
   - **Country, State, Locality, Organization** (opsiyonel): AD CA sertifikasından otomatik okunur veya manuel girilebilir
4. "CSR Oluştur" butonuna tıklayın
5. Oluşturulan CSR dosyasını indirin

**CSR Subject Bilgileri:**
- Öncelik sırası:
  1. Kullanıcı input (manuel girilen değerler)
  2. AD CA sertifikasından parse edilen değerler (Country, State, Locality)
  3. Environment variables (`CSR_COUNTRY`, `CSR_STATE`, `CSR_LOCALITY`, `CSR_ORGANIZATION`)
  4. Default değerler (TR, Istanbul, Istanbul, APP_NAME)
- Default değerler kullanılırsa kullanıcıya uyarı gösterilir

**SAN (Subject Alternative Names) Kullanımı:**

- **Domain**: Ana domain otomatik olarak SAN'a eklenir
- **IP Address**: Girilirse otomatik olarak SAN'a eklenir (`IP:192.168.1.64`)
- **Wildcard**: İstenirse SAN alanına wildcard eklenebilir
  - Örnek: `DNS:*.datatem.local` → Tüm `*.datatem.local` subdomain'leri kapsar
  - Örnek: `DNS:*.abc.local` → İkinci domain için wildcard
- **Çoklu Domain**: Birden fazla domain için wildcard eklenebilir
  - Örnek (3 domain için):
    ```
    DNS:*.datatem.local
    DNS:*.abc.local
    DNS:*.xyz.local
    ```
- **Spesifik Subdomain'ler**: Wildcard yerine spesifik subdomain'ler de eklenebilir
  - Örnek:
    ```
    DNS:test.abc.local
    DNS:app.xyz.local
    DNS:api.xyz.local
    ```

**Wildcard Nedir?**
- Wildcard (`*`) bir sertifikanın birden fazla subdomain için geçerli olmasını sağlar
- Örnek: `*.datatem.local` → `datacop.datatem.local`, `test.datatem.local`, `api.datatem.local` gibi tüm subdomain'leri kapsar
- Sadece aynı seviye subdomain'ler için çalışır (bir üst seviye için çalışmaz)
- Güvenlik: Bir subdomain ele geçirilirse tüm subdomain'ler etkilenebilir (internal domain'lerde genelde kabul edilebilir)

**CSR Oluşturma Sonrası:**
1. CSR dosyasını AD yöneticisine gönderin
2. AD yöneticisi CSR'ı imzalayarak sertifikayı size döner
3. İmzalanmış sertifikayı ve private key'i UI üzerinden yükleyin (veya manuel olarak kopyalayın)

```bash
# Manuel olarak yükleme:
sudo cp /path/to/certificate.crt /datacop/docker/nginx/ssl/cert.pem
sudo cp /path/to/private.key /datacop/docker/nginx/ssl/key.pem
chmod 644 /datacop/docker/nginx/ssl/cert.pem
chmod 600 /datacop/docker/nginx/ssl/key.pem

# Nginx'i yeniden başlat
docker restart nginx
```

### 2. Self-Signed Sertifikayı Geliştirilmiş Hale Getirme
Mevcut self-signed sertifikayı daha güvenilir hale getirebilirsiniz:

**UI Üzerinden:**
1. Settings → Nginx SSL Sertifikaları bölümüne gidin
2. "Self-Signed Sertifika Oluştur" butonuna tıklayın
3. Domain, IP adresi ve geçerlilik süresini girin
4. Sertifika otomatik oluşturulur ve wildcard eklenir

**Not:** Self-signed sertifikalar test için kullanılır. Production ortamında kurumsal CA sertifikası kullanılmalıdır.

**Manuel Oluşturma:**
```bash
# Daha uzun süreli ve daha iyi yapılandırılmış self-signed sertifika oluştur
openssl req -x509 -nodes -days 3650 -newkey rsa:2048 \
  -keyout /datacop/docker/nginx/ssl/key.pem \
  -out /datacop/docker/nginx/ssl/cert.pem \
  -subj "/C=TR/ST=Istanbul/L=Istanbul/O=DataCop/OU=IT/CN=datacop.datatem.local" \
  -addext "subjectAltName=DNS:datacop.datatem.local,DNS:*.datatem.local,IP:192.168.1.64"

# İzinleri düzelt
chmod 644 /datacop/docker/nginx/ssl/cert.pem
chmod 600 /datacop/docker/nginx/ssl/key.pem

# Nginx'i yeniden başlat
docker restart nginx
```

**Self-Signed vs CSR Farkı:**
- **Self-Signed**: Otomatik olarak wildcard eklenir (`DNS:*.datatem.local`)
- **CSR**: Wildcard otomatik eklenmez, kullanıcı SAN alanından manuel ekler

### 3. Firefox'ta Sertifikayı Güvenilir CA Olarak Ekleme
Self-signed sertifikayı Firefox'a güvenilir CA olarak ekleyin:

1. `https://192.168.1.64` adresine gidin
2. Adres çubuğundaki kilit simgesine tıklayın
3. "Connection is not secure" → "More information" → "View Certificate"
4. "Details" sekmesi → "Export" → sertifikayı `.crt` olarak kaydedin
5. Firefox'ta:
   - `about:preferences#privacy` → "View Certificates" → "Authorities" sekmesi
   - "Import" → kaydettiğiniz `.crt` dosyasını seçin
   - "Trust this CA to identify websites" işaretleyin
   - "OK"

### 4. Chrome/Edge için Sertifika Ekleme
Chrome ve Edge, Windows Certificate Store'u kullanır:

1. Sertifikayı export edin (Firefox yöntemi ile aynı)
2. Windows'ta:
   - `certmgr.msc` çalıştırın
   - "Trusted Root Certification Authorities" → "Certificates" → sağ tık → "All Tasks" → "Import"
   - Sertifikayı import edin
   - Chrome/Edge'i yeniden başlatın

### 5. Kurumsal Group Policy ile Dağıtma
Eğer Active Directory kullanıyorsanız, sertifikayı Group Policy ile tüm bilgisayarlara dağıtabilirsiniz:

1. Sertifikayı export edin
2. Group Policy Management Console'da:
   - Computer Configuration → Policies → Windows Settings → Security Settings → Public Key Policies → Trusted Root Certification Authorities
   - Sertifikayı import edin
   - Policy'yi uygulayın

## Örnek Senaryolar

### Senaryo 1: Tek Domain
- **Domain**: `datacop.datatem.local`
- **IP**: `192.168.1.64`
- **SAN**: Boş (sadece domain ve IP otomatik eklenir)
- **Sonuç**: `DNS:datacop.datatem.local,IP:192.168.1.64`

### Senaryo 2: Tek Domain + Wildcard
- **Domain**: `datacop.datatem.local`
- **IP**: `192.168.1.64`
- **SAN**: `DNS:*.datatem.local`
- **Sonuç**: `DNS:datacop.datatem.local,DNS:*.datatem.local,IP:192.168.1.64`

### Senaryo 3: Çoklu Domain (2 Domain)
- **Domain**: `datacop.datatem.local`
- **IP**: `192.168.1.64`
- **SAN**: `DNS:*.abc.local`
- **Sonuç**: `DNS:datacop.datatem.local,DNS:*.abc.local,IP:192.168.1.64`

### Senaryo 4: Çoklu Domain (3+ Domain)
- **Domain**: `datacop.datatem.local`
- **IP**: `192.168.1.64`
- **SAN**: 
  ```
  DNS:*.datatem.local
  DNS:*.abc.local
  DNS:*.xyz.local
  ```
- **Sonuç**: `DNS:datacop.datatem.local,DNS:*.datatem.local,DNS:*.abc.local,DNS:*.xyz.local,IP:192.168.1.64`

### Senaryo 5: Spesifik Subdomain'ler
- **Domain**: `datacop.datatem.local`
- **IP**: `192.168.1.64`
- **SAN**: 
  ```
  DNS:test.abc.local
  DNS:app.xyz.local
  DNS:api.xyz.local
  ```
- **Sonuç**: `DNS:datacop.datatem.local,DNS:test.abc.local,DNS:app.xyz.local,DNS:api.xyz.local,IP:192.168.1.64`

## Önemli Notlar

### Private Key
- Private key CSR oluşturulurken otomatik oluşturulur (yoksa)
- Private key `/datacop/docker/nginx/ssl/key.pem` dosyasında saklanır
- İmzalanmış sertifika yüklenirken private key otomatik kullanılır (aynı dosya)
- **ÖNEMLİ**: Private key'i güvenli tutun, asla paylaşmayın

### Sertifika Yükleme
- İmzalanmış sertifika yüklenirken private key de yüklenmeli (aynı private key)
- Sertifika yüklendikten sonra Nginx otomatik olarak yeniden başlatılabilir (opsiyonel)
- Container restart gerekmez (volume mount sayesinde)

### CSR Subject Bilgileri
- CSR oluştururken Country, State, Locality, Organization bilgileri dinamik olarak belirlenir
- Öncelik: Kullanıcı Input > AD CA Sertifikası > Environment Variables > Default Değerler
- Default değerler kullanılırsa kullanıcıya uyarı gösterilir

### SAN Limitleri
- Teknik olarak SAN sayısında limit yok (100+ domain eklenebilir)
- Pratikte 10-20 domain önerilir (yönetim ve performans için)
- CA'lar SAN sayısında limit koyabilir

## Öneri
En iyi çözüm, kurumsal CA'dan sertifika almaktır. Eğer bu mümkün değilse, self-signed sertifikayı geliştirilmiş hale getirip (Subject Alternative Name ile) kullanıcılara manuel olarak dağıtın.

**CSR Oluşturma İçin:**
1. UI üzerinden CSR oluşturun
2. Domain, IP ve SAN bilgilerini girin
3. CSR dosyasını indirin ve AD yöneticisine gönderin
4. İmzalanmış sertifikayı alın ve UI üzerinden yükleyin

