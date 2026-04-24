#!/bin/bash
# AD CA Sertifikasını Test Öncesi Haline Geri Yükleme Scripti

echo "AD CA sertifikasını geri yüklüyor..."

# Backup dosyasının varlığını kontrol et
if docker exec fastapi-backend test -f /app/certs/ad-ca.pem.backup; then
    echo "✓ Backup dosyası bulundu"
    
    # Sertifikayı geri yükle
    docker exec fastapi-backend mv /app/certs/ad-ca.pem.backup /app/certs/ad-ca.pem
    
    if [ $? -eq 0 ]; then
        echo "✓ AD CA sertifikası başarıyla geri yüklendi"
        
        # Dosya boyutunu kontrol et
        FILE_SIZE=$(docker exec fastapi-backend stat -c%s /app/certs/ad-ca.pem)
        echo "  Dosya boyutu: $FILE_SIZE bytes"
        
        if [ "$FILE_SIZE" -gt 100 ]; then
            echo "✓ Sertifika içeriği doğru görünüyor"
        else
            echo "⚠ Uyarı: Dosya boyutu beklenenden küçük, kontrol edin"
        fi
    else
        echo "✗ HATA: Sertifika geri yüklenirken hata oluştu"
        exit 1
    fi
else
    echo "✗ HATA: Backup dosyası bulunamadı: /app/certs/ad-ca.pem.backup"
    echo "  Lütfen manuel olarak kontrol edin"
    exit 1
fi

echo ""
echo "AD CA sertifikası başarıyla geri yüklendi. Test ortamı temizlendi."


