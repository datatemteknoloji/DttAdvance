# Phase 3.4 WebSocket Security - Test Senaryoları

## Test Tarihi: 2026-01-06
## DEBUG Mode: False (Production Mode)

---

## ✅ İMPLEMENT EDİLEN ÖZELLİKLER

### 1. WebSocket Rate Limiting (Redis-based)
- **Limit**: 30 mesaj/dakika/kullanıcı
- **Window**: 60 saniye
- **Storage**: Redis (sliding window)
- **Action**: Rate limit aşıldığında bağlantı kapanır

### 2. WebSocket Message Validation
- **Max Message Length**: 10KB
- **JSON Validation**: JSON mesajlar validate edilir
- **Malicious Pattern Detection**: `<script`, `javascript:`, `onerror=`, `onload=` pattern'leri tespit edilir
- **Action**: Invalid mesajlar reddedilir, error mesajı gönderilir

### 3. Connection Limit per User
- **Limit**: 5 bağlantı/kullanıcı
- **Action**: Limit aşıldığında yeni bağlantı reddedilir

### 4. WebSocket Authentication Hardening
- **Token Validation**: Token doğrulama iyileştirildi
- **Error Handling**: Authentication hatalarında uygun close code'lar
- **Logging**: Detaylı loglama

### 5. Origin Validation (Sıkı)
- **Validation**: Origin kontrolü sıkılaştırıldı
- **Action**: Invalid origin'den bağlantı reddedilir (1008 Policy Violation)

### 6. Heartbeat Timeout
- **Timeout**: 30 saniye
- **Action**: Timeout'ta heartbeat mesajı gönderilir

---

## 🔴 MANUEL TEST SENARYOLARI

### Test 1: WebSocket Connection with Valid Token
**Amaç**: Geçerli token ile WebSocket bağlantısı yapılabilmeli

**Adımlar**:
1. Browser'da login yapın
2. Developer Tools (F12) → Console tab
3. Token'ı alın: `localStorage.getItem('token')`
4. WebSocket bağlantısı yapın:
```javascript
const token = localStorage.getItem('token');
const ws = new WebSocket(`ws://192.168.1.64:8000/ws?token=${token}`);
ws.onopen = () => console.log('WebSocket connected');
ws.onmessage = (event) => console.log('Message:', event.data);
ws.onerror = (error) => console.error('Error:', error);
ws.onclose = (event) => console.log('Closed:', event.code, event.reason);
```

**Beklenen**:
- ✅ WebSocket bağlantısı başarılı
- ✅ `onopen` event tetiklenir
- ✅ Heartbeat mesajları alınır (30 saniyede bir)

---

### Test 2: WebSocket Connection without Token
**Amaç**: Token olmadan WebSocket bağlantısı reddedilmeli

**Adımlar**:
```javascript
const ws = new WebSocket('ws://192.168.1.64:8000/ws');
ws.onerror = (error) => console.error('Error:', error);
ws.onclose = (event) => console.log('Closed:', event.code, event.reason);
```

**Beklenen**:
- ✅ WebSocket bağlantısı reddedilir
- ✅ `onclose` event tetiklenir
- ✅ Close code: 400 (Bad Request)

---

### Test 3: WebSocket Connection with Invalid Token
**Amaç**: Geçersiz token ile WebSocket bağlantısı reddedilmeli

**Adımlar**:
```javascript
const ws = new WebSocket('ws://192.168.1.64:8000/ws?token=invalid_token_12345');
ws.onerror = (error) => console.error('Error:', error);
ws.onclose = (event) => console.log('Closed:', event.code, event.reason);
```

**Beklenen**:
- ✅ WebSocket bağlantısı reddedilir
- ✅ Close code: 1008 (Policy Violation)
- ✅ Reason: "Authentication failed"

---

### Test 4: Connection Limit per User (Max 5)
**Amaç**: Aynı kullanıcı ile maksimum 5 WebSocket bağlantısı yapılabilmeli

**Adımlar**:
1. Browser'da login yapın
2. Console'da 6 WebSocket bağlantısı yapın:
```javascript
const token = localStorage.getItem('token');
const connections = [];
for (let i = 0; i < 6; i++) {
    const ws = new WebSocket(`ws://192.168.1.64:8000/ws?token=${token}`);
    ws.onopen = () => console.log(`Connection ${i+1} opened`);
    ws.onclose = (event) => console.log(`Connection ${i+1} closed:`, event.code, event.reason);
    connections.push(ws);
}
```

**Beklenen**:
- ✅ İlk 5 bağlantı başarılı
- ✅ 6. bağlantı reddedilir
- ✅ Close code: 1008 (Policy Violation)
- ✅ Reason: "Connection limit exceeded"

---

### Test 5: Message Rate Limiting (30 messages/minute)
**Amaç**: 1 dakika içinde 31 mesaj gönderildiğinde rate limit hatası dönmeli

**Adımlar**:
1. WebSocket bağlantısı yapın
2. 31 mesaj gönderin (1 saniyede bir):
```javascript
const token = localStorage.getItem('token');
const ws = new WebSocket(`ws://192.168.1.64:8000/ws?token=${token}`);
ws.onopen = () => {
    console.log('Connected');
    // 31 mesaj gönder
    for (let i = 0; i < 31; i++) {
        setTimeout(() => {
            ws.send(JSON.stringify({type: 'test', data: {index: i}}));
            console.log(`Sent message ${i+1}`);
        }, i * 1000);
    }
};
ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    if (data.type === 'error') {
        console.error('Rate limit error:', data.data);
    }
};
ws.onclose = (event) => console.log('Closed:', event.code, event.reason);
```

**Beklenen**:
- ✅ İlk 30 mesaj başarılı
- ✅ 31. mesajdan sonra rate limit hatası
- ✅ Error mesajı: "Rate limit exceeded. Please slow down."
- ✅ Bağlantı kapanır (Close code: 1008)

---

### Test 6: Message Validation
**Amaç**: Invalid mesajlar (çok uzun, malicious pattern) reddedilmeli

**Adımlar**:
1. WebSocket bağlantısı yapın
2. Çok uzun mesaj gönderin (10KB+):
```javascript
const token = localStorage.getItem('token');
const ws = new WebSocket(`ws://192.168.1.64:8000/ws?token=${token}`);
ws.onopen = () => {
    // 10KB+ mesaj
    const longMessage = 'x'.repeat(10001);
    ws.send(longMessage);
};
ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    if (data.type === 'error') {
        console.error('Validation error:', data.data);
    }
};
```

3. Malicious pattern içeren mesaj gönderin:
```javascript
ws.send('<script>alert("xss")</script>');
```

**Beklenen**:
- ✅ Çok uzun mesaj reddedilir
- ✅ Error: "Message too long (max 10000 bytes)"
- ✅ Malicious pattern reddedilir
- ✅ Error: "Malicious pattern detected: <script"

---

### Test 7: Origin Validation
**Amaç**: Invalid origin'den WebSocket bağlantısı reddedilmeli

**Adımlar**:
1. Farklı bir origin'den (veya origin header'ı olmadan) WebSocket bağlantısı yapın
2. Browser console'dan test edin (origin kontrolü browser tarafından yapılır)

**Beklenen**:
- ✅ Invalid origin'den bağlantı reddedilir
- ✅ Close code: 1008 (Policy Violation)
- ✅ Reason: "Origin not allowed"

---

### Test 8: Heartbeat Timeout (30 seconds)
**Amaç**: 30 saniye mesaj gönderilmediğinde heartbeat mesajı gönderilmeli

**Adımlar**:
1. WebSocket bağlantısı yapın
2. 30 saniye mesaj göndermeyin
3. Heartbeat mesajlarını dinleyin:
```javascript
const token = localStorage.getItem('token');
const ws = new WebSocket(`ws://192.168.1.64:8000/ws?token=${token}`);
ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    if (data.type === 'heartbeat') {
        console.log('Heartbeat received:', new Date().toISOString());
    }
};
```

**Beklenen**:
- ✅ 30 saniyede bir heartbeat mesajı alınır
- ✅ Heartbeat mesajı: `{"type": "heartbeat", "data": {}}`

---

## Test Komutları (cURL - Sınırlı)

WebSocket testleri için cURL kullanmak zor olduğu için, sadece HTTP endpoint'lerini test edebiliriz:

### Test: WebSocket Endpoint (HTTP GET - Should fail)
```bash
curl -s -X GET http://192.168.1.64:8000/ws
```
**Beklenen**: 400 Bad Request veya 426 Upgrade Required

---

## Özet

### ✅ İmplement Edilen: 6/6
1. ✅ WebSocket Rate Limiting (Redis-based)
2. ✅ WebSocket Message Validation
3. ✅ Connection Limit per User
4. ✅ WebSocket Authentication Hardening
5. ✅ Origin Validation (Sıkı)
6. ✅ Heartbeat Timeout

### 🔴 Manuel Test Gereken: 8/8
1. 🔴 WebSocket Connection with Valid Token
2. 🔴 WebSocket Connection without Token
3. 🔴 WebSocket Connection with Invalid Token
4. 🔴 Connection Limit per User
5. 🔴 Message Rate Limiting
6. 🔴 Message Validation
7. 🔴 Origin Validation
8. 🔴 Heartbeat Timeout

---

## Notlar

1. **WebSocket Test Tools**: Browser console veya WebSocket client (örn: `wscat`, `websocat`) kullanın
2. **Rate Limiting**: Redis gerekli, Redis yoksa rate limiting devre dışı kalır (fail open)
3. **Connection Limit**: Kullanıcı başına maksimum 5 bağlantı
4. **Message Validation**: 10KB limit ve malicious pattern detection

---

## Sonuç

Phase 3.4 WebSocket Security başarıyla implement edildi. Tüm güvenlik özellikleri eklendi.

