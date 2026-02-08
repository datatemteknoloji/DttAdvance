#!/usr/bin/env python3
"""
Test script for weekly spider scan task
Tests the run_vulnerability_scan_task with run_spider=True
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from celery_app import run_vulnerability_scan_task
from app.core.database import SessionLocal
from app.models.iam_settings import IAMSettings
import json

def test_weekly_spider_scan():
    """Test weekly spider scan task"""
    print("=" * 60)
    print("Testing Weekly Spider Scan Task")
    print("=" * 60)
    
    # Test parameters
    scan_mode = "passive"
    run_spider = True
    
    print(f"\nTest Parameters:")
    print(f"  - scan_mode: {scan_mode}")
    print(f"  - run_spider: {run_spider}")
    
    # Check if URL cache exists
    db = SessionLocal()
    try:
        setting = db.query(IAMSettings).filter(IAMSettings.key == "zap_url_cache").first()
        if setting and setting.value:
            try:
                cached_urls = json.loads(setting.value) if isinstance(setting.value, str) else setting.value
                print(f"\nCurrent URL Cache: {len(cached_urls) if isinstance(cached_urls, list) else 0} URLs")
            except (json.JSONDecodeError, TypeError):
                print("\nCurrent URL Cache: None or invalid")
        else:
            print("\nCurrent URL Cache: None (will be created)")
        
        print("\n" + "=" * 60)
        print("Running vulnerability scan task with spider...")
        print("=" * 60)
        print("NOTE: This will create a new scan record and run spider scan.")
        print("This may take several minutes...")
        print("=" * 60)
        
        # Run task with spider - scan_id=None means create new scan
        try:
            result = run_vulnerability_scan_task(scan_id=None, scan_mode=scan_mode, run_spider=run_spider)
            print("\n" + "=" * 60)
            print("Task completed successfully!")
            print("=" * 60)
        except Exception as e:
            print("\n" + "=" * 60)
            print(f"Task failed with error: {e}")
            print("=" * 60)
            import traceback
            traceback.print_exc()
        
        # Check if URL cache was updated - yeni session aç
        db.close()
        db = SessionLocal()
        try:
            setting = db.query(IAMSettings).filter(IAMSettings.key == "zap_url_cache").first()
            if setting and setting.value:
                try:
                    cached_urls = json.loads(setting.value) if isinstance(setting.value, str) else setting.value
                    print(f"\nUpdated URL Cache: {len(cached_urls) if isinstance(cached_urls, list) else 0} URLs")
                    if isinstance(cached_urls, list) and len(cached_urls) > 0:
                        print("\nSample URLs (first 5):")
                        for i, url in enumerate(cached_urls[:5], 1):
                            print(f"  {i}. {url}")
                except (json.JSONDecodeError, TypeError):
                    print("\nUpdated URL Cache: None or invalid")
            else:
                print("\nUpdated URL Cache: None (not created)")
        except Exception as e:
            print(f"\nError checking cache: {e}")
            import traceback
            traceback.print_exc()
        finally:
            db.close()
        
    except Exception as e:
        print(f"\nError: {e}")
        import traceback
        traceback.print_exc()
        if not db.closed:
            db.close()

if __name__ == "__main__":
    test_weekly_spider_scan()

