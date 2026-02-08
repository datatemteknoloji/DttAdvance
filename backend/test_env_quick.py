#!/usr/bin/env python3
"""
Quick test script for environment variable path resolution
Tests with timeouts to avoid hanging
"""
import sys
import os
import signal

# Add timeout handler
def timeout_handler(signum, frame):
    raise TimeoutError("Test timed out")

signal.signal(signal.SIGALRM, timeout_handler)

def test_config_paths():
    """Test that config paths are resolved correctly"""
    print("=" * 60)
    print("Test: Config Path Resolution")
    print("=" * 60)
    try:
        signal.alarm(10)  # 10 second timeout
        sys.path.insert(0, '/datacop/backend')
        from app.core.config import settings
        
        tests = [
            ("APP_BASE_DIR", settings.APP_BASE_DIR),
            ("Resolved NGINX SSL DIR", settings.resolved_nginx_ssl_dir),
            ("Resolved LOG DIR", settings.resolved_log_dir),
            ("Resolved SETTINGS FILE", settings.resolved_settings_file),
        ]
        
        all_passed = True
        for name, value in tests:
            if value:
                print(f"✅ {name}: {value}")
            else:
                print(f"❌ {name}: None or empty")
                all_passed = False
        
        signal.alarm(0)
        return all_passed
    except TimeoutError:
        print("❌ Test timed out")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        signal.alarm(0)
        return False

def test_nginx_functions():
    """Test NGINX path helper functions"""
    print("\n" + "=" * 60)
    print("Test: NGINX Path Functions")
    print("=" * 60)
    try:
        signal.alarm(10)
        sys.path.insert(0, '/datacop/backend')
        from app.api.v1.settings.routes import (
            get_nginx_ssl_dir,
            get_nginx_conf_path,
            get_nginx_cert_path,
        )
        
        ssl_dir = get_nginx_ssl_dir()
        conf_path = get_nginx_conf_path()
        cert_path = get_nginx_cert_path()
        
        print(f"✅ NGINX SSL DIR: {ssl_dir}")
        print(f"✅ NGINX CONF PATH: {conf_path}")
        print(f"✅ NGINX CERT PATH: {cert_path}")
        
        signal.alarm(0)
        return True
    except TimeoutError:
        print("❌ Test timed out")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        signal.alarm(0)
        return False

def test_settings_file():
    """Test settings file function"""
    print("\n" + "=" * 60)
    print("Test: Settings File Function")
    print("=" * 60)
    try:
        signal.alarm(10)
        sys.path.insert(0, '/datacop/backend')
        from app.api.v1.settings.routes import get_settings_file
        
        settings_file = get_settings_file()
        print(f"✅ Settings file: {settings_file}")
        print(f"✅ File exists: {os.path.exists(settings_file)}")
        
        signal.alarm(0)
        return True
    except TimeoutError:
        print("❌ Test timed out")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        signal.alarm(0)
        return False

def main():
    """Run quick tests"""
    print("\n" + "=" * 60)
    print("Quick Environment Variable Tests (with timeouts)")
    print("=" * 60)
    
    results = []
    results.append(("Config Paths", test_config_paths()))
    results.append(("NGINX Functions", test_nginx_functions()))
    results.append(("Settings File", test_settings_file()))
    
    print("\n" + "=" * 60)
    print("Summary")
    print("=" * 60)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status}: {name}")
    
    print(f"\nTotal: {passed}/{total} tests passed")
    return 0 if passed == total else 1

if __name__ == "__main__":
    sys.exit(main())

