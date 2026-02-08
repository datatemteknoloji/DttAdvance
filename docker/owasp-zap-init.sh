#!/bin/bash
# OWASP ZAP Init Script
# Bu script ZAP'ı başlatır ve API erişim kontrolünü devre dışı bırakır

set -e

ZAP_PORT=${ZAP_PORT:-8090}
ZAP_HOST=${ZAP_HOST:-0.0.0.0}
MAX_WAIT=60  # Maksimum bekleme süresi (saniye)
WAIT_INTERVAL=2  # Her kontrol arasında bekleme süresi (saniye)

echo "[ZAP Init] Starting OWASP ZAP in daemon mode..."

# ZAP'ı daemon modunda başlat
# API key'i devre dışı bırak ve tüm IP'lere izin ver
zap.sh -daemon -port ${ZAP_PORT} -host ${ZAP_HOST} \
    -config api.disablekey=true \
    -config api.addrs.addr.name=.* \
    -config api.addrs.addr.regex=true &

ZAP_PID=$!
echo "[ZAP Init] ZAP started with PID: ${ZAP_PID}"

# ZAP'ın başlamasını bekle
echo "[ZAP Init] Waiting for ZAP to be ready..."
WAIT_COUNT=0
while [ ${WAIT_COUNT} -lt ${MAX_WAIT} ]; do
    if curl -s -f "http://localhost:${ZAP_PORT}/JSON/core/view/version/" > /dev/null 2>&1; then
        echo "[ZAP Init] ZAP is ready!"
        break
    fi
    echo "[ZAP Init] Waiting for ZAP... (${WAIT_COUNT}/${MAX_WAIT}s)"
    sleep ${WAIT_INTERVAL}
    WAIT_COUNT=$((WAIT_COUNT + WAIT_INTERVAL))
done

if [ ${WAIT_COUNT} -ge ${MAX_WAIT} ]; then
    echo "[ZAP Init] WARNING: ZAP did not become ready within ${MAX_WAIT} seconds"
    echo "[ZAP Init] Continuing anyway..."
fi

# API erişim kontrolünü devre dışı bırak
echo "[ZAP Init] Disabling API access control via API..."

# API üzerinden erişim kontrolünü devre dışı bırak
# Önce mevcut permitted addresses'leri temizle
curl -s "http://localhost:${ZAP_PORT}/JSON/core/action/removeAllPermittedAddresses/" > /dev/null 2>&1 || true
sleep 1

# Tüm IP'lere izin ver (regex pattern: .*)
# OWASP ZAP API'de permitted address eklemek için doğru endpoint'i kullan
PERMIT_RESULT=$(curl -s -X POST "http://localhost:${ZAP_PORT}/JSON/core/action/addPermittedAddresses/?regex=.*" 2>&1 || echo "ERROR")

if echo "${PERMIT_RESULT}" | grep -q "OK\|Result"; then
    echo "[ZAP Init] API access control disabled successfully via API"
else
    echo "[ZAP Init] Config parameters should handle API access control (api.addrs.addr.name=.*)"
    echo "[ZAP Init] API response: ${PERMIT_RESULT}"
fi

# API durumunu kontrol et
echo "[ZAP Init] Verifying API access..."
VERSION_RESULT=$(curl -s "http://localhost:${ZAP_PORT}/JSON/core/view/version/" 2>&1 || echo "ERROR")

if echo "${VERSION_RESULT}" | grep -q "version"; then
    VERSION=$(echo "${VERSION_RESULT}" | grep -o '"version":"[^"]*"' | cut -d'"' -f4 || echo "unknown")
    echo "[ZAP Init] ZAP API is accessible, version: ${VERSION}"
else
    echo "[ZAP Init] WARNING: Could not verify API access: ${VERSION_RESULT}"
fi

echo "[ZAP Init] Initialization complete. ZAP is running in daemon mode."
echo "[ZAP Init] PID: ${ZAP_PID}"

# ZAP process'ini foreground'da tut (container'ın kapanmaması için)
wait ${ZAP_PID}

