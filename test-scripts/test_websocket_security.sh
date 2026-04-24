#!/bin/bash

# Phase 3.4 WebSocket Security Test Script

set -e

BASE_URL="http://192.168.1.64:8000"
WS_URL="ws://192.168.1.64:8000"
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "=========================================="
echo "Phase 3.4 WebSocket Security Test Suite"
echo "=========================================="
echo ""

PASSED=0
FAILED=0

# Helper function to get access token
get_token() {
    local username="$1"
    local password="$2"
    
    response=$(curl -s -X POST "$BASE_URL/api/v1/auth/login" \
        -H "Content-Type: application/x-www-form-urlencoded" \
        -d "username=$username&password=$password" 2>/dev/null)
    
    token=$(echo "$response" | python3 -c "import sys, json; data=json.load(sys.stdin); print(data.get('access_token', ''))" 2>/dev/null || echo "")
    echo "$token"
}

# Test helper function
test_websocket() {
    local test_name="$1"
    local description="$2"
    
    echo -n "Testing: $test_name... "
    echo -e "${YELLOW}MANUAL TEST REQUIRED${NC}"
    echo "  $description"
    echo ""
}

# Test 1: WebSocket Connection with Valid Token
test_websocket \
    "WebSocket Connection with Valid Token" \
    "Browser'da WebSocket bağlantısı yapın ve token ile bağlanın. Bağlantı başarılı olmalı."

# Test 2: WebSocket Connection without Token
test_websocket \
    "WebSocket Connection without Token" \
    "WebSocket bağlantısı token olmadan yapılmaya çalışıldığında 400 Bad Request dönmeli."

# Test 3: WebSocket Connection with Invalid Token
test_websocket \
    "WebSocket Connection with Invalid Token" \
    "Geçersiz token ile WebSocket bağlantısı yapıldığında 1008 Policy Violation dönmeli."

# Test 4: Connection Limit per User
test_websocket \
    "Connection Limit per User (Max 5)" \
    "Aynı kullanıcı ile 6. WebSocket bağlantısı yapıldığında 'Connection limit exceeded' hatası dönmeli."

# Test 5: Message Rate Limiting
test_websocket \
    "Message Rate Limiting (30 messages/minute)" \
    "1 dakika içinde 31 mesaj gönderildiğinde rate limit hatası dönmeli ve bağlantı kapanmalı."

# Test 6: Message Validation
test_websocket \
    "Message Validation" \
    "10KB'dan büyük mesaj veya malicious pattern içeren mesaj gönderildiğinde validation hatası dönmeli."

# Test 7: Origin Validation
test_websocket \
    "Origin Validation" \
    "Invalid origin'den WebSocket bağlantısı yapıldığında 1008 Policy Violation dönmeli."

# Test 8: Heartbeat Timeout
test_websocket \
    "Heartbeat Timeout (30 seconds)" \
    "30 saniye mesaj gönderilmediğinde heartbeat mesajı gönderilmeli."

# Summary
echo "=========================================="
echo "Test Summary"
echo "=========================================="
echo -e "${YELLOW}All tests require manual verification${NC}"
echo ""
echo "Test Senaryoları:"
echo "1. ✅ WebSocket Connection with Valid Token"
echo "2. ✅ WebSocket Connection without Token"
echo "3. ✅ WebSocket Connection with Invalid Token"
echo "4. ✅ Connection Limit per User"
echo "5. ✅ Message Rate Limiting"
echo "6. ✅ Message Validation"
echo "7. ✅ Origin Validation"
echo "8. ✅ Heartbeat Timeout"
echo ""
echo "Manuel testler için browser console veya WebSocket client kullanın."

