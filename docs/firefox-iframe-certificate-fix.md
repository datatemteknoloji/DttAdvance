# Firefox'ta Iframe İçinde Self-Signed Sertifika Sorunu

## Sorun
VM Performance sayfasında iframe içinde Grafana yüklenirken "Secure Connection Failed" hatası alınıyor.

## Çözüm 1: Firefox about:config Ayarı Oluşturma

1. Firefox'ta `about:config` adresine gidin
2. Uyarıyı kabul edin ("I accept the risk!")
3. Sayfada herhangi bir yere **sağ tıklayın**
4. **"New"** → **"String"** seçin
5. İsim olarak: `security.tls.insecure_fallback_hosts` yazın
6. Değer olarak: `192.168.1.64,datacop.datatem.local` girin
7. "OK" butonuna tıklayın
8. Firefox'u yeniden başlatın
9. VM Performance sayfasını tekrar deneyin

## Çözüm 2: Grafana'yı Nginx Üzerinden Erişilebilir Hale Getirme (Önerilen)

Bu çözüm daha kalıcıdır ve tüm kullanıcılar için çalışır. Grafana'yı Nginx üzerinden subpath ile erişilebilir hale getiririz:

1. Grafana'yı subpath'i destekleyecek şekilde yapılandırın
2. Nginx üzerinden `/grafana-vmware/` path'i ile erişin
3. Aynı domain'den geldiği için mixed content sorunu olmaz

Bu çözümü uygulamak için agent mode'a geçin.

## Çözüm 3: Sertifikayı Firefox'a CA Olarak Ekleme

1. `https://192.168.1.64:3002` adresine gidin
2. Kilit simgesine tıklayın → "More information" → "View Certificate"
3. "Details" sekmesi → "Export" → sertifikayı kaydedin
4. Firefox'ta: `about:preferences#privacy` → "View Certificates" → "Authorities"
5. "Import" → sertifikayı seçin → "Trust this CA to identify websites" işaretleyin

## Not

Iframe içinde self-signed sertifikalar için Firefox'un güvenlik politikaları çok sıkıdır. En güvenilir çözüm, Grafana'yı Nginx üzerinden subpath ile erişilebilir hale getirmektir (Çözüm 2).

