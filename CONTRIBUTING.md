# Katkıda Bulunma Rehberi

DttAdvance Enterprise Platform'a katkıda bulunmak için bu rehberi takip edin.

## 🚀 Başlangıç

### 1. Repository'yi Clone Edin

```bash
git clone https://github.com/datatemteknoloji/DttAdvance.git
cd DttAdvance
```

### 2. Remote'u Ayarlayın

```bash
git remote add upstream https://github.com/datatemteknoloji/DttAdvance.git
```

## 🌿 Branch Strategy

### Branch Türleri

- **main**: Production branch (sadece release'ler için)
- **develop**: Staging/development branch (ana geliştirme branch'i)
- **feature/VM-XXX-description**: Yeni özellikler
- **hotfix/VM-XXX-description**: Acil production düzeltmeleri

### Branch Oluşturma

```bash
# develop'i güncel tutun
git checkout develop
git pull origin develop

# Yeni feature branch oluştur
git checkout -b feature/VM-123-add-new-feature

# Veya hotfix için
git checkout main
git pull origin main
git checkout -b hotfix/VM-789-critical-fix
```

## 💻 Geliştirme Süreci

### 1. Kod Yazma

- Kod standartlarına uyun (PEP 8 for Python, ESLint for TypeScript)
- Yorumlar ekleyin (özellikle karmaşık mantık için)
- Test yazın (mümkünse)

### 2. Commit Mesajları

Format: `[VM-XXX] Kısa açıklama`

Örnekler:
```
[VM-123] Add user authentication endpoint
[VM-456] Fix memory leak in VM sync process
[VM-789] Update documentation for new API
```

### 3. Push ve Pull Request

```bash
# Değişikliklerinizi commit edin
git add .
git commit -m "[VM-123] Add new feature"

# GitHub'a push edin
git push origin feature/VM-123-add-new-feature

# GitHub web UI'dan Pull Request oluşturun
```

### 4. Pull Request Checklist

- [ ] Kod kendi kendini review etti
- [ ] Testler eklendi/güncellendi
- [ ] Tüm testler geçiyor
- [ ] Linting hataları yok
- [ ] Dokümantasyon güncellendi (gerekirse)
- [ ] CHANGELOG.md güncellendi (gerekirse)
- [ ] PR açıklaması dolduruldu

## 🧪 Testing

### Backend Tests

```bash
cd backend
pytest
```

### Frontend Tests

```bash
cd frontend
npm test
```

### E2E Tests

```bash
cd frontend
npm run test:e2e
```

## 📝 Code Review

- Tüm PR'lar en az 1 kişi tarafından review edilmelidir
- Review sırasında yapıcı geri bildirim verin
- Onaylandıktan sonra squash merge yapılır

## 🔄 Merge Süreci

1. PR onaylandıktan sonra **squash merge** yapılır
2. Feature branch silinir (otomatik veya manuel)
3. `develop` branch'e merge edilir
4. CI/CD pipeline çalışır

## 🐛 Bug Report

Bug bulduysanız:

1. GitHub Issues'da yeni issue oluşturun
2. Başlık: `[BUG] Kısa açıklama`
3. Açıklama:
   - Ne oldu?
   - Ne olması gerekiyordu?
   - Adımlar (reproduce etmek için)
   - Environment (OS, browser, vb.)

## ✨ Feature Request

Yeni özellik önerisi:

1. GitHub Issues'da yeni issue oluşturun
2. Başlık: `[FEATURE] Kısa açıklama`
3. Açıklama:
   - Özellik ne yapmalı?
   - Neden gerekli?
   - Kullanım senaryoları

## 📚 Dokümantasyon

- Kod değişiklikleri dokümantasyon gerektiriyorsa güncelleyin
- README.md, API docs, inline comments
- Yeni endpoint'ler için API dokümantasyonu ekleyin

## 🔒 Güvenlik

- `.env` dosyalarını asla commit etmeyin
- Secret'ları hardcode etmeyin
- License private key'lerini asla commit etmeyin
- Güvenlik açığı bulduysanız: **ASLA public issue açmayın**, direkt maintainer'a ulaşın

## ❓ Sorular?

Sorularınız için GitHub Discussions kullanın veya issue açın.

