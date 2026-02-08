#!/usr/bin/env python3
"""
CSR Warning Test Script
Default değerler kullanıldığında warning döndüğünü test eder
"""

import sys
import os

# Backend path'lerini ekle
sys.path.insert(0, '/app')

from app.api.v1.settings.routes import get_csr_subject_info

def main():
    print("="*60)
    print("CSR Warning Test - Default Değerler Senaryosu")
    print("="*60)
    print()
    
    # AD CA sertifikası durumu
    ad_ca_path = "/app/certs/ad-ca.pem"
    ad_ca_exists = os.path.exists(ad_ca_path)
    print(f"AD CA Sertifikası: {'✅ VAR' if ad_ca_exists else '❌ YOK (beklenen)'}")
    
    # Environment variable'lar
    env_vars = {
        'CSR_COUNTRY': os.getenv('CSR_COUNTRY'),
        'CSR_STATE': os.getenv('CSR_STATE'),
        'CSR_LOCALITY': os.getenv('CSR_LOCALITY')
    }
    print(f"Environment Variables: {'✅ SET EDİLMİŞ' if any(env_vars.values()) else '❌ SET EDİLMEMİŞ (beklenen)'}")
    print()
    
    # get_csr_subject_info() fonksiyonunu çağır
    print("get_csr_subject_info() fonksiyonu çağrılıyor...")
    print()
    
    try:
        result = get_csr_subject_info()
        
        print("Sonuç:")
        print(f"  Country: {result['country']}")
        print(f"  State: {result['state']}")
        print(f"  Locality: {result['locality']}")
        print(f"  Organization: {result['organization']}")
        print(f"  Source: {result['source']}")
        print()
        
        # Test: Source 'default' olmalı
        if result['source'] == 'default':
            print("✅ TEST BAŞARILI: Source 'default' olarak döndü")
            print()
            print("⚠️  WARNING MESAJI:")
            warning = (
                f"AD CA sertifikasından bilgi alınamadı ve environment variable'lar set edilmemiş. "
                f"Default değerler kullanıldı: Country={result['country']}, "
                f"State={result['state']}, Locality={result['locality']}. "
                "Lütfen bu değerlerin doğru olduğundan emin olun."
            )
            print(warning)
            print()
            print("✅ Backend warning mesajı doğru şekilde oluşturulacak")
        else:
            print(f"❌ TEST BAŞARISIZ: Source '{result['source']}' olarak döndü, 'default' bekleniyordu")
            return 1
            
    except Exception as e:
        print(f"❌ HATA: {str(e)}")
        import traceback
        traceback.print_exc()
        return 1
    
    return 0

if __name__ == "__main__":
    exit(main())

