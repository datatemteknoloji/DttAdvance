#!/bin/sh
set -e

# Dinamik memory detection ve Node.js heap size ayarlama
# Docker container'ın memory limit'ini okuyup, Node.js heap size'ını buna göre ayarlar

detect_memory_limit() {
    local memory_limit_bytes
    
    # Docker container memory limit'ini oku (cgroup v2 için)
    if [ -f /sys/fs/cgroup/memory.max ]; then
        memory_limit_bytes=$(cat /sys/fs/cgroup/memory.max 2>/dev/null || echo "")
    # cgroup v1 için
    elif [ -f /sys/fs/cgroup/memory/memory.limit_in_bytes ]; then
        memory_limit_bytes=$(cat /sys/fs/cgroup/memory/memory.limit_in_bytes 2>/dev/null || echo "")
    fi
    
    # Eğer limit yoksa veya "max" ise, host memory'sini kullan
    if [ -z "$memory_limit_bytes" ] || [ "$memory_limit_bytes" = "max" ] || [ "$memory_limit_bytes" = "9223372036854771712" ]; then
        # Host memory'sini /proc/meminfo'dan oku
        if [ -f /proc/meminfo ]; then
            memory_limit_bytes=$(grep MemTotal /proc/meminfo | awk '{print $2 * 1024}')
        else
            # Fallback: 2GB varsayalım
            memory_limit_bytes=2147483648
        fi
    fi
    
    # Memory limit'i MB'ye çevir
    local memory_limit_mb=$((memory_limit_bytes / 1024 / 1024))
    
    # Node.js heap size'ını memory'nin %75'i kadar ayarla (webpack için yeterli)
    # Minimum 512MB, maksimum 4GB (Node.js default max heap size)
    local heap_size_mb=$((memory_limit_mb * 75 / 100))
    
    if [ $heap_size_mb -lt 512 ]; then
        heap_size_mb=512
    elif [ $heap_size_mb -gt 4096 ]; then
        heap_size_mb=4096
    fi
    
    echo "$heap_size_mb"
}

# Memory limit'ini algıla ve heap size'ı hesapla
HEAP_SIZE_MB=$(detect_memory_limit)

# NODE_OPTIONS environment variable'ını set et
export NODE_OPTIONS="--max-old-space-size=${HEAP_SIZE_MB}"

echo "Detected container memory limit: ~$((HEAP_SIZE_MB * 100 / 75))MB"
echo "Setting Node.js heap size to: ${HEAP_SIZE_MB}MB"
echo "NODE_OPTIONS=${NODE_OPTIONS}"

# npm start'ı çalıştır
exec npm start

