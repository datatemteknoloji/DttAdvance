# Phase 5: GitHub CI/CD Testing Checklist

## Özet
Bu dokümantasyon, Phase 5.1 (Dependency Vulnerability Scanning) için GitHub repository ve CI/CD workflow testlerini içerir. Bu testler şu an için sonraya bırakılmıştır ve daha sonra tamamlanacaktır.

---

## GitHub Repository Setup

### 1. GitHub Hesabı ve Repository Oluşturma
- [ ] GitHub hesabı oluştur (yoksa)
  - URL: https://github.com
  - Username: _______________
  
- [ ] GitHub'da yeni repository oluştur
  - Repository adı: `datacop-enterprise-platform` (veya tercih edilen isim)
  - Visibility: Private / Public (tercih edilen)
  - README ekleme: Hayır (zaten mevcut)
  - .gitignore ekleme: Hayır (zaten mevcut)
  - License ekleme: İsteğe bağlı

- [ ] Local repository'yi GitHub'a bağla
  ```bash
  git remote add origin https://github.com/USERNAME/REPO.git
  git branch -M main  # veya master
  git push -u origin main
  ```

### 2. Authentication Setup
- [ ] Personal Access Token (PAT) oluştur
  - GitHub → Settings → Developer settings → Personal access tokens → Tokens (classic)
  - Generate new token → "repo" permission → Generate
  - Token'ı güvenli bir yere kaydet: _______________

- [ ] SSH Key kullanımı (alternatif)
  - SSH key oluştur: `ssh-keygen -t ed25519 -C "email@example.com"`
  - Public key'i GitHub'a ekle: Settings → SSH and GPG keys

---

## CI/CD Workflow Testleri

### 3. Workflow Dosyasının GitHub'a Push Edilmesi
- [ ] Workflow dosyasını commit et (✅ YAPILDI: `4d75c9233`)
- [ ] GitHub'a push et
  ```bash
  git add .github/workflows/security-scan.yml
  git commit -m "Add GitHub Actions workflow for dependency scanning"
  git push origin main
  ```

- [ ] GitHub'da workflow dosyasının göründüğünü kontrol et
  - Repository → Actions sekmesi
  - Workflow dosyasının listelendiğini kontrol et

### 4. Manual Workflow Trigger Test
- [ ] GitHub UI'dan manuel workflow çalıştır
  - Actions → "Dependency Security Scan" → Run workflow → Run workflow
  
- [ ] Workflow'un başladığını kontrol et
  - Workflow run'ı gözlemle
  - Her job'un (frontend-scan, backend-scan, scan-summary) başladığını kontrol et

- [ ] Workflow sonuçlarını kontrol et
  - Frontend scan job'ının başarılı olduğunu kontrol et
  - Backend scan job'ının başarılı olduğunu kontrol et
  - Summary job'ının başarılı olduğunu kontrol et

### 5. PR Trigger Test
- [ ] Test branch'i oluştur
  ```bash
  git checkout -b test/dependency-scan
  ```

- [ ] Küçük bir değişiklik yap (örn: README'ye satır ekle)
  ```bash
  echo "# Test" >> README.md
  git add README.md
  git commit -m "Test: Trigger CI/CD workflow"
  git push origin test/dependency-scan
  ```

- [ ] GitHub'da PR oluştur
  - Repository → Pull requests → New pull request
  - Base: `main`, Compare: `test/dependency-scan`
  - PR aç

- [ ] PR'da workflow'un otomatik başladığını kontrol et
  - PR sayfasında "Checks" sekmesi
  - "Dependency Security Scan" workflow'unun başladığını kontrol et
  - Workflow'un tamamlanmasını bekle

- [ ] Workflow sonuçlarını kontrol et
  - Frontend scan sonucunu kontrol et
  - Backend scan sonucunu kontrol et
  - Summary sonucunu kontrol et
  - PR'ın merge edilebilir olduğunu kontrol et (vulnerability yoksa)

### 6. Push Trigger Test (Main Branch)
- [ ] Main branch'e direkt push test
  ```bash
  git checkout main
  echo "# Test Push" >> TEST.md
  git add TEST.md
  git commit -m "Test: Push trigger"
  git push origin main
  ```

- [ ] Workflow'un otomatik başladığını kontrol et
  - Actions sekmesinde workflow run'ı gözlemle
  - Push tetiklemesinin çalıştığını kontrol et

### 7. Vulnerability Detection Test

#### Senaryo 1: Vulnerability Yok (Başarılı)
- [ ] Mevcut dependency'lerde vulnerability olmadığını kontrol et
  - npm audit çalıştır: `npm audit` (frontend container'da)
  - pip-audit çalıştır: `pip-audit --requirement requirements.txt` (backend container'da)
  
- [ ] Workflow'un başarılı olduğunu kontrol et
  - Exit code: 0
  - Status: ✅ Success
  - Summary: "No vulnerabilities found"

#### Senaryo 2: Critical/High Vulnerability (Fail)
- [ ] Test için eski bir dependency ekle (critical vulnerability olan)
  - Frontend: `package.json`'a eski bir paket ekle (örn: `axios@1.0.0`)
  - Backend: `requirements.txt`'e eski bir paket ekle (critical vulnerability olan)
  
- [ ] Commit ve push et
  ```bash
  git add frontend/package.json backend/requirements.txt
  git commit -m "Test: Add vulnerable dependencies"
  git push origin test/vulnerability-test
  ```

- [ ] PR oluştur ve workflow'un fail ettiğini kontrol et
  - PR'da workflow'un ❌ Failed olduğunu kontrol et
  - Frontend scan job'ının fail ettiğini kontrol et
  - Backend scan job'ının fail ettiğini kontrol et
  - PR'ın merge edilemez olduğunu kontrol et

- [ ] Artifact'ları kontrol et
  - Workflow run → Artifacts
  - `npm-audit-report.txt` dosyasının oluşturulduğunu kontrol et
  - `pip-audit-report.txt` dosyasının oluşturulduğunu kontrol et

- [ ] Vulnerability detaylarını kontrol et
  - Artifact'ları indir ve incele
  - Critical/High severity vulnerabilities'in doğru tespit edildiğini kontrol et

- [ ] Test dependency'lerini temizle
  ```bash
  git checkout main
  git branch -D test/vulnerability-test
  ```

### 8. Artifact ve Report Kontrolleri
- [ ] Artifact'ların oluşturulduğunu kontrol et
  - Workflow run → Artifacts
  - `npm-audit-report` artifact'ının olduğunu kontrol et
  - `pip-audit-report` artifact'ının olduğunu kontrol et

- [ ] Artifact içeriğini kontrol et
  - npm-audit-report.txt: İnsan okunabilir format
  - npm-audit.json: JSON format
  - pip-audit-report.txt: İnsan okunabilir format
  - pip-audit.json: JSON format

- [ ] Artifact retention'ı kontrol et
  - Artifact'ların 30 gün saklandığını kontrol et (workflow'da tanımlı)

### 9. Summary Report Kontrolleri
- [ ] GitHub Actions Summary'yi kontrol et
  - Workflow run → Summary
  - "🔍 Dependency Security Scan Results" başlığının olduğunu kontrol et
  - Frontend scan sonuçlarının gösterildiğini kontrol et
  - Backend scan sonuçlarının gösterildiğini kontrol et

### 10. Workflow Performance Test
- [ ] Workflow süresini ölç
  - Frontend scan job süresi: _______________ (hedef: <2 dakika)
  - Backend scan job süresi: _______________ (hedef: <2 dakika)
  - Total workflow süresi: _______________ (hedef: <5 dakika)

- [ ] Concurrent job execution kontrol et
  - Frontend ve Backend job'larının paralel çalıştığını kontrol et
  - Summary job'ının önceki job'lar bittikten sonra çalıştığını kontrol et

---

## Integration Testleri

### 11. Real-World Scenario Test
- [ ] Yeni bir dependency ekleme senaryosu
  - Frontend'e yeni bir npm paketi ekle
  - Backend'e yeni bir pip paketi ekle
  - PR aç ve workflow'un çalıştığını kontrol et
  - Vulnerability varsa uyarı verdiğini kontrol et
  - Vulnerability yoksa PR'ın merge edilebilir olduğunu kontrol et

- [ ] Dependency update senaryosu
  - Mevcut bir dependency'i güncelle
  - PR aç ve workflow'un çalıştığını kontrol et
  - Güncelleme sonrası vulnerability durumunu kontrol et

### 12. Team Collaboration Test
- [ ] Başka bir kullanıcı rolüyle test (eğer mümkünse)
  - Farklı bir GitHub kullanıcısı ile PR aç
  - Workflow'un çalıştığını kontrol et
  - Sonuçların herkese görünür olduğunu kontrol et

---

## Notlar ve Sorunlar

### Test Sırasında Karşılaşılan Sorunlar
- [ ] Sorun 1: _______________
  - Çözüm: _______________
  
- [ ] Sorun 2: _______________
  - Çözüm: _______________

### İyileştirme Önerileri
- [ ] _______________
- [ ] _______________

---

## Test Sonuçları Özeti

### Test Durumu
- Toplam Test: _______________
- Başarılı: _______________
- Başarısız: _______________
- Sonuç: ✅ PASS / ❌ FAIL

### Test Tarihi
- Başlangıç: _______________
- Bitiş: _______________
- Süre: _______________ dakika

### Test Yapan
- İsim: _______________
- Tarih: _______________

---

## Sonraki Adımlar

### Tamamlandıktan Sonra
1. Test sonuçlarını dokümante et
2. Sorunları çöz (varsa)
3. Workflow'u production'a hazır hale getir
4. Ekibinize workflow kullanımını anlat
5. Phase 5.2'ye geç (Penetration Testing)

---

## Referanslar

### İlgili Dosyalar
- Script: `scripts/check-dependencies.sh`
- Workflow: `.github/workflows/security-scan.yml`
- Phase 5 Plan: `comprehensive_security_hardening_-_final_15388c5.plan.md`

### İlgili Dokümantasyon
- GitHub Actions: https://docs.github.com/en/actions
- npm audit: https://docs.npmjs.com/cli/v8/commands/npm-audit
- pip-audit: https://pypi.org/project/pip-audit/

