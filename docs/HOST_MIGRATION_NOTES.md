## Host / IP / DNS Değişikliği Notları

Bu dosya, özellikle **yeni bir host'a geçtiğinizde** veya **DNS kaydı eklediğinizde** unutulmaması gereken ayarları hatırlatmak için eklendi.

### 1. Grafana External URL

- Backend, Grafana iframe URL'ini üretirken `GRAFANA_EXTERNAL_URL` ortam değişkenini kullanır.
- Bu değişken **`docker-compose.yml` içindeki `fastapi-backend.environment` bölümünde** tanımlıdır:

```yaml
GRAFANA_EXTERNAL_URL: http://192.168.1.64:3001
```

### Yeni host'a geçtiğinizde NE YAPMALISINIZ?

1. Yeni sunucunun IP veya DNS bilgisini belirleyin:
   - Örneğin:
     - IP: `10.0.0.5`
     - DNS: `datacop.datatem.local`
2. `docker-compose.yml` içindeki satırı güncelleyin:
   - IP tabanlı:
     - `GRAFANA_EXTERNAL_URL: http://10.0.0.5:3001`
   - DNS tabanlı:
     - `GRAFANA_EXTERNAL_URL: http://datacop.datatem.local:3001`
3. Değişiklikten sonra backend container'ını yeniden oluşturun:

```bash
cd /datacop
docker compose up -d --force-recreate fastapi-backend
```

### 2. DNS Geçişi Örneği

Eğer DNS kaydınız şu şekilde ise:

- `192.168.1.64 = datacop.datatem.local`

O zaman:

- `GRAFANA_EXTERNAL_URL` aşağıdaki gibi olmalıdır:

```yaml
GRAFANA_EXTERNAL_URL: http://datacop.datatem.local:3001
```

Bu sayede:

- IP değişse bile DNS kaydını güncellemeniz yeterli olur.
- Uygulama kodunu veya compose dosyasını tekrar değiştirmek zorunda kalmazsınız (sadece DNS'i güncellersiniz).

---

### 3. Backend CORS (Frontend FQDN/Domain Desteği)

- `backend/app/main.py` içinde CORS ayarı, 3000 portundan gelen **her türlü host/IP** için izin verecek şekilde genelleştirilmiştir:

```python
allow_origin_regex=r"http://[^:]+:3000"
```

Bu sayede:

- Frontend'i ister IP ile (`http://192.168.x.y:3000`), ister DNS ile (`http://datacop.datatem.local:3000`) açın,  
  backend CORS açısından ek değişiklik gerekmeyecektir.

---

### 4. Frontend → Backend URL'i (REACT_APP_API_URL)

- Frontend, backend API'sine şu environment değişkeni üzerinden erişir:

```yaml
react-frontend:
  environment:
    REACT_APP_API_URL: http://localhost:8000/api/v1
```

**Yeni host'a/DNS'e geçtiğinizde:**

- Eğer backend'e DNS üzerinden erişecekseniz:

```yaml
REACT_APP_API_URL: http://datacop.datatem.local:8000/api/v1
```

- Eğer IP kullanmaya devam edecekseniz:

```yaml
REACT_APP_API_URL: http://YENI_IP:8000/api/v1
```

Not:
- Bu URL, **tarayıcıdan görülen URL** olduğu için,
  - `localhost` kullanımı sadece tarayıcının çalıştığı makinede backend de `localhost:8000` ise doğrudur.
  - RDP veya başka bir istemciden erişimde genellikle IP veya DNS kullanmanız gerekir.

---

### 5. Prometheus / DataCop IP (DATACOP_IP)

- `PrometheusService` içinde DataCop sunucusunun node-exporter hedefi için IP şu şekilde alınır:

```python
datacop_ip = os.getenv("DATACOP_IP", "192.168.1.64")
```

**Yeni host'a geçtiğinizde:**

- `.env` veya ortam değişkeni üzerinden `DATACOP_IP`'i yeni IP'ye göre set etmeniz önerilir:

```bash
export DATACOP_IP=10.0.0.5
```

Bu, özellikle DataCop sunucusunun kendi node-exporter'ının Prometheus tarafından scrape edilmesi için gereklidir.


