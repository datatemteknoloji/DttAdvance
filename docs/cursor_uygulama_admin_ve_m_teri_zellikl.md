# Uygulama admin ve müşteri özellikleri
_Exported on 12/23/2025 at 20:20:30 GMT+3 from Cursor (2.2.20)_

---

**User**

Tüm projeye tarayıp şuana kadar hangi fonksiyonları hangi koşullar ile yaptık kabaca uygulamanın bir admin ve müşteriye ayrı ayrı ne gibi özellikler sunduğunu özetleyebilir misin?

---

**Cursor**

Ana hatlarıyla uygulamadaki özellik seti ve admin–customer ayrımı:

- VM yönetimi (her iki rol): RBAC filtreli VM listesi/detayı, güç işlemleri (power on/off/reset/shutdown), guest reboot, snapshot oluşturma/silme/tümünü temizleme, ISO listeleme–mount–unmount, datastore’a ISO upload, HTML5 console bileti, VM özet/metrics (Prometheus/Node Exporter), VM logları (paramiko üzerinden canlı/stream), VM export (CSV/Excel/PDF/Word) ve arama/sıralama filtreleri.
- Grafana entegrasyonu (her iki rol): VM’e bağlı dashboard URL/iframe erişimi, yalnızca IP’si ve power on olan VM’ler listeleniyor.
- Ansible otomasyonu: Script listesi tüm kullanıcılara açık; admin script oluşturma/güncelleme/silme yapıyor. Customer rolü root gerektiren scriptleri göremez/çalıştıramaz; diğer scriptleri seçip VM’lerde çalıştırabilir, WebSocket ile canlı log alabilir.
- Patch otomasyonu (yalnızca admin): VM listesi üzerinden patch workflow’u (snapshot → patch → reboot onayı).
- vCenter yönetimi: Admin vCenter ekler/günceller/siler, bağlantı test eder; tüm kullanıcılar özetleri görebilir, VM senkronizasyonu otomatik (Celery beat).
- IAM / AD entegrasyonu (yalnızca admin): AD konfigürasyonu ekleme/test/disable, AD kullanıcı & gruplarını senkronize etme, kullanıcı/grup rolü (admin/customer/none) atama, host hedef izinleri yönetme, sertifika upload/doğrulama; websocket ile senkronizasyon durumu.
- Ayarlar (yalnızca admin): Root şifresi değiştirme, dashboard/VM liste yenileme aralığı, Nginx SSL sertifika üretme/CSR oluşturma/yükleme, AD CA sertifikası yönetimi.
- Audit & loglama (öncelikli admin): Tüm kritik aksiyonlar audit log’a yazılıyor (vCenter CRUD, Ansible script/çalıştırma, VM snapshot/power/export, patch vb.). Admin audit loglarını listeleyebilir; VM terminal/log stream erişimi RBAC denetimli.
- Export: Her iki rol, erişebildiği VM seti için CSV/Excel/PDF/Word çıktı alabiliyor.
- Ek servisler: Jobs/queue altyapısı (Celery), websocket log yayınları; üretim için Nginx/SSL yönergeleri mevcut.

Rol sınırları özet:
- Admin: Tüm yukarıdaki işlemler + vCenter/IAM/Settings/Patch/Ansible CRUD + audit/log yönetimi.
- Customer: Kendi yetkili olduğu VM’lerde görüntüleme, güç/snapshot/ISO/console, Ansible (root gerektirmeyen scriptleri çalıştırma), Grafana dashboard, export.

---

**User**

şuan uygulamaya tarayıcıdan gidebiliyorum https üzerinden ancak mobilden neden gidemiyorum?

---

**Cursor**

Olası nedenler ve hızlı kontrol listesi (mobil için HTTPS erişimi):

- Sertifika güveni: Cihazda CA güvenli değilse veya self-signed ise mobil tarayıcı engelleyebilir. Sertifika zincirinin tam (intermediate’lar dahil) ve alan adına uygun olduğundan emin olun.
- DNS/erişim ağı: Mobil veri ile özel IP (örn. 10.x/192.168.x) ya da iç DNS çözümü erişilemiyor olabilir. Aynı Wi-Fi’da dene; gerekirse public DNS kaydı veya VPN kullan.
- Port/Firewall: 443 dışarıya kapalı ya da yalnızca belirli kaynaklara açık olabilir. Güvenlik grubu/WAF/NAT kurallarını kontrol edin.
- TLS sürümü/şifre takımları: Eski cihazlar TLS1.0/1.1’e düşüyor ve sunucu yalnızca TLS1.2+ ise bağlantı kurulamayabilir. Sunucu TLS handshake loglarını kontrol edin.
- HSTS/redirect: HTTP→HTTPS yönlendirmesi mobilde cache’li veya yanlış host’a gidiyor olabilir. Doğrudan `https://alanadiniz` ile deneyin, tarayıcı önbelleğini temizleyin.
- Sertifika SNI/çoklu domain: Sunucu sertifikası farklı host içinse SNI eşleşmesi başarısız olabilir. Mobilde tam alan adını yazdığınızdan emin olun.
- İç proxy/SSL inspection: Kurumsal cihazlarda sertifika kırılması gerekiyorsa cihazda ilgili kurumsal CA yüklü olmalı.

Hızlı adımlar:
1) Mobilde Wi-Fi ve mobil veri ile ayrı ayrı `https://alanadiniz` deneyin; hata mesajını not edin.
2) Sertifikayı SSL Labs veya `openssl s_client -connect host:443 -servername host` ile kontrol edin (chain/SNI).
3) Güvenlik duvarında 443’ün dış erişime açık olduğundan emin olun; sadece LAN ise VPN gerekliliğini netleştirin.
4) Sunucu access/error log’larında mobil IP’den istek geliyor mu kontrol edin.
5) Gerekirse mobil tarayıcı önbelleğini temizleyip yeniden deneyin.

Hata mesajı veya log satırı paylaşırsanız daha nokta atışı yorum yapabilirim.

---

**User**

mobilde wifi bağlıyım zaten.

---

**Cursor**

Wi-Fi bağlıysa odaklanılacak noktalar:

- Sertifika güveni: Telefon self-signed/intermediate eksik sertifikayı reddediyor olabilir. Hata mesajını kontrol edin; gerekiyorsa ara sertifikayı tamamlayın veya cihazın güvenilir sertifikalarına ekleyin.
- DNS: Telefon, PC’nin çözdüğü iç DNS’i çözemiyor olabilir. Aynı Wi-Fi’da `https://alanadiniz` yerine IP ile deneyin; IP ile çalışıyor ama domain ile çalışmıyorsa DNS kaydını/hosts dağıtımını kontrol edin.
- SNI/host adı: Sertifika CN/SAN alan adıyla birebir uyuşmalı; farklı host yazılıyorsa mobil tarayıcı engeller.
- Firewall/VLAN: Aynı Wi-Fi’da olsanız bile mobil cihaz farklı VLAN’da olabilir; 443’e erişim kısıtlı olabilir. Sunucu access log’larında mobil IP görülüyor mu bakın.
- TLS uyumluluğu: Eski mobil cihazlar TLS1.2+ gereksinimini karşılamıyorsa handshake fail olur. Sunucu loglarında “protocol version” veya “handshake failure” olup olmadığını kontrol edin.
- HSTS/cache: Mobil tarayıcı cache’i nedeniyle yanlış yönlendirme olabilir; gizli sekme veya tarayıcı cache temizliği sonrası deneyin.
- İç proxy/SSL inspection: Kurumsal Wi-Fi sertifikayı kırıyorsa, cihazda kurumsal CA kurulu değilse bağlantı reddedilir.

Önerilen hızlı testler:
1) Aynı Wi-Fi’da IP ile deneyin; çalışıyorsa DNS/SNI sorununa bakın.
2) `openssl s_client -connect host:443 -servername host` çıktısını sunucuda kontrol edin (chain tam mı, protokol hatası var mı).
3) Sunucu access/error loglarında mobil IP görünen istek var mı kontrol edin.
4) Mobilde gizli sekme + cache temizleyip tekrar deneyin.

Spesifik hata mesajını paylaşırsanız daha net yönlendirebilirim.

---

**User**

tamam şimdi açıldı.

---

**Cursor**

Harika, sevindim. Başka bir sorun olursa haber ver.

