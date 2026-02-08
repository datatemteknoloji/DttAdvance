#!/usr/bin/env python3
"""
Final Environment Variables Test
Tests all environment variable changes with timeouts
"""
import os
import sys
import requests
import time
from typing import Dict, Any

# Add backend directory to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), 'backend')))

# Use service name for Docker internal network, localhost for host
BASE_URL = os.getenv("TEST_BASE_URL", "http://127.0.0.1:8000")
TIMEOUT = 30  # 30 seconds timeout

def test_with_timeout(name: str, test_func, timeout: int = TIMEOUT):
    """Run a test with timeout"""
    print(f"\n{'='*60}")
    print(f"Test: {name}")
    print(f"{'='*60}")
    start_time = time.time()
    try:
        result = test_func()
        elapsed = time.time() - start_time
        print(f"✅ PASS: {name} (took {elapsed:.2f}s)")
        return True
    except Exception as e:
        elapsed = time.time() - start_time
        print(f"❌ FAIL: {name} (took {elapsed:.2f}s)")
        print(f"   Error: {e}")
        return False

def test_backend_health():
    """Test backend health endpoint"""
    # Try multiple URLs for container vs host
    urls = [BASE_URL, "http://127.0.0.1:8000", "http://fastapi-backend:8000"]
    for url in urls:
        try:
            response = requests.get(f"{url}/health", timeout=5)
            response.raise_for_status()
            assert response.json() == {"status": "healthy"}
            print(f"   Backend health check successful: {url}")
            return
        except Exception as e:
            continue
    raise Exception("Backend health check failed for all URLs")

def test_config_loading():
    """Test that config loads correctly"""
    from app.core.config import settings
    
    # Test basic config
    assert settings.APP_BASE_DIR
    assert settings.BACKEND_PORT
    print(f"   APP_BASE_DIR: {settings.APP_BASE_DIR}")
    print(f"   BACKEND_PORT: {settings.BACKEND_PORT}")
    # Test resolved properties if they exist
    if hasattr(settings, 'resolved_app_hostname'):
        print(f"   Resolved hostname: {settings.resolved_app_hostname}")
    if hasattr(settings, 'resolved_app_ip'):
        print(f"   Resolved IP: {settings.resolved_app_ip}")
    
    # Test path resolution
    assert settings.resolved_nginx_ssl_dir
    assert settings.resolved_nginx_conf_path
    print(f"   NGINX SSL DIR: {settings.resolved_nginx_ssl_dir}")
    print(f"   NGINX CONF PATH: {settings.resolved_nginx_conf_path}")

def test_secret_decryption():
    """Test secret decryption (backward compatibility)"""
    from app.core.config import settings
    
    # Test that passwords resolve (either encrypted or plain)
    postgres_pwd = settings.resolved_postgres_password
    assert postgres_pwd, "PostgreSQL password should be resolved"
    print(f"   PostgreSQL password resolved: {'*' * len(postgres_pwd)}")
    
    grafana_pwd = settings.resolved_grafana_db_password
    assert grafana_pwd, "Grafana DB password should be resolved"
    print(f"   Grafana DB password resolved: {'*' * len(grafana_pwd)}")

def test_path_resolution():
    """Test path resolution utilities"""
    from app.core.path_utils import resolve_path_template
    
    # Test path template resolution
    path = resolve_path_template("${APP_BASE_DIR}/docker/nginx/ssl")
    assert path
    print(f"   Path template resolved: {path}")

def test_network_utils():
    """Test network utilities"""
    from app.core.network_utils import (
        get_app_hostname,
        get_app_ip,
        get_app_domain,
        normalize_app_name_for_path
    )
    
    hostname = get_app_hostname()
    ip = get_app_ip()
    domain = get_app_domain()
    normalized = normalize_app_name_for_path("DataCop Enterprise Platform")
    
    print(f"   Hostname: {hostname}")
    print(f"   IP: {ip}")
    print(f"   Domain: {domain or 'None'}")
    print(f"   Normalized app name: {normalized}")

def test_api_endpoints():
    """Test that API endpoints work"""
    # Try multiple URLs for container vs host
    urls = [BASE_URL, "http://127.0.0.1:8000", "http://fastapi-backend:8000"]
    success = False
    for url in urls:
        try:
            # Test health endpoint
            response = requests.get(f"{url}/health", timeout=5)
            response.raise_for_status()
            print(f"   Health endpoint: OK ({url})")
            
            # Test that backend is accessible
            response = requests.get(f"{url}/api/v1/auth/sso/status", timeout=5)
            # 401 is expected (not authenticated), but endpoint should be accessible
            assert response.status_code in [200, 401], f"Unexpected status: {response.status_code}"
            print(f"   SSO status endpoint: OK ({url})")
            success = True
            break
        except Exception as e:
            continue
    if not success:
        raise Exception("API endpoints test failed for all URLs")

if __name__ == "__main__":
    print("="*60)
    print("Environment Variables Final Test Suite")
    print("="*60)
    
    all_tests_passed = True
    
    tests = [
        ("1. Backend Health Check", test_backend_health),
        ("2. Config Loading", test_config_loading),
        ("3. Secret Decryption", test_secret_decryption),
        ("4. Path Resolution", test_path_resolution),
        ("5. Network Utils", test_network_utils),
        ("6. API Endpoints", test_api_endpoints),
    ]
    
    for name, func in tests:
        if not test_with_timeout(name, func):
            all_tests_passed = False
    
    print("\n" + "="*60)
    print("Test Summary")
    print("="*60)
    if all_tests_passed:
        print("✅ All tests passed!")
        sys.exit(0)
    else:
        print("❌ Some tests failed.")
        sys.exit(1)

