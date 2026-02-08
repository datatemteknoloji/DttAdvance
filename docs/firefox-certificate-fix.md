# Firefox'ta Self-Signed Sertifikayı Kabul Etme

## Yöntem 1: Sertifikayı Manuel Olarak İçe Aktar

1. Tarayıcıda `https://192.168.1.64` adresine gidin
2. "View Certificate" butonuna tıklayın
3. "Details" sekmesine gidin
4. "Export" butonuna tıklayın ve sertifikayı `.crt` formatında kaydedin
5. Firefox'ta:
   - `about:preferences#privacy` adresine gidin
   - Aşağı kaydırın ve "Certificates" bölümünde "View Certificates" butonuna tıklayın
   - "Authorities" sekmesine gidin
   - "Import" butonuna tıklayın
   - Kaydettiğiniz `.crt` dosyasını seçin
   - "Trust this CA to identify websites" seçeneğini işaretleyin
   - "OK" butonuna tıklayın

## Yöntem 2: Firefox Security Exception

1. `https://192.168.1.64` adresine gidin
2. Sayfa yüklenmediğinde, adres çubuğunda kilit simgesine tıklayın
3. "Connection is not secure" mesajında "More information" linkine tıklayın
4. "View Certificate" butonuna tıklayın
5. "Permanently store this exception" seçeneğini işaretleyin
6. "Confirm Security Exception" butonuna tıklayın

## Yöntem 3: Firefox Ayarlarından (Manuel Ayar Oluşturma)

1. Firefox'ta `about:config` adresine gidin
2. Uyarıyı kabul edin ("I accept the risk!")
3. Arama kutusuna `security.tls.insecure_fallback_hosts` yazın
4. **Eğer ayar yoksa:**
   - Sayfada herhangi bir yere sağ tıklayın
   - "New" → "String" seçin
   - İsim olarak: `security.tls.insecure_fallback_hosts` yazın
   - Değer olarak: `192.168.1.64,datacop.datatem.local` girin
   - "OK" butonuna tıklayın
5. Sayfayı yenileyin ve VM Performance sayfasını tekrar deneyin

## Yöntem 4: Enterprise Policy (Kurumsal)

Eğer Firefox Enterprise Policy kullanıyorsanız:

1. `policies.json` dosyasını düzenleyin (genellikle `/etc/firefox/policies/policies.json`)
2. Şu içeriği ekleyin:

```json
{
  "policies": {
    "Certificates": {
      "ImportEnterpriseRoots": true,
      "Install": ["/path/to/your/certificate.crt"]
    }
  }
}
```

## Not

Firefox'un yeni versiyonlarında self-signed sertifikalar için güvenlik politikaları sıkılaştırılmıştır. En güvenli yöntem, sertifikayı manuel olarak CA olarak eklemektir (Yöntem 1).


