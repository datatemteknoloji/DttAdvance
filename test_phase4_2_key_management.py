#!/usr/bin/env python3
"""
Phase 4.2: Key Management System Test Script
Tests encryption key versioning, rotation, and management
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

def test_key_listing():
    """Test 4.2.1: List encryption keys"""
    print("\n=== Test 4.2.1: List Encryption Keys ===")
    try:
        response = SESSION.get(
            f"{BASE_URL}/settings/encryption-keys",
            headers=get_headers(),
            timeout=TIMEOUT
        )
        if response.status_code == 200:
            keys = response.json()
            print(f"✅ Found {len(keys)} encryption key(s)")
            for key in keys:
                print(f"  - Key ID: {key['key_id']}, Version: {key['key_version']}, Active: {key['is_active']}")
            return True
        else:
            print(f"❌ Failed: {response.status_code} - {response.text}")
            return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

def test_get_active_key():
    """Test 4.2.2: Get active encryption key"""
    print("\n=== Test 4.2.2: Get Active Encryption Key ===")
    try:
        response = SESSION.get(
            f"{BASE_URL}/settings/encryption-keys/active",
            headers=get_headers(),
            timeout=TIMEOUT
        )
        if response.status_code == 200:
            key = response.json()
            print(f"✅ Active key: {key['key_id']}, Version: {key['key_version']}, Usage: {key['usage_count']}")
            return key
        else:
            print(f"❌ Failed: {response.status_code} - {response.text}")
            return None
    except Exception as e:
        print(f"❌ Error: {e}")
        return None

def test_create_key(description: str = "Test key creation"):
    """Test 4.2.3: Create new encryption key"""
    print("\n=== Test 4.2.3: Create Encryption Key ===")
    try:
        response = SESSION.post(
            f"{BASE_URL}/settings/encryption-keys",
            headers=get_headers(),
            json={"description": description},
            timeout=TIMEOUT
        )
        if response.status_code == 201:
            result = response.json()
            print(f"✅ Key created: {result['key_id']}, Version: {result['key_version']}")
            return result
        else:
            print(f"❌ Failed: {response.status_code} - {response.text}")
            return None
    except Exception as e:
        print(f"❌ Error: {e}")
        return None

def test_rotate_key(description: str = "Test key rotation"):
    """Test 4.2.4: Rotate encryption key"""
    print("\n=== Test 4.2.4: Rotate Encryption Key ===")
    try:
        response = SESSION.post(
            f"{BASE_URL}/settings/encryption-keys/rotate",
            headers=get_headers(),
            json={"description": description},
            timeout=TIMEOUT
        )
        if response.status_code == 200:
            result = response.json()
            print(f"✅ Key rotated: {result['key_id']}, Version: {result['key_version']}")
            return result
        else:
            print(f"❌ Failed: {response.status_code} - {response.text}")
            return None
    except Exception as e:
        print(f"❌ Error: {e}")
        return None

def test_rotation_status():
    """Test 4.2.5: Get rotation status"""
    print("\n=== Test 4.2.5: Get Rotation Status ===")
    try:
        response = SESSION.get(
            f"{BASE_URL}/settings/encryption-keys/rotation-status",
            headers=get_headers(),
            timeout=TIMEOUT
        )
        if response.status_code == 200:
            status = response.json()
            print(f"✅ Rotation status:")
            print(f"  - Has active key: {status['has_active_key']}")
            print(f"  - Should rotate: {status['should_rotate']}")
            print(f"  - Key age: {status.get('key_age_days', 0)} days")
            print(f"  - Rotation enabled: {status.get('rotation_enabled', False)}")
            print(f"  - Rotation interval: {status.get('rotation_interval_days', 90)} days")
            return status
        else:
            print(f"❌ Failed: {response.status_code} - {response.text}")
            return None
    except Exception as e:
        print(f"❌ Error: {e}")
        return None

def test_toggle_rotation(enabled: bool):
    """Test 4.2.6: Toggle key rotation"""
    print(f"\n=== Test 4.2.6: Toggle Key Rotation ({'Enable' if enabled else 'Disable'}) ===")
    try:
        response = SESSION.put(
            f"{BASE_URL}/settings/encryption-keys/rotation-toggle",
            headers=get_headers(),
            json={"enabled": enabled},
            timeout=TIMEOUT
        )
        if response.status_code == 200:
            result = response.json()
            print(f"✅ Rotation {'enabled' if enabled else 'disabled'}")
            return True
        else:
            print(f"❌ Failed: {response.status_code} - {response.text}")
            return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

def test_set_rotation_interval(interval_days: int = 90):
    """Test 4.2.7: Set rotation interval"""
    print(f"\n=== Test 4.2.7: Set Rotation Interval ({interval_days} days) ===")
    try:
        response = SESSION.put(
            f"{BASE_URL}/settings/encryption-keys/rotation-interval",
            headers=get_headers(),
            json={"interval_days": interval_days},
            timeout=TIMEOUT
        )
        if response.status_code == 200:
            result = response.json()
            print(f"✅ Rotation interval set to {interval_days} days")
            return True
        else:
            print(f"❌ Failed: {response.status_code} - {response.text}")
            return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

def main():
    """Run all tests"""
    print("=" * 60)
    print("Phase 4.2: Key Management System Tests")
    print("=" * 60)
    
    # Login
    if not login():
        print("\n❌ Cannot proceed without login")
        sys.exit(1)
    
    # Run tests
    results = []
    
    results.append(("List Keys", test_key_listing()))
    results.append(("Rotation Status", test_rotation_status() is not None))
    results.append(("Toggle Rotation (Enable)", test_toggle_rotation(True)))
    results.append(("Set Rotation Interval", test_set_rotation_interval(90)))
    results.append(("Create Key", test_create_key("Test key") is not None))
    results.append(("Get Active Key (After Create)", test_get_active_key() is not None))
    results.append(("Rotate Key", test_rotate_key("Test rotation") is not None))
    results.append(("List Keys (After Rotation)", test_key_listing()))
    results.append(("Toggle Rotation (Disable)", test_toggle_rotation(False)))
    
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

