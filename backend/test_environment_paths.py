#!/usr/bin/env python3
"""
Test script for environment variable path resolution
Tests that all hardcoded paths are replaced with config-based paths
"""
import requests
import json
import sys
import os

# Test configuration
# Check if running inside container
if os.path.exists("/.dockerenv"):
    BASE_URL = os.getenv("BASE_URL", "http://fastapi-backend:8000")
else:
    BASE_URL = os.getenv("BASE_URL", "http://localhost:8000")
API_BASE = f"{BASE_URL}/api/v1"

# Test token (you'll need to login first and get a token)
# For testing, we'll use a test endpoint that doesn't require auth
TEST_TOKEN = None

def test_health():
    """Test backend health endpoint"""
    print("=" * 60)
    print("Test 1: Backend Health Check")
    print("=" * 60)
    try:
        response = requests.get(f"{BASE_URL}/health", timeout=5)
        if response.status_code == 200:
            print("✅ Backend is healthy")
            print(f"   Response: {response.json()}")
            return True
        else:
            print(f"❌ Backend health check failed: {response.status_code}")
            return False
    except Exception as e:
        print(f"❌ Backend health check error: {e}")
        return False

def test_config_paths():
    """Test that config paths are resolved correctly"""
    print("\n" + "=" * 60)
    print("Test 2: Config Path Resolution")
    print("=" * 60)
    try:
        # Test config import and path resolution
        import sys
        sys.path.insert(0, '/datacop/backend')
        from app.core.config import settings
        
        tests = [
            ("APP_BASE_DIR", settings.APP_BASE_DIR, "/datacop"),
            ("Resolved NGINX SSL DIR", settings.resolved_nginx_ssl_dir, "/datacop/docker/nginx/ssl"),
            ("Resolved LOG DIR", settings.resolved_log_dir, "/var/log/datacop-enterprise-platform"),
            ("Resolved SETTINGS FILE", settings.resolved_settings_file, "/datacop/settings.json"),
            ("Resolved BACKEND CERTS DIR", settings.resolved_backend_certs_dir, "/datacop/backend/certs"),
            ("Resolved BACKUP DIR", settings.resolved_backup_dir, "/datacop/backup"),
        ]
        
        all_passed = True
        for name, actual, expected in tests:
            if actual == expected:
                print(f"✅ {name}: {actual}")
            else:
                print(f"❌ {name}: Expected {expected}, got {actual}")
                all_passed = False
        
        return all_passed
    except Exception as e:
        print(f"❌ Config path resolution error: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_settings_file_functions():
    """Test settings file helper functions"""
    print("\n" + "=" * 60)
    print("Test 3: Settings File Functions")
    print("=" * 60)
    try:
        import sys
        sys.path.insert(0, '/datacop/backend')
        from app.api.v1.settings.routes import get_settings_file
        
        settings_file = get_settings_file()
        print(f"✅ Settings file path: {settings_file}")
        
        # Check if file exists or can be created
        if os.path.exists(settings_file):
            print(f"✅ Settings file exists: {settings_file}")
        else:
            print(f"⚠️  Settings file doesn't exist (will be created on first use): {settings_file}")
        
        return True
    except Exception as e:
        print(f"❌ Settings file function error: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_nginx_path_functions():
    """Test NGINX path helper functions"""
    print("\n" + "=" * 60)
    print("Test 4: NGINX Path Functions")
    print("=" * 60)
    try:
        import sys
        sys.path.insert(0, '/datacop/backend')
        from app.api.v1.settings.routes import (
            get_nginx_ssl_dir,
            get_nginx_conf_path,
            get_nginx_cert_path,
            get_nginx_key_path,
            get_nginx_csr_path
        )
        
        tests = [
            ("NGINX SSL DIR", get_nginx_ssl_dir(), "/datacop/docker/nginx/ssl"),
            ("NGINX CONF PATH", get_nginx_conf_path(), "/datacop/docker/nginx/nginx.conf"),
            ("NGINX CERT PATH", get_nginx_cert_path(), "/datacop/docker/nginx/ssl/cert.pem"),
            ("NGINX KEY PATH", get_nginx_key_path(), "/datacop/docker/nginx/ssl/key.pem"),
            ("NGINX CSR PATH", get_nginx_csr_path(), "/datacop/docker/nginx/ssl/cert.csr"),
        ]
        
        all_passed = True
        for name, actual, expected in tests:
            if actual == expected:
                print(f"✅ {name}: {actual}")
            else:
                print(f"❌ {name}: Expected {expected}, got {actual}")
                all_passed = False
        
        return all_passed
    except Exception as e:
        print(f"❌ NGINX path function error: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_celery_settings():
    """Test Celery settings file loading"""
    print("\n" + "=" * 60)
    print("Test 5: Celery Settings Loading")
    print("=" * 60)
    try:
        import sys
        sys.path.insert(0, '/datacop/backend')
        from celery_app import get_settings_file, load_settings
        
        settings_file = get_settings_file()
        print(f"✅ Celery settings file path: {settings_file}")
        
        settings = load_settings()
        print(f"✅ Celery settings loaded: {settings}")
        
        return True
    except Exception as e:
        print(f"❌ Celery settings error: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_prometheus_config_service():
    """Test Prometheus config service path"""
    print("\n" + "=" * 60)
    print("Test 6: Prometheus Config Service")
    print("=" * 60)
    try:
        import sys
        sys.path.insert(0, '/datacop/backend')
        from app.services.prometheus_vmware_config_service import PrometheusVMwareConfigService
        from app.core.database import SessionLocal
        
        db = SessionLocal()
        service = PrometheusVMwareConfigService(db)
        
        expected_path = "/datacop/docker-compose.yml"
        if service.docker_compose_path == expected_path:
            print(f"✅ Docker compose path: {service.docker_compose_path}")
        else:
            print(f"⚠️  Docker compose path: {service.docker_compose_path} (expected: {expected_path})")
        
        db.close()
        return True
    except Exception as e:
        print(f"❌ Prometheus config service error: {e}")
        import traceback
        traceback.print_exc()
        return False

def main():
    """Run all tests"""
    print("\n" + "=" * 60)
    print("Environment Variable Path Resolution Tests")
    print("=" * 60)
    
    results = []
    
    # Test 1: Health check
    results.append(("Health Check", test_health()))
    
    # Test 2: Config paths
    results.append(("Config Path Resolution", test_config_paths()))
    
    # Test 3: Settings file functions
    results.append(("Settings File Functions", test_settings_file_functions()))
    
    # Test 4: NGINX path functions
    results.append(("NGINX Path Functions", test_nginx_path_functions()))
    
    # Test 5: Celery settings
    results.append(("Celery Settings", test_celery_settings()))
    
    # Test 6: Prometheus config service
    results.append(("Prometheus Config Service", test_prometheus_config_service()))
    
    # Summary
    print("\n" + "=" * 60)
    print("Test Summary")
    print("=" * 60)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status}: {name}")
    
    print(f"\nTotal: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 All tests passed!")
        return 0
    else:
        print(f"\n⚠️  {total - passed} test(s) failed")
        return 1

if __name__ == "__main__":
    sys.exit(main())

