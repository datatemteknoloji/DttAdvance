"""Grafana-VMware initialization script - creates Prometheus-vmware datasource and VMware vSphere Overview dashboard"""
import httpx
import json
import os
import time
from app.core.config import settings

# Grafana-VMware URL (internal Docker network)
GRAFANA_VMWARE_URL = os.getenv("GRAFANA_VMWARE_URL", "http://grafana-vmware:3000")
# Grafana admin credentials - prioritize environment variables, then settings, then defaults
GRAFANA_ADMIN_USER = os.getenv("GRAFANA_ADMIN_USER") or getattr(settings, 'GRAFANA_ADMIN_USER', "admin")
GRAFANA_ADMIN_PASSWORD = os.getenv("GRAFANA_ADMIN_PASSWORD") or getattr(settings, 'GRAFANA_ADMIN_PASSWORD', "admin123")

# VMware vSphere Overview Dashboard ID from Grafana.com
VMWARE_DASHBOARD_ID = 11243
# Dashboard UID (must match backend endpoint)
VMWARE_DASHBOARD_UID = "q1yCDNbWz"
VMWARE_DASHBOARD_SLUG = "vmware-stats"
# Local dashboard JSON for offline installation (bundled in backend/scripts/dashboards/)
DASHBOARD_LOCAL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboards", "vmware-vsphere-overview.json")

def wait_for_grafana_vmware(max_retries=30, delay=2):
    """Wait for Grafana-VMware to be ready"""
    print("Waiting for Grafana-VMware to be ready...")
    for i in range(max_retries):
        try:
            response = httpx.get(f"{GRAFANA_VMWARE_URL}/api/health", timeout=5)
            if response.status_code == 200:
                print("✓ Grafana-VMware is ready")
                return True
        except Exception as e:
            if i < max_retries - 1:
                print(f"  Retrying... ({i+1}/{max_retries})")
                time.sleep(delay)
            else:
                print(f"✗ Grafana-VMware is not ready: {e}")
                return False
    return False

def get_grafana_auth():
    """Get Grafana API authentication"""
    return (GRAFANA_ADMIN_USER, GRAFANA_ADMIN_PASSWORD)

def create_prometheus_vmware_datasource(auth):
    """Create Prometheus-vmware datasource in Grafana-VMware"""
    print("Creating Prometheus-vmware datasource...")
    
    # Check if Prometheus-vmware is available
    prometheus_vmware_urls = [
        "http://prometheus-vmware:9090",  # Internal Docker network URL (preferred)
        "http://localhost:9091",            # Host URL (fallback)
    ]
    
    # Try to find working Prometheus-vmware URL
    prometheus_vmware_url = None
    for url in prometheus_vmware_urls:
        try:
            response = httpx.get(f"{url}/api/v1/status/config", timeout=2)
            if response.status_code == 200:
                prometheus_vmware_url = url
                print(f"  Found Prometheus-vmware at: {url}")
                break
        except Exception:
            continue
    
    if not prometheus_vmware_url:
        print("  ⚠ Prometheus-vmware not found, using default URL")
        prometheus_vmware_url = "http://prometheus-vmware:9090"
    
    # Check if datasource already exists
    try:
        response = httpx.get(
            f"{GRAFANA_VMWARE_URL}/api/datasources/name/Prometheus",
            auth=auth,
            timeout=10
        )
        if response.status_code == 200:
            print("  ✓ Prometheus datasource already exists")
            return True
    except Exception:
        pass
    
    # Create datasource
    datasource_config = {
        "name": "Prometheus",
        "type": "prometheus",
        "url": prometheus_vmware_url,
        "access": "proxy",
        "isDefault": True,
        "jsonData": {
            "httpMethod": "POST",
            "queryTimeout": "60s",
            "timeInterval": "15s"
        }
    }
    
    try:
        response = httpx.post(
            f"{GRAFANA_VMWARE_URL}/api/datasources",
            json=datasource_config,
            auth=auth,
            timeout=10
        )
        
        if response.status_code == 200:
            print("  ✓ Prometheus datasource created")
            return True
        elif response.status_code == 409:
            print("  ✓ Prometheus datasource already exists")
            return True
        else:
            print(f"  ⚠ Failed to create datasource: {response.status_code} - {response.text[:200]}")
            return False
    except Exception as e:
        print(f"  ✗ Error creating datasource: {e}")
        return False

def import_vmware_dashboard(auth):
    """Import VMware vSphere Overview dashboard from local file (offline) or Grafana.com"""
    print(f"Importing VMware vSphere Overview dashboard (ID: {VMWARE_DASHBOARD_ID})...")
    
    # Check if dashboard already exists
    try:
        response = httpx.get(
            f"{GRAFANA_VMWARE_URL}/api/dashboards/uid/{VMWARE_DASHBOARD_UID}",
            auth=auth,
            timeout=10
        )
        if response.status_code == 200:
            print(f"  ✓ Dashboard with UID '{VMWARE_DASHBOARD_UID}' already exists")
            return True
    except Exception:
        pass
    
    dashboard_json = None
    # Prefer local file for offline installation
    if os.path.isfile(DASHBOARD_LOCAL_PATH):
        try:
            print(f"  Loading dashboard from local file: {DASHBOARD_LOCAL_PATH}")
            with open(DASHBOARD_LOCAL_PATH, encoding="utf-8") as f:
                dashboard_json = json.load(f)
        except Exception as e:
            print(f"  ⚠ Failed to load local dashboard: {e}, falling back to Grafana.com")
    
    if dashboard_json is None:
        try:
            print("  Downloading dashboard from Grafana.com...")
            import_response = httpx.get(
                f"https://grafana.com/api/dashboards/{VMWARE_DASHBOARD_ID}/revisions/latest/download",
                timeout=30
            )
            if import_response.status_code != 200:
                print(f"  ✗ Failed to download dashboard from Grafana.com: {import_response.status_code}")
                return False
            dashboard_json = import_response.json()
        except Exception as e:
            print(f"  ✗ Error downloading from Grafana.com: {e}")
            return False
    
    try:
        
        # Wrap in dashboard key if needed
        if "dashboard" not in dashboard_json:
            dashboard_data = dashboard_json
            dashboard_json = {"dashboard": dashboard_data, "overwrite": True}
        
        # Set UID and slug to match backend endpoint
        dashboard_json["dashboard"]["uid"] = VMWARE_DASHBOARD_UID
        dashboard_json["dashboard"]["slug"] = VMWARE_DASHBOARD_SLUG
        dashboard_json["dashboard"]["id"] = None
        dashboard_json["overwrite"] = True
        
        # Update datasource references
        if "inputs" not in dashboard_json:
            dashboard_json["inputs"] = []
        
        # Add Prometheus datasource input
        dashboard_json["inputs"].append({
            "name": "DS_PROMETHEUS",
            "type": "datasource",
            "pluginId": "prometheus",
            "value": "Prometheus"
        })
        
        # Update datasource references in panels
        if "dashboard" in dashboard_json and "panels" in dashboard_json["dashboard"]:
            def update_datasource(obj):
                if isinstance(obj, dict):
                    if "datasource" in obj:
                        if isinstance(obj["datasource"], dict):
                            if obj["datasource"].get("type") == "prometheus" or obj["datasource"].get("uid"):
                                obj["datasource"]["uid"] = "Prometheus"
                                obj["datasource"]["type"] = "prometheus"
                        elif isinstance(obj["datasource"], str):
                            obj["datasource"] = {"type": "prometheus", "uid": "Prometheus"}
                    # Recursively update nested objects
                    for value in obj.values():
                        if isinstance(value, (dict, list)):
                            update_datasource(value)
                    return obj
                elif isinstance(obj, list):
                    for item in obj:
                        update_datasource(item)
                    return obj
                return obj
            
            update_datasource(dashboard_json["dashboard"])
        
        # Import dashboard
        print("  Importing dashboard to Grafana-VMware...")
        response = httpx.post(
            f"{GRAFANA_VMWARE_URL}/api/dashboards/db",
            json=dashboard_json,
            auth=auth,
            timeout=30
        )
        
        if response.status_code == 200:
            print(f"  ✓ VMware vSphere Overview dashboard imported (UID: {VMWARE_DASHBOARD_UID})")
            return True
        else:
            print(f"  ✗ Failed to import dashboard: {response.status_code} - {response.text[:200]}")
            return False
            
    except Exception as e:
        print(f"  ✗ Error importing dashboard: {e}")
        import traceback
        traceback.print_exc()
        return False

def init_grafana_vmware():
    """Initialize Grafana-VMware with datasource and dashboard"""
    if not wait_for_grafana_vmware():
        print("✗ Grafana-VMware initialization failed - Grafana-VMware is not ready")
        return False
    
    auth = get_grafana_auth()
    if not auth:
        print("✗ Grafana-VMware initialization failed - Could not authenticate")
        return False
    
    success = True
    success &= create_prometheus_vmware_datasource(auth)
    success &= import_vmware_dashboard(auth)
    
    if success:
        print("✓ Grafana-VMware initialization completed successfully")
    else:
        print("⚠ Grafana-VMware initialization completed with warnings")
    
    return success

if __name__ == "__main__":
    init_grafana_vmware()

