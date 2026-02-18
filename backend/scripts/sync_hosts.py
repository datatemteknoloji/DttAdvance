#!/usr/bin/env python3
"""
Host sistem /etc/hosts dosyasını okuyup container /etc/hosts'a ekler.
Bu sayede DNS kaydı olmayan hostname'ler de çözümlenebilir.
"""
import os
import re

def sync_hosts_from_host_system():
    """Host sistemdeki /etc/hosts dosyasını okuyup container'a ekle"""
    host_hosts_file = "/etc/hosts"  # Mount edilen host /etc/hosts (docker-compose.yml'de /etc/hosts:/etc/hosts:ro)
    container_hosts_file = "/etc/hosts"
    
    if not os.path.exists(host_hosts_file):
        print("ℹ️  Host /etc/hosts dosyası bulunamadı, atlaniyor...")
        return
    
    try:
        # Host /etc/hosts'u oku
        with open(host_hosts_file, 'r') as f:
            host_lines = f.readlines()
        
        # Container /etc/hosts'u oku
        with open(container_hosts_file, 'r') as f:
            container_lines = f.readlines()
        
        # Eklenecek satırları bul (sadece vCenter ile ilgili olanlar)
        new_entries = []
        marker = "# === Synced from host /etc/hosts ==="
        
        for line in host_lines:
            line = line.strip()
            # Boş satırları ve comment'leri atla
            if not line or line.startswith('#'):
                continue
            
            # vcenter, esxi veya vmware içeren satırları al
            if any(keyword in line.lower() for keyword in ['vcenter', 'esxi', 'vmware']):
                # IP ve hostname'leri parse et
                parts = line.split()
                if len(parts) >= 2:
                    ip = parts[0]
                    hostnames = parts[1:]
                    # IP adresi formatı kontrolü
                    if re.match(r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$', ip):
                        new_entries.append(line)
        
        if not new_entries:
            print("ℹ️  Host /etc/hosts'ta vCenter/ESXi kaydı bulunamadı")
            return
        
        # Container /etc/hosts'tan eski marker'ı ve altındaki satırları temizle
        cleaned_lines = []
        skip_until_end = False
        for line in container_lines:
            if marker in line:
                skip_until_end = True
            if not skip_until_end:
                cleaned_lines.append(line)
        
        # Yeni entry'leri ekle
        with open(container_hosts_file, 'w') as f:
            # Mevcut satırları yaz
            for line in cleaned_lines:
                f.write(line)
            
            # Yeni entry'leri ekle
            f.write(f"\n{marker}\n")
            for entry in new_entries:
                f.write(f"{entry}\n")
        
        print(f"✅ Host /etc/hosts'tan {len(new_entries)} kayıt container'a eklendi:")
        for entry in new_entries:
            print(f"   {entry}")
    
    except Exception as e:
        print(f"⚠️  /etc/hosts sync hatası: {e}")

if __name__ == "__main__":
    sync_hosts_from_host_system()


