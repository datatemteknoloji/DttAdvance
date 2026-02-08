# Chrome Extension Hataları - Çözüm Kılavuzu

## Sorun
Console'da şu hatalar görünüyor:
```
Unchecked runtime.lastError: Could not establish connection. Receiving end does not exist.
chrome-extension://difoiogjjojoaoomphldepapgpbgkhkb/all-frames.js:15
content-all.js:1
```

## Açıklama
Bu hatalar **Chrome tarayıcı eklentilerinden** kaynaklanıyor ve **uygulamamızla ilgili değildir**. 

### Neden Oluşur?
- Chrome eklentileri (reklam engelleyiciler, güvenlik eklentileri, çeviri eklentileri vb.)
- Eklentiler sayfayla iletişim kurmaya çalışıyor ama bağlantı kurulamıyor
- Bu, uygulamanın çalışmasını **etkilemez**

## Çözümler

### 1. Eklenti Hatalarını Gizle (Önerilen)
Console'da filtreleme yapın:
- Console'da filtre ikonuna tıklayın
- "Hide network" veya "Hide extension errors" seçeneğini işaretleyin
- Veya Console'da şu filtreyi kullanın: `-extension`

### 2. Incognito Modda Test
Chrome'da Ctrl+Shift+N (veya Cmd+Shift+N) ile incognito mod açın:
- Eklentiler genellikle incognito modda devre dışıdır
- Bu şekilde sadece uygulama hatalarını görürsünüz

### 3. Eklentileri Geçici Olarak Devre Dışı Bırak
1. Chrome → `chrome://extensions/`
2. Şüpheli eklentileri geçici olarak kapatın
3. Sayfayı yenileyin

### 4. Console Filtreleme (Kod ile)
Console'da şu komutu çalıştırın:
```javascript
// Extension hatalarını gizle
const originalError = console.error;
console.error = function(...args) {
  if (args[0] && typeof args[0] === 'string' && args[0].includes('extension')) {
    return; // Extension hatalarını gösterme
  }
  originalError.apply(console, args);
};
```

## Uygulama Hatalarını Kontrol Etme

### Gerçek Uygulama Hatalarını Görmek İçin:
1. Console'da filtreleme yapın: `-extension -chrome-extension`
2. Sadece uygulama kodundan gelen hataları göreceksiniz
3. Network tab'ında API isteklerini kontrol edin

### Test Komutları:
```bash
# Backend sağlık kontrolü
curl http://localhost:8000/health

# Frontend erişilebilirlik
curl http://localhost:3000

# Container logları
cd /datacop/docker
docker compose logs react-frontend --tail 50
```

## Sonuç
Bu hatalar **normaldir** ve **uygulamanın çalışmasını engellemez**. 
Eğer uygulama çalışmıyorsa, console'da extension hatalarını filtreleyerek gerçek hataları bulun.










