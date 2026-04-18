# VM Metrikleri ve Grafana-VMware Sorun Giderme (Oracle Linux / Yeni Kurulum)

Bu dokümanda **VM Monitoring** sayfasında "Metrik bulunamadı" ve **VM Performance (VMware Metrics)** sayfasında "Dashboard not found" hatalarının olası nedenleri ve kontrol adımları anlatılmaktadır.

## Genel Bakış

| Sayfa | Veri kaynağı | Hata |
|-------|----------------|------|
| **VMMonitoring** (Admin) | Prometheus-vmware → monitoring API | "Seçilen VM'ler için metrik bulunamadı" |
| **VMPerformance** (Admin) | Grafana-VMware iframe → `/grafana-vmware/d/q1yCDNbWz/vmware-stats` | "Dashboard not found" |

---

## 0. VM Performance: Açılışta datacenter / host / vm / datastore "All" görünmesi

**Sebep:** Grafana panosunda şablon değişkenlerinde `includeAll: true` olduğunda veya eski içe aktarılmış bir pano kullanıldığında, varsayılan seçim "All" olur ve ağır sorgular tetiklenebilir.

**Çözüm:**

1. Repodaki güncel tanımı kullanın: `backend/scripts/dashboards/vmware-vsphere-overview.json` içinde bu değişkenler için `includeAll: false` ayarlanmıştır.
2. Grafana-VMware’de bu JSON’u **yeniden içe aktarın** (mevcut panonun üzerine yazın) veya `init_grafana_vmware.py` ile kurulumu tekrarlayın.
3. Uygulama iframe URL’si `var-dc=&var-host=&var-vm=&var-ds=` parametreleriyle boş başlangıç taşır; asıl "All" kalkışı pano tanımındaki `includeAll: false` ile olur.

---

## 1. "Dashboard not found" (VM Performance sayfası)

**Sebep:** Grafana-VMware instance’ında VMware panosu ve Prometheus datasource’u hiç oluşturulmamıştır. Yeni kurulumda (ör. Oracle Linux’a taşıma) `init_grafana_vmware.py` script’i otomatik çalışmıyor olabilir.

### Kontroller

1. **Grafana-VMware container çalışıyor mu?**
   ```bash
   docker ps | grep grafana-vmware
   ```

2. **Grafana-VMware’e doğrudan erişim (Nginx üzerinden):**
   - Tarayıcıda: `https://<sunucu-ip-veya-fqdn>/grafana-vmware/`
   - Login: `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` (.env’deki değerler)

3. **Pano ve datasource var mı?**
   - Grafana’da: **Connections → Data sources** → "Prometheus" datasource olmalı.
   - **Dashboards** → UID’si `q1yCDNbWz` olan "VMware vSphere Overview" panosu olmalı.

### Çözüm: Grafana-VMware’i ilk kurulumda başlat

Grafana-VMware ve Prometheus-vmware ayakta olduktan sonra script’i **bir kez** çalıştırın:

```bash
# Backend container içinde
docker compose exec fastapi-backend python scripts/init_grafana_vmware.py
```

Script:
- Grafana-VMware’in hazır olmasını bekler,
- "Prometheus" datasource’unu ekler (Prometheus-vmware:9090),
- Grafana.com’dan VMware vSphere Overview panosunu (UID: `q1yCDNbWz`) indirir ve import eder.

Başarılı çıktı örneği:
- `✓ Grafana-VMware is ready`
- `✓ Prometheus datasource created` veya `already exists`
- `✓ VMware vSphere Overview dashboard imported (UID: q1yCDNbWz)`

Bundan sonra VM Performance sayfasını yenileyin; "Dashboard not found" kaybolmalıdır.

---

## 2. "Metrik bulunamadı" (VM Monitoring sayfası)

**Sebep:** VM Monitoring metrikleri **Prometheus-vmware** üzerinden alınır. Prometheus, **vmware-exporter**’ı scrape eder; exporter da vCenter’lara bağlanıp metrik üretir. Yeni sunucuda (ör. Oracle Linux) şunlar eksik/yanlış olabilir:

- Prometheus-vmware veya vmware-exporter ayakta değil
- Konfigürasyon dosyaları eski sunucudan kopyalandığı için vCenter ID / hostname uyuşmuyor
- vCenter’lar yeni kurulumda tekrar eklenmediği için config güncellenmemiş

### Kontrol listesi

#### 2.1 Container’lar

```bash
docker ps --format "table {{.Names}}\t{{.Status}}" | grep -E "prometheus-vmware|vmware-exporter|grafana-vmware"
```

- `prometheus-vmware` – çalışıyor olmalı  
- `vmware-exporter` – çalışıyor olmalı  
- `grafana-vmware` – VM Performance için gerekli (yukarıdaki bölümle birlikte)

#### 2.2 Prometheus-vmware’e erişim

Backend, `PROMETHEUS_VMWARE_URL` (varsayılan: `http://prometheus-vmware:9090`) ile Prometheus’a istek atar. Backend container’dan:

```bash
docker compose exec fastapi-backend sh -c "wget -q -O - http://prometheus-vmware:9090/api/v1/status/config | head -c 200"
```

200 ve JSON benzeri çıktı gelmeli. Gelmiyorsa ağ / isim çözümlemesi veya Prometheus’un ayakta olmaması söz konusudur.

#### 2.3 Konfigürasyon dosyaları (vCenter uyumu)

Config’ler **veritabanındaki aktif vCenter’lara** göre backend tarafından üretilir. Eski sunucudan klasör kopyalandıysa, dosyalar eski vCenter ID / hostname içeriyor olabilir.

- **Prometheus config:**  
  `docker/prometheus-vmware/prometheus-vmware.yml`  
  İçinde `job_name: vmware-*` ve `targets` / `labels` kısmında vCenter bilgileri, **şu anki** DB’deki vCenter’larla uyumlu olmalı.

- **VMware Exporter config:**  
  `docker/prometheus-vmware/vmware-exporter-config.yml`  
  `default` ve `vcenter_<id>` bölümlerindeki `vsphere_host`, `vsphere_user`, `vsphere_password` vb. güncel vCenter bilgileriyle dolu olmalı.

Veritabanında vCenter’lar doğru ama config’ler eskiyse, config’i yeniden üretmek gerekir (aşağıda).

#### 2.4 Config’i veritabanından yeniden üretme

Admin kullanıcı ile:

1. **Prometheus-vmware config:**  
   `POST /api/v1/grafana/update-prometheus-vmware-config`

2. **VMware Exporter config:**  
   `POST /api/v1/grafana/update-vmware-exporter-config`

Örnek (token’ı kendiniz alın):

```bash
curl -X POST "https://<host>/api/v1/grafana/update-prometheus-vmware-config" \
  -H "Authorization: Bearer <admin_token>"
curl -X POST "https://<host>/api/v1/grafana/update-vmware-exporter-config" \
  -H "Authorization: Bearer <admin_token>"
```

Bu endpoint’ler:
- Aktif vCenter’ları DB’den alır,
- `prometheus-vmware.yml` ve `vmware-exporter-config.yml` dosyalarını günceller,
- VMware Exporter container’ını restart eder (exporter config için),
- Gerekirse Prometheus’a reload tetikler.

Config güncellemesinden sonra birkaç dakika bekleyip VM Monitoring’i tekrar deneyin (scrape interval 60–120 s civarı).

#### 2.5 vCenter’ların yeni sunucuda tanımlı olması

- Admin Panel → vCenter Management’ta, **Oracle Linux sunucusundaki** ortamınıza ait vCenter’lar ekli mi?
- Eski sunucudan DB restore edildiyse, vCenter kayıtları var ama **hostname/IP** yeni ortama uygun mu? (Farklı network/DNS ise güncellemek gerekebilir.)
- Her vCenter için "Test connection" başarılı mı?

#### 2.6 VM’in açık ve yetkili olması

- "Metrik bulunamadı" mesajında belirtildiği gibi: VM’ler **açık (powered on)** olmalı.
- VM Monitoring sayfası, kullanıcının **yetkili olduğu** VM’leri listeler; metrik isteği de bu yetkiyle yapılır. İlgili VM’in kullanıcıya yetkili olduğundan emin olun.

#### 2.7 Prometheus’ta metrik var mı?

Prometheus UI’a erişiminiz varsa (ör. port 9091 host’a açıksa):

- `http://<sunucu>:9091` → Query: `vmware_vm_cpu_usage_average`  
  En azından bir vCenter’dan metrik geliyor mu bakın.

Alternatif olarak backend log’larında metrics endpoint’i için hata var mı kontrol edin.

---

## 3. Özet kontrol sırası (Oracle Linux / yeni kurulum)

1. **Grafana-VMware “Dashboard not found”**
   - `docker compose exec fastapi-backend python scripts/init_grafana_vmware.py` çalıştırın.
   - `https://<host>/grafana-vmware/` ile pane ve datasource’u doğrulayın.

2. **VM Monitoring “Metrik bulunamadı”**
   - `prometheus-vmware` ve `vmware-exporter` container’ları çalışıyor mu kontrol edin.
   - vCenter’lar Admin Panel’de tanımlı ve test connection başarılı mı kontrol edin.
   - Config’ler güncel mi kontrol edin; gerekirse:
     - `POST .../grafana/update-prometheus-vmware-config`
     - `POST .../grafana/update-vmware-exporter-config`
   - Birkaç dakika bekleyip VM Monitoring’i yenileyin; VM’lerin açık ve kullanıcıya yetkili olduğundan emin olun.

3. **Ortam değişkenleri**
   - `.env` içinde `APP_BASE_DIR` (ve varsa `PROMETHEUS_VMWARE_URL`, `GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD`) yeni sunucuya uygun mu kontrol edin.

Bu adımlar hem Red Hat 9.7’den Oracle Linux 9.7’ye geçişte hem de herhangi bir yeni kurulumda "metrik bulunamadı" ve "Dashboard not found" hatalarını gidermek için kullanılabilir.
