# VMware Performance Monitoring

Bu sistem, VMware vCenter'dan toplanan metriklerle VM performansını izlemek için kurulmuştur.

## Mimari

```
┌─────────────────────────────────────┐
│ Grafana-VMware (Port 3002)          │
│ ├─ Container: grafana-vmware        │
│ ├─ Volume: grafana_vmware_data      │
│ └─ DB: postgres-grafana-vmware-db   │
└─────────────────────────────────────┘
            ↓ Veri Alır
┌─────────────────────────────────────┐
│ Prometheus-VMware (Port 9091)       │
│ ├─ Container: prometheus-vmware     │
│ ├─ Config: prometheus-vmware.yml    │
│ └─ Volume: prometheus_vmware_data   │
└─────────────────────────────────────┘
            ↓ Scrape Eder
┌─────────────────────────────────────┐
│ VMware Exporter (Port 9272)         │
│ ├─ vCenter API'ye bağlanır          │
│ └─ VM/ESXi/Datastore metrikleri     │
└─────────────────────────────────────┘
```

## Kurulum Sonrası Yapılması Gerekenler

### 1. vCenter Bilgilerini Güncelleme

`docker-compose.yml` dosyasında VMware Exporter için environment variable'ları güncelleyin:

```yaml
vmware-exporter:
  environment:
    VSPHERE_HOST: "192.168.1.102"  # vCenter IP/FQDN
    VSPHERE_USER: "administrator@vsphere.local"  # vCenter kullanıcı adı
    VSPHERE_PASSWORD: "GERÇEK_ŞİFRE_BURAYA"  # vCenter şifresi
```

**GÜVENLİK:** Şifre bilgisini `.env` dosyasına taşıyın:

```bash
# .env dosyasına ekleyin
VSPHERE_PASSWORD=GerçekŞifre123

# docker-compose.yml'de kullanın
VSPHERE_PASSWORD: "${VSPHERE_PASSWORD}"
```

Değişiklikten sonra container'ı yeniden başlatın:

```bash
docker compose restart vmware-exporter
```

### 2. Grafana Dashboard Kurulumu

1. **Grafana-VMware'e Giriş:**
   - URL: `http://192.168.1.64:3002`
   - Kullanıcı: `admin`
   - Şifre: `admin123`

2. **Prometheus Data Source Ekle:**
   - Configuration → Data Sources → Add data source
   - Type: Prometheus
   - URL: `http://prometheus-vmware:9090`
   - Save & Test

3. **VMware Dashboard İçe Aktarma:**
   - Dashboards → Import
   - Grafana.com Dashboard ID: `11243` (VMware vSphere Overview)
   - Veya: `14812` (VMware vSphere - Advanced)
   - Prometheus data source seçin
   - Import

4. **Dashboard URL'ini Güncelleme:**
   
   Dashboard oluşturduktan sonra, Dashboard Settings → JSON Model'den `uid` değerini alın.
   
   Örnek: `"uid": "vmware-overview-abc123"`
   
   Bu `uid` değerini frontend sayfalarında güncelleyin:
   
   ```typescript
   // frontend/src/pages/admin/VMPerformance.tsx
   // frontend/src/pages/customer/VMPerformance.tsx
   
   const dashboardId = 'vmware-overview-abc123'; // Gerçek UID buraya
   ```

### 3. Frontend Environment Variable

`frontend/.env` dosyasına ekleyin (opsiyonel):

```bash
REACT_APP_GRAFANA_VMWARE_URL=http://192.168.1.64:3002
```

### 4. Test

1. **VMware Exporter Test:**
   ```bash
   curl http://localhost:9272/metrics
   # vSphere metrikleri görünmeli
   ```

2. **Prometheus Test:**
   ```bash
   curl http://localhost:9091/api/v1/targets
   # vmware-exporter target'ı "up" olmalı
   ```

3. **Grafana Test:**
   - `http://192.168.1.64:3002` adresine gidin
   - Dashboard'u açın
   - VM metrikleri görünmeli

4. **Frontend Test:**
   - Admin Panel → VM Performance
   - Customer Panel → VM Performance
   - Grafana iframe görünmeli

## Toplanan Metrikler

- **VM Metrikleri:**
  - Power State (poweredOn/poweredOff/suspended)
  - CPU Usage (MHz, Percentage)
  - Memory Usage (MB, Percentage)
  - Disk Latency (ms)
  - Network Usage (Kbps)
  - Guest OS Info

- **ESXi Host Metrikleri:**
  - CPU Usage
  - Memory Usage
  - Network Usage
  - Disk Usage

- **Datastore Metrikleri:**
  - Capacity
  - Free Space
  - Provisioned Space

## Portlar

- `3002`: Grafana-VMware UI
- `9091`: Prometheus-VMware UI
- `9272`: VMware Exporter Metrics
- `5434`: PostgreSQL Grafana-VMware DB

## Mevcut Grafana ile Farkı

| Özellik | Grafana (Port 3001) | Grafana-VMware (Port 3002) |
|---------|---------------------|----------------------------|
| Veri Kaynağı | Node Exporter (VM içi) | VMware Exporter (vCenter) |
| Metrikler | CPU, RAM, Disk, Network (Guest OS) | vCPU, vRAM, Power State, ESXi |
| VM Kapalıysa | ❌ Metrik YOK | ✅ Power state gösterir |
| Detay | 🔍 Çok detaylı (process-level) | 📊 Genel (VM/hypervisor level) |
| Kullanım | VM içi sorun analizi | vCenter seviye monitoring |

## Sorun Giderme

### VMware Exporter bağlanamıyor

```bash
# Logları kontrol edin
docker logs vmware-exporter

# vCenter erişimini test edin
docker exec vmware-exporter ping -c 3 vcenter.datatem.local

# Environment variable'ları kontrol edin
docker inspect vmware-exporter | grep -A 10 Env
```

### Prometheus metrik toplamıyor

```bash
# Prometheus targets'ı kontrol edin
curl http://localhost:9091/api/v1/targets | jq

# VMware Exporter metrics'i kontrol edin
curl http://localhost:9272/metrics | grep vmware_vm
```

### Grafana dashboard boş

1. Data source bağlantısını kontrol edin
2. Prometheus'ta veri olduğunu doğrulayın
3. Dashboard panel query'lerini kontrol edin
4. Time range'i ayarlayın (son 1 saat)

## Yedekleme

Tüm veriler Docker volume'lerinde saklanır:

```bash
# Volume'leri yedekle
docker run --rm -v datacop_grafana_vmware_data:/data -v $(pwd):/backup \
  alpine tar czf /backup/grafana_vmware_backup.tar.gz /data

docker run --rm -v datacop_prometheus_vmware_data:/data -v $(pwd):/backup \
  alpine tar czf /backup/prometheus_vmware_backup.tar.gz /data
```

## Performans Notları

- Prometheus scrape interval: 120 saniye (vCenter API rate limiting için)
- VMware Exporter timeout: 110 saniye
- Dashboard otomatik yenileme: 30 saniye

---

**Tarih:** 2025-12-09
**Yazar:** DataCop Team


