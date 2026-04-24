# WebSocket Hataları - Çözüm Planı

## Sorun Özeti

İki farklı WebSocket hatası tespit edildi:

1. **Uygulama WebSocket hatası**: `wss://datacop.datatem.local/ws` failed
2. **Webpack Dev Server WebSocket hatası**: `[webpack-dev-server]` error

---

## Sorun 1: Uygulama WebSocket Hatası

### Neden
- Development ortamında (port 3000) WebSocket servisi `datacop.datatem.local` hostname'ini görünce "network access" olarak algılıyor
- `wss://datacop.datatem.local/ws` kullanmaya çalışıyor ama development ortamında Nginx proxy çalışmıyor
- DNS kaydı var ve erişilebilir durumda

### Çözüm
**WebSocket servisinde port kontrolü eklemek:**
- Port 3000 ise → Development ortamı → Doğrudan backend'e bağlan (`ws://hostname:8000/ws`)
- Port 443 veya port yok ise → Production ortamı → Nginx proxy üzerinden (`wss://hostname/ws`)

### Değişiklik Yeri
- `/frontend/src/services/websocket.ts` (satır 39-60)

### Mantık
```typescript
// Port kontrolü ekle
const isDevelopment = currentPort === '3000' || currentPort === '';
const isProduction = !currentPort || currentPort === '443' || window.location.protocol === 'https:';

if (isDevelopment && isNetworkAccess) {
  // Development + Network: Doğrudan backend'e bağlan
  wsUrl = `ws://${hostname}:8000/ws?token=${encodeURIComponent(token)}`;
} else if (isNetworkAccess && isProduction) {
  // Production + Network: Nginx proxy üzerinden
  wsUrl = `${wsProtocol}//${hostname}/ws?token=${encodeURIComponent(token)}`;
} else {
  // Localhost: Doğrudan backend'e bağlan
  wsUrl = `${protocol}//${hostname}:8000/ws?token=${encodeURIComponent(token)}`;
}
```

---

## Sorun 2: Webpack Dev Server WebSocket Hatası

### Neden
- Development ortamında webpack dev server hot reload için kendi WebSocket'ini oluşturuyor
- Bu hata genellikle zararsızdır ve uygulama işlevselliğini etkilemez

### Çözüm Seçenekleri

#### Seçenek A: Hata Mesajını Suppress Etmek (Önerilen)
- `/frontend/src/index.tsx` dosyasına webpack dev server WebSocket hatalarını filtreleyen kod eklemek
- Sadece development ortamında aktif olacak

#### Seçenek B: Webpack Dev Server Konfigürasyonunu Düzeltmek
- `/frontend/webpack.config.js` dosyasında `devServer.client.webSocketURL` ayarını yapılandırmak
- WebSocket URL'ini doğru şekilde ayarlamak

#### Seçenek C: Hiçbir Şey Yapmamak
- Bu hata zararsızdır ve sadece console'da görünür
- Uygulama işlevselliğini etkilemez

---

## Uygulama Adımları

### Adım 1: WebSocket Servisini Düzelt
1. `/frontend/src/services/websocket.ts` dosyasını aç
2. Satır 39-60 arasındaki WebSocket URL oluşturma mantığını güncelle
3. Port kontrolü ekle (development vs production)
4. Test et: Development ortamında (`datacop.datatem.local:3000`) WebSocket bağlantısı çalışmalı

### Adım 2: Webpack Dev Server Hatasını Suppress Et (Opsiyonel)
1. `/frontend/src/index.tsx` dosyasını aç
2. Mevcut `console.error` override'ına webpack dev server WebSocket hatalarını filtreleyen kod ekle
3. Test et: Console'da webpack dev server hatası görünmemeli

---

## Öncelik Sırası

1. **Yüksek**: WebSocket servisini düzelt (Sorun 1)
   - Kullanıcı deneyimini etkiler
   - WebSocket bağlantısı çalışmazsa real-time özellikler çalışmaz

2. **Düşük**: Webpack dev server hatasını suppress et (Sorun 2)
   - Sadece console'da görünür
   - Uygulama işlevselliğini etkilemez
   - İsteğe bağlı

---

## Test Senaryoları

### Test 1: Development Ortamı (`datacop.datatem.local:3000`)
- WebSocket bağlantısı `ws://datacop.datatem.local:8000/ws` üzerinden çalışmalı
- Console'da "✅ WebSocket connected successfully!" görünmeli
- Heartbeat mesajları alınmalı

### Test 2: Production Ortamı (`datacop.datatem.local` veya `https://datacop.datatem.local`)
- WebSocket bağlantısı `wss://datacop.datatem.local/ws` üzerinden çalışmalı (Nginx proxy)
- Console'da "✅ WebSocket connected successfully!" görünmeli
- Heartbeat mesajları alınmalı

### Test 3: Localhost (`localhost:3000`)
- WebSocket bağlantısı `ws://localhost:8000/ws` üzerinden çalışmalı
- Console'da "✅ WebSocket connected successfully!" görünmeli

---

## Notlar

- DNS kaydı (`datacop.datatem.local`) var ve erişilebilir durumda
- Nginx proxy production ortamında çalışıyor
- Development ortamında webpack dev server port 3000'de çalışıyor
- Backend port 8000'de çalışıyor

---

## Tarih
- Oluşturulma: 2024-01-XX
- Durum: Plan hazır, uygulama bekliyor

