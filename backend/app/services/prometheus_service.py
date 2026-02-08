"""Service for managing Prometheus file-based service discovery"""
from sqlalchemy.orm import Session
from typing import List, Dict
from app.models.vm import VM, PowerState
from app.core.logging import get_logger
import json
import os
import asyncio

logger = get_logger(__name__)


class PrometheusService:
    """Service for Prometheus integration"""
    
    def __init__(self, db: Session):
        self.db = db
        # Prometheus file-based service discovery directory
        # This should be mounted in docker-compose
        # Prometheus file-based service discovery directory
        # Mounted from docker-compose: ./prometheus/sd:/tmp/prometheus-sd
        self.sd_dir = os.getenv("PROMETHEUS_SD_DIR", "/tmp/prometheus-sd")
        os.makedirs(self.sd_dir, exist_ok=True)
    
    async def update_prometheus_targets_async(self) -> bool:
        """Update Prometheus file-based service discovery targets from VM database (async)"""
        try:
            # Get all powered-on VMs with IP addresses
            # IP adresi olan VM'leri bul (hem eski hem yeni kolon)
            from sqlalchemy import or_
            vms = self.db.query(VM).filter(
                VM.power_state == PowerState.POWERED_ON,
                or_(
                VM.ip_address.isnot(None),
                    VM.encrypted_ip_address.isnot(None)
                )
            ).all()
            # Python tarafında IP adresi olanları filtrele
            vms = [vm for vm in vms if vm.get_ip_address and vm.get_ip_address.strip()]
            
            if not vms:
                # No VMs, write empty list
                sd_file = os.path.join(self.sd_dir, "vms.json")
                with open(sd_file, 'w') as f:
                    json.dump([], f, indent=2)
                logger.info("No VMs found, cleared Prometheus targets")
                return True
            
            # Node-exporter feature removed - write empty targets list
            # PrometheusService is kept for backward compatibility but no longer adds node-exporter targets
            targets = []
            
            # Write to file in Prometheus file-based service discovery format
            sd_file = os.path.join(self.sd_dir, "vms.json")
            with open(sd_file, 'w') as f:
                json.dump(targets, f, indent=2)
            
            logger.info(f"Prometheus targets updated: {len(targets)} targets (node-exporter feature removed)")
            return True
            
        except Exception as e:
            logger.error(f"Failed to update Prometheus targets: {e}")
            return False
    
    def update_prometheus_targets(self) -> bool:
        """Update Prometheus file-based service discovery targets from VM database (sync wrapper)"""
        try:
            # Run async function in sync context
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # If loop is already running, create a new task
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as executor:
                    future = executor.submit(asyncio.run, self.update_prometheus_targets_async())
                    return future.result()
            else:
                return asyncio.run(self.update_prometheus_targets_async())
        except RuntimeError:
            # No event loop, create one
            return asyncio.run(self.update_prometheus_targets_async())
        except Exception as e:
            logger.error(f"Failed to update Prometheus targets: {e}")
            return False
    
    def get_targets_count(self) -> int:
        """Get number of targets currently configured"""
        try:
            sd_file = os.path.join(self.sd_dir, "vms.json")
            if not os.path.exists(sd_file):
                return 0
            
            with open(sd_file, 'r') as f:
                targets = json.load(f)
                return len(targets)
        except Exception as e:
            logger.error(f"Failed to read Prometheus targets: {e}")
            return 0
    
    def add_vm_target(self, ip_address: str, hostname: str, vm_id: str = None, vm_name: str = None) -> bool:
        """Add a single VM target to Prometheus vms.json file"""
        try:
            ip_address = ip_address.strip() if ip_address else ""
            hostname = hostname.strip() if hostname else ""
            
            if not ip_address:
                logger.error("Cannot add Prometheus target: IP address is empty")
                return False
            
            if not hostname:
                logger.warning(f"Hostname is empty for IP {ip_address}, using IP as hostname")
                hostname = ip_address
            
            sd_file = os.path.join(self.sd_dir, "vms.json")
            logger.info(f"Adding Prometheus target to file: {sd_file} for {hostname} ({ip_address})")
            
            # Ensure directory exists
            os.makedirs(self.sd_dir, exist_ok=True)
            
            # Read existing targets
            targets = []
            if os.path.exists(sd_file):
                try:
                    with open(sd_file, 'r') as f:
                        targets = json.load(f)
                        if not isinstance(targets, list):
                            logger.warning(f"Invalid targets file format, starting with empty list")
                            targets = []
                        else:
                            logger.info(f"Read {len(targets)} existing targets from {sd_file}")
                except (json.JSONDecodeError, IOError) as e:
                    logger.warning(f"Failed to read existing targets file: {e}, starting with empty list")
                    targets = []
            else:
                logger.info(f"Targets file does not exist yet, creating new one: {sd_file}")
            
            # Node-exporter feature removed - this method is kept for backward compatibility but does nothing
            logger.warning(f"add_vm_target called but node-exporter feature is removed. Ignoring target: {hostname} ({ip_address})")
            return False
            
            # Check if target already exists (by IP address) - DISABLED
            # target_ip_port = f"{ip_address}:9100"
            # existing_index = None
            # for i, target in enumerate(targets):
            #     if target.get("targets") and len(target["targets"]) > 0:
            #         if target["targets"][0] == target_ip_port:
            #             existing_index = i
            #             logger.info(f"Target with IP {ip_address} already exists at index {i}, will update")
            #             break
            
            # Create or update target entry - DISABLED
            # target_entry = {
            #     "targets": [target_ip_port],
            #     "labels": {
            #         "instance": f"{hostname}:9100",
            #         "hostname": hostname,
            #         "vm_id": vm_id or "0",
            #         "vm_name": vm_name or hostname,
            #         "ip_address": ip_address,
            #         "job": "node-exporter"
            #     }
            # }
            
            if existing_index is not None:
                # Update existing target
                targets[existing_index] = target_entry
                logger.info(f"Updated Prometheus target for {hostname} ({ip_address}) - VM ID: {vm_id or '0'}")
            else:
                # Add new target
                targets.append(target_entry)
                logger.info(f"Added new Prometheus target for {hostname} ({ip_address}) - VM ID: {vm_id or '0'}")
            
            # Write back to file
            try:
                with open(sd_file, 'w') as f:
                    json.dump(targets, f, indent=2)
                logger.info(f"Successfully wrote {len(targets)} targets to {sd_file}")
                
                # Verify file was written correctly
                if os.path.exists(sd_file):
                    file_size = os.path.getsize(sd_file)
                    logger.info(f"Target file verified: {sd_file} ({file_size} bytes)")
                else:
                    logger.error(f"Target file was not created: {sd_file}")
                    return False
                    
            except IOError as e:
                logger.error(f"Failed to write targets file: {e}")
                return False
            
            logger.info(f"Successfully added/updated Prometheus target: {hostname} ({ip_address}) - Total targets: {len(targets)}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to add VM target to Prometheus: {e}", exc_info=True)
            return False

