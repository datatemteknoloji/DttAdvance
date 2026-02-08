#!/usr/bin/env python3
"""
Test script for active scan mode
Tests the run_vulnerability_scan_task with scan_mode=active
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from celery_app import run_vulnerability_scan_task
from app.core.database import SessionLocal
from app.repositories.vulnerability_scan_repository import VulnerabilityScanRepository
from app.models.vulnerability_scan import ScanStatus
import time

def test_active_scan():
    """Test active scan mode"""
    print("=" * 60)
    print("Testing Active Scan Mode")
    print("=" * 60)
    print("WARNING: Active scan may affect the application!")
    print("=" * 60)
    
    # Test parameters
    scan_mode = "active"
    run_spider = True  # Manuel taramalarda spider yapılır
    
    print(f"\nTest Parameters:")
    print(f"  - scan_mode: {scan_mode}")
    print(f"  - run_spider: {run_spider}")
    
    print("\n" + "=" * 60)
    print("Running vulnerability scan task (active mode)...")
    print("This may take longer and can affect the application.")
    print("=" * 60)
    
    # Run task
    try:
        result = run_vulnerability_scan_task(scan_id=None, scan_mode=scan_mode, run_spider=run_spider)
        
        # Check status
        db = SessionLocal()
        try:
            repo = VulnerabilityScanRepository(db)
            scans = repo.get_all(0, 1)
            if scans:
                latest_scan = scans[0]
                print(f"\nScan ID: {latest_scan.id}")
                print(f"Status: {latest_scan.status.value}")
                print(f"Started: {latest_scan.started_at}")
                print(f"Completed: {latest_scan.completed_at}")
                print(f"Total Vulnerabilities: {latest_scan.total_vulnerabilities}")
                
                if latest_scan.status == ScanStatus.COMPLETED:
                    print("\n✓ Test PASSED: Active scan completed successfully!")
                elif latest_scan.status == ScanStatus.FAILED:
                    print(f"\n✗ Test FAILED: Scan failed with error: {latest_scan.error_message}")
                else:
                    print(f"\n⚠ Test INCOMPLETE: Scan status is {latest_scan.status.value}")
            else:
                print("\n✗ Test FAILED: No scan found")
        finally:
            db.close()
            
    except Exception as e:
        print(f"\n✗ Test FAILED with exception: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_active_scan()

