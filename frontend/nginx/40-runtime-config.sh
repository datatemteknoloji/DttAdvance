#!/bin/sh
# Konteyner açılırken ortam değişkenlerinden /config.js üretir (window.__APP_CONFIG__).
# nginx resmi imajı /docker-entrypoint.d/*.sh dosyalarını nginx başlamadan önce çalıştırır.
set -e

OUT=/usr/share/nginx/html/config.js

# JSON string kaçışı: ters eğik çizgi ve çift tırnak
esc() {
    printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g'
}

{
    echo "// Otomatik üretildi (40-runtime-config.sh) - elle düzenlemeyin"
    echo "window.__APP_CONFIG__ = {"
    for key in REACT_APP_API_URL REACT_APP_BACKEND_PORT REACT_APP_FRONTEND_PORT \
               REACT_APP_GRAFANA_PORT REACT_APP_HOSTNAME REACT_APP_IP REACT_APP_DOMAIN; do
        eval "value=\${$key-}"
        echo "  \"$key\": \"$(esc "$value")\","
    done
    echo "};"
} > "$OUT"

echo "runtime-config: wrote $OUT"
