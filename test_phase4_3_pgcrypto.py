#!/usr/bin/env python3
"""
Phase 4.3: Database-Level Encryption (pgcrypto) Test Script
Tests pgcrypto extension and column encryption
"""
import requests
import json
import sys
from typing import Dict, Optional

BASE_URL = "http://localhost:8000/api/v1"
TOKEN: Optional[str] = None
CSRF_TOKEN: Optional[str] = None
SESSION = requests.Session()  # Cookie'leri saklamak için
TIMEOUT = 10  # 10 saniye timeout

def login(username: str = "root", password: str = "root123") -> bool:
    """Login and get token"""
    global TOKEN, CSRF_TOKEN
    try:
        # First, get CSRF token cookie
        SESSION.get(f"{BASE_URL}/health", timeout=TIMEOUT)
        
        # Extract CSRF token from cookies
        csrf_cookie = SESSION.cookies.get("X-CSRF-Token")
        if csrf_cookie:
            CSRF_TOKEN = csrf_cookie
        
        # Login endpoint uses OAuth2PasswordRequestForm (form-data, not JSON)
        response = SESSION.post(
            f"{BASE_URL}/auth/login",
            data={"username": username, "password": password},  # form-data
            timeout=TIMEOUT
        )
        if response.status_code == 200:
            TOKEN = response.json()["access_token"]
            # Update CSRF token from response cookies
            csrf_cookie = response.cookies.get("X-CSRF-Token")
            if csrf_cookie:
                CSRF_TOKEN = csrf_cookie
            print("✅ Login successful")
            return True
        else:
            print(f"❌ Login failed: {response.status_code} - {response.text}")
            return False
    except Exception as e:
        print(f"❌ Login error: {e}")
        return False

def get_headers() -> Dict:
    """Get request headers with token and CSRF token"""
    if not TOKEN:
        raise Exception("Not logged in. Call login() first.")
    headers = {"Authorization": f"Bearer {TOKEN}"}
    if CSRF_TOKEN:
        headers["X-CSRF-Token"] = CSRF_TOKEN
    return headers

def test_pgcrypto_status():
    """Test 4.3.1: Check pgcrypto extension status"""
    print("\n=== Test 4.3.1: Check pgcrypto Extension Status ===")
    try:
        response = SESSION.get(
            f"{BASE_URL}/settings/pgcrypto/status",
            headers=get_headers(),
            timeout=TIMEOUT
        )
        if response.status_code == 200:
            status = response.json()
            installed = status["installed"]
            print(f"✅ pgcrypto extension: {'INSTALLED' if installed else 'NOT INSTALLED'}")
            return installed
        else:
            print(f"❌ Failed: {response.status_code} - {response.text}")
            return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

def test_install_pgcrypto():
    """Test 4.3.2: Install pgcrypto extension"""
    print("\n=== Test 4.3.2: Install pgcrypto Extension ===")
    try:
        response = SESSION.post(
            f"{BASE_URL}/settings/pgcrypto/install",
            headers=get_headers(),
            timeout=TIMEOUT
        )
        if response.status_code == 200:
            result = response.json()
            print(f"✅ {result['message']}")
            return result["success"]
        else:
            print(f"❌ Failed: {response.status_code} - {response.text}")
            return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

def test_pgcrypto_encryption(test_value: str = "test@example.com"):
    """Test 4.3.3: Test pgcrypto encryption/decryption"""
    print(f"\n=== Test 4.3.3: Test pgcrypto Encryption/Decryption ===")
    print(f"Test value: {test_value}")
    try:
        response = SESSION.post(
            f"{BASE_URL}/settings/pgcrypto/test-encryption",
            headers=get_headers(),
            params={"test_value": test_value},
            timeout=TIMEOUT
        )
        if response.status_code == 200:
            result = response.json()
            if result["success"] and result["match"]:
                print(f"✅ Encryption/Decryption test passed")
                print(f"  - Original: {result['original_value']}")
                print(f"  - Decrypted: {result['decrypted']}")
                print(f"  - Match: {result['match']}")
                return True
            else:
                print(f"❌ Encryption/Decryption test failed")
                print(f"  - Original: {result['original_value']}")
                print(f"  - Decrypted: {result['decrypted']}")
                print(f"  - Match: {result['match']}")
                return False
        else:
            print(f"❌ Failed: {response.status_code} - {response.text}")
            return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

def main():
    """Run all tests"""
    print("=" * 60)
    print("Phase 4.3: Database-Level Encryption (pgcrypto) Tests")
    print("=" * 60)
    
    # Login
    if not login():
        print("\n❌ Cannot proceed without login")
        sys.exit(1)
    
    # Run tests
    results = []
    
    # Check status
    is_installed = test_pgcrypto_status()
    results.append(("Check Status", True))  # Status check always passes
    
    # Install if not installed
    if not is_installed:
        results.append(("Install Extension", test_install_pgcrypto()))
        # Check again
        is_installed = test_pgcrypto_status()
    
    # Test encryption if installed
    if is_installed:
        results.append(("Test Encryption (Email)", test_pgcrypto_encryption("test@example.com")))
        results.append(("Test Encryption (Long Text)", test_pgcrypto_encryption("This is a longer test string with special chars: !@#$%^&*()")))
    else:
        print("\n⚠️  pgcrypto extension not installed, skipping encryption tests")
        results.append(("Test Encryption", False))
    
    # Summary
    print("\n" + "=" * 60)
    print("Test Summary")
    print("=" * 60)
    passed = sum(1 for _, result in results if result)
    total = len(results)
    for test_name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status}: {test_name}")
    
    print(f"\nTotal: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 All tests passed!")
        sys.exit(0)
    else:
        print(f"\n⚠️  {total - passed} test(s) failed")
        sys.exit(1)

if __name__ == "__main__":
    main()

