# IIS sunucusunda çalıştırılacak test scripti
Write-Host "Testing connectivity from IIS server..." -ForegroundColor Cyan

# Backend test
Write-Host "`nTesting Backend (localhost:8000)..." -ForegroundColor Yellow
try {
    $backendResponse = Invoke-WebRequest -Uri "http://localhost:8000/api/v1/auth/login" -Method POST -Body '{"username":"test","password":"test"}' -ContentType "application/json" -ErrorAction Stop
    Write-Host "✓ Backend is accessible" -ForegroundColor Green
} catch {
    Write-Host "✗ Backend is NOT accessible: $($_.Exception.Message)" -ForegroundColor Red
}

# Frontend test
Write-Host "`nTesting Frontend (localhost:3000)..." -ForegroundColor Yellow
try {
    $frontendResponse = Invoke-WebRequest -Uri "http://localhost:3000" -ErrorAction Stop
    Write-Host "✓ Frontend is accessible" -ForegroundColor Green
} catch {
    Write-Host "✗ Frontend is NOT accessible: $($_.Exception.Message)" -ForegroundColor Red
}

# IIS site test
Write-Host "`nTesting IIS Site (http://datacop.datatem.local)..." -ForegroundColor Yellow
try {
    $iisResponse = Invoke-WebRequest -Uri "http://datacop.datatem.local" -ErrorAction Stop
    Write-Host "✓ IIS site is accessible" -ForegroundColor Green
    Write-Host "  Status Code: $($iisResponse.StatusCode)" -ForegroundColor Cyan
} catch {
    Write-Host "✗ IIS site is NOT accessible: $($_.Exception.Message)" -ForegroundColor Red
}

Write-Host "`nTest completed!" -ForegroundColor Cyan


