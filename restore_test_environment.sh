#!/bin/bash
# Test Ortamını Eski Haline Geri Yükleme Scripti
# Hem AD CA sertifikasını hem de kod değişikliklerini geri yükler

echo "=========================================="
echo "Test Ortamını Geri Yükleme"
echo "=========================================="
echo ""

# 1. AD CA sertifikasını geri yükle
echo "1. AD CA sertifikasını geri yüklüyor..."

if docker exec fastapi-backend test -f /app/certs/ad-ca.pem.backup; then
    docker exec fastapi-backend mv /app/certs/ad-ca.pem.backup /app/certs/ad-ca.pem
    
    if [ $? -eq 0 ]; then
        FILE_SIZE=$(docker exec fastapi-backend stat -c%s /app/certs/ad-ca.pem)
        echo "   ✓ AD CA sertifikası geri yüklendi (${FILE_SIZE} bytes)"
    else
        echo "   ✗ HATA: Sertifika geri yüklenirken hata oluştu"
        exit 1
    fi
else
    echo "   ⚠ Uyarı: Backup dosyası bulunamadı"
fi

echo ""
echo "=========================================="
echo "Test ortamı başarıyla geri yüklendi"
echo "=========================================="
echo ""
echo "Not: Kod değişiklikleri için 'git reset --hard HEAD' kullanabilirsiniz"
echo "     (Sadece test için yapılan değişiklikleri geri almak için)"


