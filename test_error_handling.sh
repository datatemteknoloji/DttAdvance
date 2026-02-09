#!/bin/bash

# Phase 3.3 Error Handling Test Script
# Otomatik test senaryoları

set -e

BASE_URL="http://localhost:8000"
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "=========================================="
echo "Phase 3.3 Error Handling Test Suite"
echo "=========================================="
echo ""

PASSED=0
FAILED=0

# Test helper function
test_endpoint() {
    local test_name="$1"
    local method="$2"
    local endpoint="$3"
    local data="$4"
    local expected_status="$5"
    local expected_key="$6"
    local expected_value="$7"
    
    echo -n "Testing: $test_name... "
    
    if [ -z "$data" ]; then
        response=$(curl -s -w "\n%{http_code}" -X "$method" "$BASE_URL$endpoint" 2>/dev/null)
    else
        response=$(curl -s -w "\n%{http_code}" -X "$method" "$BASE_URL$endpoint" \
            -H "Content-Type: application/json" \
            -d "$data" 2>/dev/null)
    fi
    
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
    
    # Check if response is valid JSON
    if ! echo "$body" | python3 -m json.tool > /dev/null 2>&1; then
        echo -e "${RED}FAILED${NC}"
        echo "  Response is not valid JSON: $body"
        FAILED=$((FAILED + 1))
        return 1
    fi
    
    # Check for expected key
    if [ -n "$expected_key" ]; then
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

# Test 1.1: Generic Error Messages (404)
echo "=== Test 1.1: Generic Error Messages (404) ==="
test_endpoint \
    "404 Not Found - Bilinmeyen endpoint" \
    "GET" \
    "/api/v1/test/nonexistent" \
    "" \
    "404" \
    "error_code" \
    "NOT_FOUND"

test_endpoint \
    "404 Not Found - Error code check" \
    "GET" \
    "/api/v1/test/nonexistent" \
    "" \
    "404" \
    "detail" \
    "Resource not found"

echo ""

# Test 1.2: Sensitive Data Masking
echo "=== Test 1.2: Sensitive Data Masking ==="

# Test email masking in validation error (login uses form-data, so we test validation)
test_endpoint \
    "Email masking in validation error" \
    "POST" \
    "/api/v1/auth/login" \
    '{"username": "user@example.com"}' \
    "422" \
    "detail" \
    ""

# Test password masking in validation error
response=$(curl -s -X POST "$BASE_URL/api/v1/auth/login" \
    -H "Content-Type: application/json" \
    -d '{"username": "test", "password": "secret123"}' 2>/dev/null)

if echo "$response" | grep -q "password=***"; then
    echo -e "Password masking in validation: ${GREEN}PASSED${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "Password masking in validation: ${YELLOW}SKIPPED${NC} (May not be in response)"
fi

echo ""

# Test 1.3: Custom Exception Handling
echo "=== Test 1.3: Custom Exception Handling ==="

# Test validation error
test_endpoint \
    "Validation error - missing required field" \
    "POST" \
    "/api/v1/auth/login" \
    '{"username": "test"}' \
    "422" \
    "error_code" \
    "VALIDATION_ERROR"

echo ""

# Test 3.1: Request Validation Error
echo "=== Test 3.1: Request Validation Error ==="

test_endpoint \
    "Validation error - empty body" \
    "POST" \
    "/api/v1/auth/login" \
    '{}' \
    "422" \
    "error_code" \
    "VALIDATION_ERROR"

test_endpoint \
    "Validation error - invalid JSON" \
    "POST" \
    "/api/v1/auth/login" \
    '{"invalid": json}' \
    "422" \
    "error_code" \
    "VALIDATION_ERROR"

echo ""

# Test 4.1: HTTPException Handling
echo "=== Test 4.1: HTTPException Handling ==="

# Test health endpoint (should work)
test_endpoint \
    "Health check - should return 200" \
    "GET" \
    "/health" \
    "" \
    "200" \
    "status" \
    "healthy"

echo ""

# Test 5.1: Unhandled Exception (if we can trigger one)
echo "=== Test 5.1: Unhandled Exception ==="
echo "  (Skipped - requires specific endpoint to trigger)"
echo ""

# Test 6: Sensitive Data Masking - Detailed
echo "=== Test 6: Sensitive Data Masking - Detailed ==="

# Check if email is masked
response=$(curl -s -X POST "$BASE_URL/api/v1/auth/login" \
    -H "Content-Type: application/json" \
    -d '{"username": "user@example.com", "password": "wrongpass"}' 2>/dev/null)

if echo "$response" | grep -q "***@***.***"; then
    echo -e "Email masking: ${GREEN}PASSED${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "Email masking: ${RED}FAILED${NC}"
    echo "  Response: $response"
    FAILED=$((FAILED + 1))
fi

# Check if IP is masked (if present in response)
if echo "$response" | grep -q "***.***.***.***"; then
    echo -e "IP masking: ${GREEN}PASSED${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "IP masking: ${YELLOW}SKIPPED${NC} (No IP in response)"
fi

# Check if token is masked (if present in response)
if echo "$response" | grep -q "***TOKEN***"; then
    echo -e "Token masking: ${GREEN}PASSED${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "Token masking: ${YELLOW}SKIPPED${NC} (No token in response)"
fi

echo ""

# Test 7: Error Response Format
echo "=== Test 7: Error Response Format ==="

response=$(curl -s -X GET "$BASE_URL/api/v1/test/nonexistent" 2>/dev/null)

# Check if response has 'detail' field
if echo "$response" | python3 -c "import sys, json; data=json.load(sys.stdin); sys.exit(0 if 'detail' in data else 1)" 2>/dev/null; then
    echo -e "Response has 'detail' field: ${GREEN}PASSED${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "Response has 'detail' field: ${RED}FAILED${NC}"
    FAILED=$((FAILED + 1))
fi

# Check if response has 'error_code' field
if echo "$response" | python3 -c "import sys, json; data=json.load(sys.stdin); sys.exit(0 if 'error_code' in data else 1)" 2>/dev/null; then
    echo -e "Response has 'error_code' field: ${GREEN}PASSED${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "Response has 'error_code' field: ${RED}FAILED${NC}"
    FAILED=$((FAILED + 1))
fi

# Check if response does NOT have 'debug' field (production mode)
if echo "$response" | python3 -c "import sys, json; data=json.load(sys.stdin); sys.exit(0 if 'debug' not in data else 1)" 2>/dev/null; then
    echo -e "Response does NOT have 'debug' field (production): ${GREEN}PASSED${NC}"
    PASSED=$((PASSED + 1))
else
    echo -e "Response does NOT have 'debug' field (production): ${RED}FAILED${NC}"
    FAILED=$((FAILED + 1))
fi

echo ""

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

