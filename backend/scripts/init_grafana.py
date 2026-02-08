"""Grafana initialization script - creates Prometheus datasource and Node Exporter dashboard"""
import httpx
import os
import time
from app.core.config import settings

GRAFANA_URL = os.getenv("GRAFANA_URL", getattr(settings, 'GRAFANA_URL', "http://grafana:3000"))
GRAFANA_ADMIN_USER = os.getenv("GRAFANA_ADMIN_USER", getattr(settings, 'GRAFANA_ADMIN_USER', "admin"))
GRAFANA_ADMIN_PASSWORD = os.getenv("GRAFANA_ADMIN_PASSWORD", getattr(settings, 'GRAFANA_ADMIN_PASSWORD', "admin123"))

def wait_for_grafana(max_retries=30, delay=2):
    """Wait for Grafana to be ready"""
    print("Waiting for Grafana to be ready...")
    for i in range(max_retries):
        try:
            response = httpx.get(f"{GRAFANA_URL}/api/health", timeout=5)
            if response.status_code == 200:
                print("✓ Grafana is ready")
                return True
        except Exception as e:
            if i < max_retries - 1:
                print(f"  Retrying... ({i+1}/{max_retries})")
                time.sleep(delay)
            else:
                print(f"✗ Grafana is not ready: {e}")
                return False
    return False

def get_grafana_auth():
    """Get Grafana API authentication - use basic auth directly"""
    # Use basic auth directly - simpler and more reliable
    return (GRAFANA_ADMIN_USER, GRAFANA_ADMIN_PASSWORD)

def create_prometheus_datasource(auth):
    """Create Prometheus datasource in Grafana"""
    print("Creating Prometheus datasource...")
    
    # Check if Prometheus is available
    prometheus_urls = [
        "http://prometheus:9090",  # Internal Docker network URL (preferred)
        "http://localhost:9090",    # Host URL (fallback)
    ]
    
    # Try to find working Prometheus URL
    prometheus_url = None
    for url in prometheus_urls:
        try:
            response = httpx.get(f"{url}/api/v1/status/config", timeout=2)
            if response.status_code == 200:
                prometheus_url = url
                print(f"  Found Prometheus at: {url}")
                break
        except:
            continue
    
    # If Prometheus not found, use testdata datasource instead
    if not prometheus_url:
        print("  ⚠ Prometheus not found, creating TestData datasource instead")
        datasource_config = {
            "name": "Prometheus",
            "type": "testdata",
            "access": "proxy",
            "isDefault": True,
        }
    else:
        datasource_config = {
            "name": "Prometheus",
            "type": "prometheus",
            "url": prometheus_url,
            "access": "proxy",
            "isDefault": True,
            "jsonData": {
                "httpMethod": "POST"
            }
        }
    
    try:
        # Check if datasource already exists
        response = httpx.get(
            f"{GRAFANA_URL}/api/datasources/name/Prometheus",
            auth=auth,
            timeout=10
        )
        
        if response.status_code == 200:
            existing_datasource = response.json()
            # Update existing datasource if URL is wrong (localhost -> prometheus)
            if existing_datasource.get("url") and "localhost" in existing_datasource.get("url", ""):
                datasource_id = existing_datasource.get("id")
                if prometheus_url and "prometheus:9090" in prometheus_url:
                    print(f"  Updating existing datasource URL from localhost to prometheus:9090")
                    update_response = httpx.put(
                        f"{GRAFANA_URL}/api/datasources/{datasource_id}",
                        json=datasource_config,
                        auth=auth,
                        timeout=10
                    )
                    if update_response.status_code == 200:
                        print("✓ Prometheus datasource URL updated")
                        return True
            
            print("✓ Prometheus datasource already exists")
            return True
        
        # Create datasource
        response = httpx.post(
            f"{GRAFANA_URL}/api/datasources",
            json=datasource_config,
            auth=auth,
            timeout=10
        )
        
        if response.status_code == 200:
            print("✓ Prometheus datasource created")
            return True
        elif response.status_code == 409:
            print("✓ Prometheus datasource already exists (409)")
            return True
        else:
            print(f"⚠ Failed to create datasource: {response.status_code} - {response.text}")
            print("  Note: You can create it manually in Grafana UI")
            return False
    except Exception as e:
        print(f"⚠ Error creating datasource: {e}")
        print("  Note: You can create it manually in Grafana UI")
        return False

def import_node_exporter_dashboard(auth):
    """Import Node Exporter dashboard from Grafana.com"""
    print("Importing Node Exporter dashboard...")
    
    # Grafana.com dashboard ID 1860 is the official Node Exporter dashboard
    dashboard_id = 1860
    
    try:
        # Import dashboard from Grafana.com
        response = httpx.post(
            f"{GRAFANA_URL}/api/dashboards/db",
            json={
                "dashboard": {
                    "id": None,
                    "uid": "node-exporter",
                    "title": "Node Exporter",
                    "tags": ["node-exporter", "prometheus"],
                    "timezone": "browser",
                    "schemaVersion": 16,
                    "version": 0,
                    "refresh": "30s",
                    "panels": [],
                    "templating": {
                        "list": [
                            {
                                "name": "instance",
                                "type": "query",
                                "label": "Instance",
                                "datasource": "Prometheus",
                                "query": "label_values(node_uname_info, instance)",
                                "current": {
                                    "text": "localhost:9100",
                                    "value": "localhost:9100"
                                },
                                "options": []
                            }
                        ]
                    }
                },
                "overwrite": True,
                "inputs": [
                    {
                        "name": "DS_PROMETHEUS",
                        "type": "datasource",
                        "pluginId": "prometheus",
                        "value": "Prometheus"
                    }
                ]
            },
            auth=auth,
            timeout=30
        )
        
        if response.status_code == 200:
            # Check if dashboard has panels
            dashboard_data = response.json()
            if dashboard_data.get("dashboard", {}).get("panels"):
                print("✓ Node Exporter dashboard imported")
                return True
            else:
                print("  Dashboard imported but empty, trying Grafana.com...")
        else:
            print(f"  First attempt failed ({response.status_code}), trying Grafana.com...")
        
        # Always try importing from Grafana.com public API for full dashboard
        print("  Importing from Grafana.com...")
        try:
            # Get dashboard JSON from Grafana.com
            import_response = httpx.get(
                f"https://grafana.com/api/dashboards/{dashboard_id}/revisions/latest/download",
                timeout=30
            )
            if import_response.status_code == 200:
                dashboard_json = import_response.json()
                
                # Grafana.com returns dashboard directly, not wrapped in "dashboard" key
                # But API expects {"dashboard": {...}, "overwrite": true}
                if "dashboard" not in dashboard_json:
                    # Wrap it in dashboard key
                    dashboard_data = dashboard_json
                    dashboard_json = {"dashboard": dashboard_data, "overwrite": True}
                
                dashboard_json["dashboard"]["uid"] = "node-exporter"
                dashboard_json["dashboard"]["id"] = None
                dashboard_json["overwrite"] = True
                
                # Update datasource references
                if "inputs" in dashboard_json:
                    for inp in dashboard_json["inputs"]:
                        if inp.get("name") == "DS_PROMETHEUS":
                            inp["value"] = "Prometheus"
                elif "dashboard" in dashboard_json:
                    # Add inputs if not present
                    dashboard_json["inputs"] = [{
                        "name": "DS_PROMETHEUS",
                        "type": "datasource",
                        "pluginId": "prometheus",
                        "value": "Prometheus"
                    }]
                
                # Also update datasource references in panels
                if "dashboard" in dashboard_json and "panels" in dashboard_json["dashboard"]:
                    for panel in dashboard_json["dashboard"]["panels"]:
                        if "datasource" in panel:
                            if isinstance(panel["datasource"], dict):
                                if panel["datasource"].get("type") == "prometheus" or panel["datasource"].get("uid"):
                                    panel["datasource"]["uid"] = "Prometheus"
                                    panel["datasource"]["type"] = "prometheus"
                            elif isinstance(panel["datasource"], str):
                                # If it's a string, it might be the datasource name
                                panel["datasource"] = {"type": "prometheus", "uid": "Prometheus"}
                
                response = httpx.post(
                    f"{GRAFANA_URL}/api/dashboards/db",
                    json=dashboard_json,
                    auth=auth,
                    timeout=30
                )
                
                if response.status_code == 200:
                    print("✓ Node Exporter dashboard imported from Grafana.com")
                    return True
                else:
                    print(f"⚠ Failed to import from Grafana.com: {response.status_code} - {response.text[:200]}")
            else:
                print(f"⚠ Could not download from Grafana.com: {import_response.status_code}")
        except Exception as e2:
            print(f"⚠ Could not import from Grafana.com: {e2}")
        
        print("  Note: You can import it manually from Grafana.com (Dashboard ID: 1860)")
        return False
    except Exception as e:
        print(f"✗ Error importing dashboard: {e}")
        return False

def init_grafana():
    """Initialize Grafana with datasource and dashboard"""
    if not wait_for_grafana():
        print("✗ Grafana initialization failed - Grafana is not ready")
        return False
    
    auth = get_grafana_auth()
    if not auth:
        print("✗ Grafana initialization failed - Could not authenticate")
        return False
    
    success = True
    success &= create_prometheus_datasource(auth)
    # Node Exporter dashboard import removed - feature no longer supported
    # success &= import_node_exporter_dashboard(auth)
    
    if success:
        print("✓ Grafana initialization completed successfully")
    else:
        print("⚠ Grafana initialization completed with warnings")
    
    return success

if __name__ == "__main__":
    init_grafana()

