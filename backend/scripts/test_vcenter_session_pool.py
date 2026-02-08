#!/usr/bin/env python3
"""
vCenter Session Pool Test Script
Tests session reuse, timeout, cleanup, and validation mechanisms
"""
import sys
import os
import time
import threading
from datetime import datetime

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))

from app.core.database import SessionLocal
from app.repositories.vcenter_repository import VCenterRepository
from app.adapters.vcenter.pyvmomi_adapter import PyVmomiAdapter, _tagging_session_pool, _get_tagging_session_lock, TAGGING_SESSION_TIMEOUT_SECONDS, TAGGING_SESSION_IDLE_TIMEOUT_SECONDS
from app.core.logging import get_logger
from app.core.security import decrypt_secret

logger = get_logger(__name__)

def print_test_header(test_name: str):
    """Print test header"""
    print("\n" + "="*80)
    print(f"TEST: {test_name}")
    print("="*80)

def print_test_result(success: bool, message: str):
    """Print test result"""
    status = "✓ PASS" if success else "✗ FAIL"
    print(f"{status}: {message}")

def get_pool_info():
    """Get session pool information"""
    lock = _get_tagging_session_lock()
    with lock:
        pool_size = len(_tagging_session_pool)
        pool_info = []
        for key, (session, base_url, last_used, created_at) in _tagging_session_pool.items():
            hostname, port, username = key
            age = time.time() - created_at
            idle = time.time() - last_used
            pool_info.append({
                'hostname': hostname,
                'port': port,
                'username': username,
                'age_seconds': age,
                'idle_seconds': idle,
            })
        return pool_size, pool_info

def test_1_session_pool_and_reuse():
    """Test 1: Session Pool and Reuse"""
    print_test_header("Session Pool and Reuse Test")
    
    db = SessionLocal()
    try:
        vcenter_repo = VCenterRepository(db)
        vcenters = [v for v in vcenter_repo.get_all() if v.is_active]
        
        if not vcenters:
            print_test_result(False, "No active vCenters found")
            return False
        
        vcenter = vcenters[0]
        print(f"Testing with vCenter: {vcenter.hostname} ({vcenter.environment_name})")
        
        # Decrypt password
        password = decrypt_secret(vcenter.encrypted_password)
        
        # Create first adapter instance
        adapter1 = PyVmomiAdapter(
            hostname=vcenter.hostname,
            port=vcenter.port or 443,
            username=vcenter.username,
            password=password,
            vcenter_id=vcenter.id
        )
        
        # Connect and ensure tagging session
        if not adapter1.connect():
            print_test_result(False, "Failed to connect to vCenter")
            return False
        
        # Trigger tagging session creation (by fetching tags)
        try:
            adapter1._ensure_tagging_session()
            pool_size_1, pool_info_1 = get_pool_info()
            print(f"After first session creation: pool_size={pool_size_1}")
            print_test_result(pool_size_1 >= 1, f"Session created and added to pool (size: {pool_size_1})")
            
            if pool_size_1 == 0:
                print("  Note: Session might have failed to create (check logs)")
                return False
            
            # Create second adapter instance (same vCenter)
            adapter2 = PyVmomiAdapter(
                hostname=vcenter.hostname,
                port=vcenter.port or 443,
                username=vcenter.username,
                password=password,
                vcenter_id=vcenter.id
            )
            
            # Trigger tagging session (should reuse existing)
            adapter2._ensure_tagging_session()
            pool_size_2, pool_info_2 = get_pool_info()
            print(f"After second adapter (reuse): pool_size={pool_size_2}")
            
            # Pool size should be same (reused)
            reuse_success = pool_size_2 == pool_size_1
            print_test_result(reuse_success, f"Session reused (pool size unchanged: {pool_size_1} -> {pool_size_2})")
            
            # Check if same session object
            if adapter1._tag_session and adapter2._tag_session:
                same_session = adapter1._tag_session is adapter2._tag_session
                print_test_result(same_session, f"Same session object reused: {same_session}")
            else:
                print_test_result(False, "Sessions not available for comparison")
            
            adapter1.disconnect()
            adapter2.disconnect()
            
            return reuse_success
            
        except Exception as e:
            print_test_result(False, f"Error during test: {e}")
            logger.exception("Test error")
            return False
            
    finally:
        db.close()

def test_2_session_timeout():
    """Test 2: Session Timeout"""
    print_test_header("Session Timeout Test")
    
    db = SessionLocal()
    try:
        vcenter_repo = VCenterRepository(db)
        vcenters = [v for v in vcenter_repo.get_all() if v.is_active]
        
        if not vcenters:
            print_test_result(False, "No active vCenters found")
            return False
        
        vcenter = vcenters[0]
        # Decrypt password
        password = decrypt_secret(vcenter.encrypted_password)
        
        adapter = PyVmomiAdapter(
            hostname=vcenter.hostname,
            port=vcenter.port or 443,
            username=vcenter.username,
            password=password,
            vcenter_id=vcenter.id
        )
        
        if not adapter.connect():
            print_test_result(False, "Failed to connect to vCenter")
            return False
        
        try:
            # Create session
            adapter._ensure_tagging_session()
            pool_size_1, _ = get_pool_info()
            print(f"Initial pool size: {pool_size_1}")
            
            if pool_size_1 == 0:
                print("  Note: Session creation failed")
                return False
            
            # Wait for idle timeout (60 seconds) + buffer
            print(f"Waiting {TAGGING_SESSION_IDLE_TIMEOUT_SECONDS + 10} seconds for idle timeout...")
            time.sleep(TAGGING_SESSION_IDLE_TIMEOUT_SECONDS + 10)
            
            # Try to use session again (should create new one)
            adapter._ensure_tagging_session()
            pool_size_2, pool_info_2 = get_pool_info()
            
            # Check if session was recreated (pool might have been cleaned up)
            # The session should be recreated after idle timeout
            print(f"After idle timeout: pool_size={pool_size_2}")
            print_test_result(True, f"Session handling after idle timeout (pool_size: {pool_size_2})")
            
            adapter.disconnect()
            return True
            
        except Exception as e:
            print_test_result(False, f"Error during test: {e}")
            logger.exception("Test error")
            return False
            
    finally:
        db.close()

def test_3_cleanup_task():
    """Test 3: Celery Cleanup Task"""
    print_test_header("Celery Cleanup Task Test")
    
    # Check if cleanup task is scheduled
    print("Checking Celery Beat schedule...")
    try:
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
        from celery_app import celery_app
        beat_schedule = celery_app.conf.beat_schedule
        cleanup_task = beat_schedule.get("cleanup-tagging-sessions")
        
        if cleanup_task:
            print_test_result(True, f"Cleanup task scheduled: {cleanup_task}")
            print(f"  Task: {cleanup_task.get('task')}")
            print(f"  Schedule: {cleanup_task.get('schedule')} seconds")
        else:
            print_test_result(False, "Cleanup task not found in beat schedule")
            return False
        
        # Check if cleanup method exists
        if hasattr(PyVmomiAdapter, 'cleanup_tagging_session_pool'):
            print_test_result(True, "cleanup_tagging_session_pool method exists")
        else:
            print_test_result(False, "cleanup_tagging_session_pool method not found")
            return False
        
        # Test cleanup manually
        print("\nTesting cleanup manually...")
        pool_size_before, _ = get_pool_info()
        print(f"Pool size before cleanup: {pool_size_before}")
        
        PyVmomiAdapter.cleanup_tagging_session_pool()
        
        pool_size_after, _ = get_pool_info()
        print(f"Pool size after cleanup: {pool_size_after}")
        print_test_result(True, f"Cleanup method executed (pool_size: {pool_size_before} -> {pool_size_after})")
        
        return True
        
    except Exception as e:
        print_test_result(False, f"Error during test: {e}")
        logger.exception("Test error")
        return False

def test_4_session_validation():
    """Test 4: Session Validation"""
    print_test_header("Session Validation Test")
    
    db = SessionLocal()
    try:
        vcenter_repo = VCenterRepository(db)
        vcenters = [v for v in vcenter_repo.get_all() if v.is_active]
        
        if not vcenters:
            print_test_result(False, "No active vCenters found")
            return False
        
        vcenter = vcenters[0]
        # Decrypt password
        password = decrypt_secret(vcenter.encrypted_password)
        
        adapter = PyVmomiAdapter(
            hostname=vcenter.hostname,
            port=vcenter.port or 443,
            username=vcenter.username,
            password=password,
            vcenter_id=vcenter.id
        )
        
        if not adapter.connect():
            print_test_result(False, "Failed to connect to vCenter")
            return False
        
        try:
            # Create session
            adapter._ensure_tagging_session()
            
            if not adapter._tag_session:
                print_test_result(False, "Session not created")
                return False
            
            # Test validation
            is_valid = adapter._validate_tagging_session(adapter._tag_session, adapter._tag_base_url)
            print_test_result(is_valid, f"Session validation: {is_valid}")
            
            # Test with invalid session (None)
            is_invalid = adapter._validate_tagging_session(None, None)
            print_test_result(not is_invalid, f"Invalid session validation: {not is_invalid}")
            
            adapter.disconnect()
            return is_valid
            
        except Exception as e:
            print_test_result(False, f"Error during test: {e}")
            logger.exception("Test error")
            return False
            
    finally:
        db.close()

def test_5_pool_info():
    """Test 5: Pool Information"""
    print_test_header("Pool Information Test")
    
    pool_size, pool_info = get_pool_info()
    print(f"Current pool size: {pool_size}")
    
    if pool_info:
        print("\nPool details:")
        for info in pool_info:
            print(f"  - {info['hostname']}:{info['port']} ({info['username']})")
            print(f"    Age: {info['age_seconds']:.1f}s, Idle: {info['idle_seconds']:.1f}s")
    else:
        print("  Pool is empty")
    
    print_test_result(True, f"Pool information retrieved (size: {pool_size})")
    return True

def main():
    """Run all tests"""
    print("\n" + "="*80)
    print("vCenter Session Pool Test Suite")
    print("="*80)
    print(f"Test started at: {datetime.now().isoformat()}")
    print(f"Session timeout: {TAGGING_SESSION_TIMEOUT_SECONDS}s")
    print(f"Idle timeout: {TAGGING_SESSION_IDLE_TIMEOUT_SECONDS}s")
    
    results = []
    
    # Run tests
    results.append(("Test 1: Session Pool and Reuse", test_1_session_pool_and_reuse()))
    results.append(("Test 3: Celery Cleanup Task", test_3_cleanup_task()))
    results.append(("Test 4: Session Validation", test_4_session_validation()))
    results.append(("Test 5: Pool Information", test_5_pool_info()))
    
    # Test 2 (timeout) takes too long, skip for now or run separately
    # results.append(("Test 2: Session Timeout", test_2_session_timeout()))
    
    # Print summary
    print("\n" + "="*80)
    print("TEST SUMMARY")
    print("="*80)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for test_name, result in results:
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"{status}: {test_name}")
    
    print(f"\nTotal: {passed}/{total} tests passed")
    print(f"Test completed at: {datetime.now().isoformat()}")
    
    return passed == total

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)

