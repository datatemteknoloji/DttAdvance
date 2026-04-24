#!/bin/bash

# Phase 3.1 CSRF Protection Test Script
# Double Submit Cookie Pattern Test

set -e

BASE_URL="http://192.168.1.64:8000"
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "=========================================="
echo "Phase 3.1 CSRF Protection Test Suite"
echo "=========================================="
echo ""

PASSED=0
FAILED=0

# Test helper function
test_csrf() {
    local test_name="$1"
    local method="$2"
    local endpoint="$3"
    local cookies="$4"
    local headers="$5"
    local expected_status="$6"
    local expected_key="$7"
    local expected_value="$8"
    
    echo -n "Testing: $test_name... "
    
    # Build curl command
    CURL_CMD="curl -s -w \"\n%{http_code}\" -X $method \"$BASE_URL$endpoint\""
    
    if [ -n "$cookies" ]; then
        CURL_CMD="$CURL_CMD -H \"Cookie: $cookies\""
    fi
    
    if [ -n "$headers" ]; then
        CURL_CMD="$CURL_CMD -H \"$headers\""
    fi
    
    # Execute curl command
    response=$(eval $CURL_CMD 2>/dev/null)
    http_code=$(echo "$response" | tail -n1)
    body=$(echo "$response" | sed '$d')
    
    # Check HTTP status code
    if [ "$http_code" != "$expected_status" ]; then
        echo -e "${RED}FAILED${NC}"
        echo "  Expected status: $expected_status, Got: $http_code"
        echo "  Response: $body"
        FAILED=$((FAILED + 1))
        return 1
    fi
    
    # Check if response is valid JSON (if not empty)
    if [ -n "$body" ] && ! echo "$body" | python3 -m json.tool > /dev/null 2>&1; then
        # Not JSON, might be HTML or plain text - that's OK for some endpoints
        if [ "$expected_status" = "200" ] || [ "$expected_status" = "403" ]; then
            # OK for 200 or 403
            :
        else
            echo -e "${RED}FAILED${NC}"
            echo "  Response is not valid JSON: $body"
            FAILED=$((FAILED + 1))
            return 1
        fi
    fi
    
    # Check for expected key in JSON response
    if [ -n "$expected_key" ] && [ -n "$body" ] && echo "$body" | python3 -m json.tool > /dev/null 2>&1; then
        if ! echo "$body" | python3 -c "import sys, json; data=json.load(sys.stdin); sys.exit(0 if '$expected_key' in data else 1)" 2>/dev/null; then
            echo -e "${RED}FAILED${NC}"
            echo "  Expected key '$expected_key' not found in response"
            echo "  Response: $body"
            FAILED=$((FAILED + 1))
            return 1
        fi
        
        # Check expected value if provided
        if [ -n "$expected_value" ]; then
            actual_value=$(echo "$body" | python3 -c "import sys, json; data=json.load(sys.stdin); print(data.get('$expected_key', ''))")
            if [[ "$actual_value" != *"$expected_value"* ]]; then
                echo -e "${RED}FAILED${NC}"
                echo "  Expected '$expected_key' to contain '$expected_value', Got: '$actual_value'"
                echo "  Response: $body"
                FAILED=$((FAILED + 1))
                return 1
            fi
        fi
    fi
    
    echo -e "${GREEN}PASSED${NC}"
    PASSED=$((PASSED + 1))
    return 0
}

# Test 1: GET request - CSRF token cookie should be set
echo "=== Test 1: GET Request - CSRF Token Cookie ==="

# Make GET request and capture cookies
response=$(curl -s -c /tmp/cookies.txt -X GET "$BASE_URL/health" 2>/dev/null)
csrf_token=$(grep "X-CSRF-Token" /tmp/cookies.txt | awk '{print $7}' || echo "")

if [ -n "$csrf_token" ]; then
    echo -e "CSRF token cookie set: ${GREEN}PASSED${NC}"
    echo "  Token: ${csrf_token:0:20}..."
    PASSED=$((PASSED + 1))
else
    echo -e "CSRF token cookie set: ${RED}FAILED${NC}"
    FAILED=$((FAILED + 1))
fi

echo ""

# Test 2: POST request with valid CSRF token
echo "=== Test 2: POST Request with Valid CSRF Token ==="

if [ -n "$csrf_token" ]; then
    test_csrf \
        "POST with valid CSRF token" \
        "POST" \
        "/api/v1/auth/login" \
        "X-CSRF-Token=$csrf_token" \
        "X-CSRF-Token: $csrf_token" \
        "422" \
        "detail" \
        ""
else
    echo -e "${YELLOW}SKIPPED${NC} (No CSRF token from previous test)"
fi

echo ""

# Test 3: POST request without CSRF token
echo "=== Test 3: POST Request without CSRF Token ==="

test_csrf \
    "POST without CSRF token" \
    "POST" \
    "/api/v1/auth/login" \
    "" \
    "" \
    "403" \
    "detail" \
    "CSRF token"

echo ""

# Test 4: POST request with CSRF token in cookie only (no header)
echo "=== Test 4: POST Request with CSRF Token in Cookie Only ==="

if [ -n "$csrf_token" ]; then
    test_csrf \
        "POST with CSRF token in cookie only" \
        "POST" \
        "/api/v1/auth/login" \
        "X-CSRF-Token=$csrf_token" \
        "" \
        "403" \
        "detail" \
        "CSRF token header"
else
    echo -e "${YELLOW}SKIPPED${NC} (No CSRF token from previous test)"
fi

echo ""

# Test 5: POST request with CSRF token in header only (no cookie)
echo "=== Test 5: POST Request with CSRF Token in Header Only ==="

if [ -n "$csrf_token" ]; then
    test_csrf \
        "POST with CSRF token in header only" \
        "POST" \
        "/api/v1/auth/login" \
        "" \
        "X-CSRF-Token: $csrf_token" \
        "403" \
        "detail" \
        "CSRF token cookie"
else
    echo -e "${YELLOW}SKIPPED${NC} (No CSRF token from previous test)"
fi

echo ""

# Test 6: POST request with CSRF token mismatch
echo "=== Test 6: POST Request with CSRF Token Mismatch ==="

if [ -n "$csrf_token" ]; then
    # Use different token in header
    wrong_token="wrong_token_12345"
    test_csrf \
        "POST with CSRF token mismatch" \
        "POST" \
        "/api/v1/auth/login" \
        "X-CSRF-Token=$csrf_token" \
        "X-CSRF-Token: $wrong_token" \
        "403" \
        "detail" \
        "CSRF token mismatch"
else
    echo -e "${YELLOW}SKIPPED${NC} (No CSRF token from previous test)"
fi

echo ""

# Test 7: Safe methods (GET, HEAD, OPTIONS) - should skip CSRF check
echo "=== Test 7: Safe Methods - Skip CSRF Check ==="

test_csrf \
    "GET request (safe method)" \
    "GET" \
    "/health" \
    "" \
    "" \
    "200" \
    "status" \
    "healthy"

test_csrf \
    "OPTIONS request (safe method)" \
    "OPTIONS" \
    "/health" \
    "" \
    "" \
    "200" \
    "" \
    ""

echo ""

# Test 8: Invalid origin test (if possible)
echo "=== Test 8: Invalid Origin Test ==="
echo "  (Skipped - requires specific origin header setup)"
echo ""

# Cleanup
rm -f /tmp/cookies.txt

# Summary
echo "=========================================="
echo "Test Summary"
echo "=========================================="
echo -e "${GREEN}Passed: $PASSED${NC}"
echo -e "${RED}Failed: $FAILED${NC}"
echo ""

if [ $FAILED -eq 0 ]; then
    echo -e "${GREEN}All automated tests passed!${NC}"
    exit 0
else
    echo -e "${RED}Some tests failed. Please review the output above.${NC}"
    exit 1
fi

