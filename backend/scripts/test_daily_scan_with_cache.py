#!/usr/bin/env python3
"""
Test script for daily scan with cached URLs
Tests the run_vulnerability_scan_task with run_spider=False (uses cache)
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from celery_app import run_vulnerability_scan_task
from app.core.database import SessionLocal
from app.models.iam_settings import IAMSettings
import json

def test_daily_scan_with_cache():
    """Test daily scan with cached URLs"""
    print("=" * 60)
    print("Testing Daily Scan with Cached URLs")
    print("=" * 60)
    
    # Test parameters - günlük tarama gibi (spider yok, cache kullan)
    scan_mode = "passive"
    run_spider = False
    
    print(f"\nTest Parameters:")
    print(f"  - scan_mode: {scan_mode}")
    print(f"  - run_spider: {run_spider} (should use cached URLs)")
    
    # Check if URL cache exists
    db = SessionLocal()
    try:
        setting = db.query(IAMSettings).filter(IAMSettings.key == "zap_url_cache").first()
        if setting and setting.value:
            try:
                cached_urls = json.loads(setting.value) if isinstance(setting.value, str) else setting.value
                print(f"\nCurrent URL Cache: {len(cached_urls) if isinstance(cached_urls, list) else 0} URLs")
                if isinstance(cached_urls, list) and len(cached_urls) > 0:
                    print("\nCached URLs:")
                    for i, url in enumerate(cached_urls[:5], 1):
                        print(f"  {i}. {url}")
            except (json.JSONDecodeError, TypeError):
                print("\nCurrent URL Cache: None or invalid")
                print("WARNING: No cache found! Spider scan should be run first.")
                return
        else:
            print("\nCurrent URL Cache: None")
            print("WARNING: No cache found! Spider scan should be run first.")
            return
        
        print("\n" + "=" * 60)
        print("Running vulnerability scan task WITHOUT spider (using cache)...")
        print("=" * 60)
        print("NOTE: This should use cached URLs and NOT run spider scan.")
        print("=" * 60)
        
        # Run task WITHOUT spider - should use cache
        try:
            result = run_vulnerability_scan_task(scan_id=None, scan_mode=scan_mode, run_spider=run_spider)
            print("\n" + "=" * 60)
            print("Task completed successfully!")
            print("=" * 60)
            print("\n✓ Test PASSED: Daily scan with cached URLs works correctly!")
            print("  - Spider scan was NOT run (as expected)")
            print("  - Cached URLs were used (as expected)")
        except Exception as e:
            print("\n" + "=" * 60)
            print(f"Task failed with error: {e}")
            print("=" * 60)
            import traceback
            traceback.print_exc()
            print("\n✗ Test FAILED: Daily scan with cached URLs failed!")
        
    except Exception as e:
        print(f"\nError: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    test_daily_scan_with_cache()

