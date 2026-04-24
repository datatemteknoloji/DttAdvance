from typing import List, Dict, Any, Optional, Callable
from pyVim.connect import SmartConnect, Disconnect
from pyVmomi import vim, vmodl
import ssl
import requests
from requests import Session
from urllib3.exceptions import InsecureRequestWarning
import urllib3
import os
import time
from datetime import datetime
from app.adapters.vcenter.base import VCenterAdapter, VMInfo
from app.core.logging import get_logger

# CA sertifikası yolu (production'da otomatik mount edilir)
VCENTER_CA_CERT_PATH = "/app/certs/vcenter-ca.pem"

# VirtualMachineTicketType enum'u için
try:
    from pyVmomi.VmomiSupport import VirtualMachineTicketType
except ImportError:
    # Eğer enum bulunamazsa, string değerleri kullan
    VirtualMachineTicketType = None

logger = get_logger(__name__)

# self-signed sertifikalar için yalnızca bu adapter özelinde uyarıları kapat
urllib3.disable_warnings(InsecureRequestWarning)

# Global tagging session pool - thread-safe session reuse için
# Key: (hostname, port, username) -> (session, base_url, last_used, created_at)
_tagging_session_pool: Dict[tuple, tuple] = {}
_tagging_session_pool_lock = None

def _get_tagging_session_lock():
    """Thread-safe lock for tagging session pool"""
    global _tagging_session_pool_lock
    if _tagging_session_pool_lock is None:
        import threading
        _tagging_session_pool_lock = threading.Lock()
    return _tagging_session_pool_lock

# Session timeout ayarları
TAGGING_SESSION_TIMEOUT_SECONDS = 300  # 5 dakika - session'ın maksimum ömrü
TAGGING_SESSION_IDLE_TIMEOUT_SECONDS = 60  # 1 dakika - kullanılmadığında kapat

# Singleton Redis clients for task cancellation and progress tracking
# Bu client'lar connection leak'i önlemek için singleton pattern kullanır
_redis_client_cancel = None
_redis_client_progress = None

def get_redis_client_cancel():
    """Singleton Redis client for cancel flag (decode_responses=False)"""
    global _redis_client_cancel
    if _redis_client_cancel is None:
        import redis
        from app.core.config import settings
        try:
            _redis_client_cancel = redis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                db=settings.REDIS_DB,
                decode_responses=False,  # Bytes olarak oku
                socket_connect_timeout=5,
                socket_timeout=5,
                retry_on_timeout=True
            )
            # Test connection
            _redis_client_cancel.ping()
            logger.info("Redis client initialized for task cancellation")
        except Exception as e:
            logger.warning(f"Redis connection failed for task cancellation: {e}")
            _redis_client_cancel = None
    return _redis_client_cancel

def get_redis_client_progress():
    """Singleton Redis client for progress tracking (decode_responses=True)"""
    global _redis_client_progress
    if _redis_client_progress is None:
        import redis
        from app.core.config import settings
        try:
            _redis_client_progress = redis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                db=settings.REDIS_DB,
                decode_responses=True,  # String olarak döner (JSON parse için)
                socket_connect_timeout=5,
                socket_timeout=5,
                retry_on_timeout=True
            )
            # Test connection
            _redis_client_progress.ping()
            logger.info("Redis client initialized for progress tracking")
        except Exception as e:
            logger.warning(f"Redis connection failed for progress tracking: {e}")
            _redis_client_progress = None
    return _redis_client_progress


class PyVmomiAdapter(VCenterAdapter):
    """pyVmomi ile vCenter entegrasyonu"""
    
    def __init__(self, hostname: str, port: int, username: str, password: str, vcenter_id: Optional[int] = None):
        self.hostname = hostname
        self.port = port
        self.username = username
        self.password = password
        self.vcenter_id = vcenter_id
        self.service_instance = None
        self.content = None
        # vSphere Tagging (vAPI) entegrasyonu için alanlar
        self._tag_session: Optional[Session] = None
        self._tag_base_url: Optional[str] = None
        self._tag_cache: Dict[str, Dict[str, str]] = {}
    
    def _resolve_hostname(self, hostname: str) -> str:
        """Hostname'i çözümle - DNS yoksa host /etc/hosts'u kontrol et"""
        import socket
        
        # Önce normal DNS ile dene
        try:
            socket.gethostbyname(hostname)
            return hostname  # DNS ile çözümlendi, hostname'i olduğu gibi kullan
        except socket.gaierror:
            # DNS çözümlemesi başarısız, host /etc/hosts'u kontrol et
            logger.info(f"DNS çözümlemesi başarısız: {hostname}, /etc/hosts_host kontrol ediliyor...")
            
            hosts_file = '/etc/hosts_host'
            if not os.path.exists(hosts_file):
                logger.warning(f"Host /etc/hosts dosyası mount edilmemiş: {hosts_file}")
                return hostname  # Dosya yoksa hostname'i olduğu gibi döndür
            
            try:
                with open(hosts_file, 'r') as f:
                    for line in f:
                        line = line.strip()
                        if not line or line.startswith('#'):
                            continue
                        parts = line.split()
                        if len(parts) >= 2:
                            ip = parts[0]
                            aliases = parts[1:]
                            if hostname in aliases:
                                logger.info(f"Host /etc/hosts'ta bulundu: {hostname} → {ip}")
                                return ip  # IP'yi döndür
            except Exception as e:
                logger.error(f"Host /etc/hosts okuma hatası: {e}")
            
            return hostname  # Bulunamadıysa hostname'i olduğu gibi döndür
    
    def _get_vcenter_ssl_context(self) -> ssl.SSLContext:
        """vCenter SSL context oluştur (CA sertifikası varsa kullan)"""
        # vCenter ID varsa, o vCenter'a özel sertifikayı kullan
        if self.vcenter_id:
            cert_path = f"/app/certs/vcenter-{self.vcenter_id}-ca.pem"
        else:
            # Geriye dönük uyumluluk için eski yolu da kontrol et
            cert_path = VCENTER_CA_CERT_PATH
        
        if os.path.exists(cert_path):
            logger.info(f"vCenter CA sertifikası bulundu: {cert_path}")
            # CA sertifikası ile doğrulanmış SSL context
            context = ssl.create_default_context()
            context.load_verify_locations(cert_path)
            
            # Hostname IP mi FQDN mi kontrol et - SSL sertifikası kontrolünü buna göre ayarla
            import ipaddress
            try:
                ipaddress.ip_address(self.hostname)
                # IP adresi → hostname kontrolü yapma (sertifika IP için verilmiş)
                context.check_hostname = False
                logger.debug(f"Hostname IP adresi: {self.hostname} → check_hostname=False")
            except ValueError:
                # FQDN → hostname kontrolü yap (sertifika FQDN için verilmiş)
                context.check_hostname = True
                logger.debug(f"Hostname FQDN: {self.hostname} → check_hostname=True")
            
            return context
        else:
            logger.debug(f"vCenter CA sertifikası bulunamadı: {cert_path} (SSL doğrulama devre dışı)")
            # CA sertifikası yoksa, doğrulama yapmadan bağlan (mevcut davranış)
            return ssl._create_unverified_context()
    
    def connect(self) -> bool:
        """vCenter'a bağlan"""
        try:
            # Hostname'i çözümle (DNS yoksa /etc/hosts_host kontrol et) - sadece log için
            resolved = self._resolve_hostname(self.hostname)
            logger.info(f"Hostname resolved: {self.hostname} → {resolved}")
            
            # SSL context (IP/FQDN'e göre check_hostname dinamik olarak ayarlanır)
            context = self._get_vcenter_ssl_context()
            
            # FQDN ile bağlan (SSL sertifikası FQDN için verilmiş, IP ise IP ile bağlanır)
            # check_hostname ayarı _get_vcenter_ssl_context içinde dinamik olarak yapıldı
            self.service_instance = SmartConnect(
                host=self.hostname,  # Orijinal hostname kullan (FQDN veya IP)
                user=self.username,
                pwd=self.password,
                port=self.port,
                sslContext=context,
            )
            
            self.content = self.service_instance.RetrieveContent()
            logger.info("vcenter_connected", hostname=self.hostname)
            return True
        except Exception as e:
            logger.error("vcenter_connection_failed", hostname=self.hostname, error=str(e))
            return False
    
    def disconnect(self) -> None:
        """Bağlantıyı kapat (instance-level session'ı kapat, pool'daki session'ı bırak)"""
        if self.service_instance:
            Disconnect(self.service_instance)
            self.service_instance = None
            self.content = None
        # Instance-level session'ı temizle (pool'daki session kalır, başka instance'lar kullanabilir)
        self._tag_session = None
        self._tag_base_url = None
    
    @staticmethod
    def cleanup_tagging_session_pool():
        """Tagging session pool'unu temizle (idle/timeout session'ları kapat)."""
        lock = _get_tagging_session_lock()
        now = time.time()
        keys_to_remove = []
        
        with lock:
            for pool_key, (session, base_url, last_used, created_at) in _tagging_session_pool.items():
                # Timeout veya idle kontrolü
                if (now - created_at > TAGGING_SESSION_TIMEOUT_SECONDS or 
                    now - last_used > TAGGING_SESSION_IDLE_TIMEOUT_SECONDS):
                    keys_to_remove.append(pool_key)
            
            # Eski session'ları kapat ve pool'dan çıkar
            for key in keys_to_remove:
                session, _, _, _ = _tagging_session_pool[key]
                try:
                    session.close()
                except Exception:
                    pass
                del _tagging_session_pool[key]
                logger.debug(f"Cleaned up tagging session for {key[0]}")
        
        if keys_to_remove:
            logger.info(f"Cleaned up {len(keys_to_remove)} idle/timeout tagging sessions")
    
    def _get_vm_by_id(self, vm_id: str) -> Optional[vim.VirtualMachine]:
        """VMware VM objesi getir"""
        if not self.content:
            return None
        
        container = self.content.rootFolder
        view_type = [vim.VirtualMachine]
        recursive = True
        
        container_view = self.content.viewManager.CreateContainerView(
            container, view_type, recursive
        )
        
        for vm in container_view.view:
            if vm._moId == vm_id:
                container_view.Destroy()
                return vm
        
        container_view.Destroy()
        return None
    
    def get_vcenter_info(self) -> dict:
        """vCenter bilgilerini al (VMware'den gerçek ad, versiyon vb.)"""
        if not self.content or not self.content.about:
            return {}
        
        try:
            about = self.content.about
            return {
                "name": self.hostname,  # Gerçek vCenter hostname (bağlantı hostname'i)
                "fullName": about.fullName,  # Tam ad (örn: "VMware vCenter Server 7.0.3")
                "version": about.version,  # Versiyon (örn: "7.0.3")
                "build": about.build,  # Build number
                "instanceUuid": about.instanceUuid,  # Benzersiz ID
                "osType": about.osType,  # İşletim sistemi tipi
                "productName": about.name,  # Product name (örn: "VMware vCenter Server")
            }
        except Exception as e:
            logger.error(f"Failed to get vCenter info: {e}")
            return {}
    
    def get_all_vms(self) -> List[VMInfo]:
        """Tüm VM'leri getir (VMware PropertyCollector API ile ultra-optimize)"""
        if not self.content:
            return []
        
        try:
            # ContainerView oluştur
            container = self.content.rootFolder
            view_type = [vim.VirtualMachine]
            container_view = self.content.viewManager.CreateContainerView(
                container, view_type, recursive=True
            )
            
            # PropertyCollector API ile TEK API çağrısında TÜM VM'lerin bilgilerini çek
            vm_properties = self._collect_properties_optimized(container_view)

            # runtime.host çoğu zaman MoRef; HostSystem adlarını tek ContainerView ile eşle (VM Monitoring host filtresi).
            host_moid_to_name: dict[str, str] = {}
            try:
                host_view = self.content.viewManager.CreateContainerView(
                    self.content.rootFolder, [vim.HostSystem], recursive=True
                )
                for h in host_view.view:
                    try:
                        if getattr(h, "name", None):
                            host_moid_to_name[str(h._moId)] = str(h.name).strip()
                    except Exception:
                        continue
                host_view.Destroy()
            except Exception as e:
                logger.warning("get_all_vms: host name map failed: %s", e)
            
            # PERFORMANS OPTİMİZASYONU: Tüm VM'lerin tag'lerini batch olarak çek
            import time
            tag_fetch_start = time.time()
            vm_moids = [vm_props.get("obj")._moId for vm_props in vm_properties if vm_props.get("obj")]
            all_tags = self._get_all_vm_tags_batch(vm_moids) if vm_moids else {}
            tag_fetch_duration = time.time() - tag_fetch_start
            if all_tags:
                tags_count = sum(len(tags) for tags in all_tags.values())
                logger.info(f"⏱️ Tag fetch total: {tag_fetch_duration:.2f}s ({len(vm_moids)} VMs, {tags_count} tags)")
            else:
                logger.warning(f"⏱️ Tag fetch failed or skipped: {tag_fetch_duration:.2f}s ({len(vm_moids)} VMs) - Tags will be empty. Check vCenter session limit.")
            
            # VM'leri hızlıca oluştur
            vms = []
            for vm_props in vm_properties:
                try:
                    # Power state - VMware enum'ından string'e çevir
                    runtime_state = vm_props.get("runtime.powerState")
                    
                    # Direkt enum karşılaştırması (en güvenli yöntem)
                    if runtime_state == vim.VirtualMachinePowerState.poweredOn:
                        power_state = "poweredOn"
                    elif runtime_state == vim.VirtualMachinePowerState.poweredOff:
                        power_state = "poweredOff"
                    elif runtime_state == vim.VirtualMachinePowerState.suspended:
                        power_state = "suspended"
                    else:
                        power_state = "unknown"
                    
                    # ISO mount durumu (disk size hesaplaması kaldırıldı - sadece VM Detay sayfasından alınacak)
                    iso_mounted = False
                    iso_mounted_path = None
                    vm_name = vm_props.get('name', 'unknown')
                    
                    # PropertyCollector'dan gelen device listesi - Sadece ISO mount için
                    if "config.hardware.device" in vm_props and vm_props["config.hardware.device"]:
                        devices = vm_props["config.hardware.device"]
                        try:
                            for dev in devices:
                                if isinstance(dev, vim.vm.device.VirtualCdrom):
                                    # ISO mount durumunu kontrol et
                                    backing = getattr(dev, "backing", None)
                                    connectable = getattr(dev, "connectable", None)
                                    
                                    # Connectable kontrolü: Device connected olmalı
                                    is_connected = connectable and getattr(connectable, "connected", False) if connectable else False
                                    
                                    # Sadece ISO backing, geçerli bir fileName VE connected ise mounted kabul et
                                    if isinstance(backing, vim.vm.device.VirtualCdrom.IsoBackingInfo):
                                        file_name = getattr(backing, "fileName", None)
                                        if file_name and is_connected:
                                            iso_mounted = True
                                            iso_mounted_path = file_name
                                            break  # İlk mounted ISO'yu bulduk, devam etmeye gerek yok
                        except Exception as e:
                            logger.debug(f"ISO mount check failed for VM {vm_name}: {e}")
                    
                    # VMware tag'lerini batch sonuçlarından al (optimize edilmiş)
                    vm_moid = vm_props.get("obj")._moId
                    tags = all_tags.get(vm_moid, [])

                    # VM Tools Version
                    tools_version = vm_props.get("guest.toolsVersion")
                    if not tools_version:
                        tools_version = vm_props.get("config.tools.toolsVersion")
                    # If toolsVersion is an integer, convert to string
                    if tools_version is not None and isinstance(tools_version, int):
                        tools_version = str(tools_version)

                    esxi_host_name: Optional[str] = None
                    rh = vm_props.get("runtime.host")
                    if rh is not None:
                        try:
                            if isinstance(rh, vim.ManagedObjectReference) and getattr(rh, "type", None) == "HostSystem":
                                esxi_host_name = host_moid_to_name.get(str(rh.value))
                            elif hasattr(rh, "name") and getattr(rh, "name", None):
                                esxi_host_name = str(rh.name).strip()
                        except Exception:
                            esxi_host_name = None

                    meta: Dict[str, Any] = {"vm_tools_version": tools_version}
                    if esxi_host_name:
                        meta["esxi_host_name"] = esxi_host_name

                    vm_info = VMInfo(
                        vm_id=vm_props.get("obj")._moId,
                        name=vm_props.get("name", "Unknown"),
                        ip_address=vm_props.get("guest.ipAddress"),
                        power_state=power_state,
                        cpu_count=vm_props.get("config.hardware.numCPU", 0) or 0,
                        memory_mb=vm_props.get("config.hardware.memoryMB", 0) or 0,
                        os_version=vm_props.get("guest.guestFullName"),
                        tags=tags or [],
                        metadata=meta,
                        disk_count=None,  # Disk size hesaplaması kaldırıldı - sadece VM Detay sayfasından alınacak
                        disk_total_gb=None,  # Disk size hesaplaması kaldırıldı - sadece VM Detay sayfasından alınacak
                        iso_mounted=iso_mounted,  # False veya True (her zaman set edilir)
                        iso_mounted_path=iso_mounted_path,  # None veya ISO path
                    )
                    vms.append(vm_info)
                except Exception as e:
                    logger.warning(f"Failed to process VM properties: {e}")
                    continue
            
            container_view.Destroy()
            logger.info(f"Processed {len(vms)} VMs from vCenter")
            return vms
            
        except Exception as e:
            logger.error(f"get_all_vms failed: {e}", exc_info=True)
            return []
    
    def _collect_properties_optimized(self, container_view):
        """VMware PropertyCollector API - TEK çağrıda tüm VM property'leri
        
        Bu VMware'nin en performanslı veri çekme yöntemidir.
        127 API çağrısı yerine 1 API çağrısı yapar.
        """
        try:
            collector = self.content.propertyCollector
            
            # Çekmek istediğimiz property'ler
            properties = [
                "name",
                "config.hardware.numCPU",
                "config.hardware.memoryMB",
                "runtime.powerState",
                "guest.ipAddress",
                "guest.guestFullName",
                "guest.toolsVersion",
                "config.tools.toolsVersion",
                "runtime.host",
                # ISO mount durumu için cihaz listesi (disk size hesaplaması kaldırıldı - sadece VM Detay sayfasından alınacak)
                "config.hardware.device",
            ]
            
            # PropertySpec - Hangi property'leri istiyoruz?
            property_spec = vmodl.query.PropertyCollector.PropertySpec(
                type=vim.VirtualMachine,
                all=False,  # Sadece belirtilen property'ler
                pathSet=properties
            )
            
            # TraversalSpec - ContainerView'ın view property'sini traverse et
            traversal_spec = vmodl.query.PropertyCollector.TraversalSpec(
                name="traverseEntities",
                type=vim.view.ContainerView,
                path="view",
                skip=False
            )
            
            # ObjectSpec - ContainerView'dan başla
            obj_spec = vmodl.query.PropertyCollector.ObjectSpec(
                obj=container_view,
                skip=True,  # ContainerView'ın kendisini skip et
                selectSet=[traversal_spec]
            )
            
            # FilterSpec - PropertySpec ve ObjectSpec'i birleştir
            filter_spec = vmodl.query.PropertyCollector.FilterSpec(
                objectSet=[obj_spec],
                propSet=[property_spec]
            )
            
            # TEK API ÇAĞRISINDA TÜM VM'LERİN BİLGİLERİNİ ÇEK! 🚀
            options = vmodl.query.PropertyCollector.RetrieveOptions()
            result = collector.RetrievePropertiesEx([filter_spec], options)
            
            # Sonuçları parse et
            results = []
            if result:
                for obj_content in result.objects:
                    props_dict = {"obj": obj_content.obj}
                    if obj_content.propSet:
                        for prop in obj_content.propSet:
                            props_dict[prop.name] = prop.val
                    results.append(props_dict)
                
                # Pagination varsa devam et
                while result.token:
                    result = collector.ContinueRetrievePropertiesEx(result.token)
                    if result:
                        for obj_content in result.objects:
                            props_dict = {"obj": obj_content.obj}
                            if obj_content.propSet:
                                for prop in obj_content.propSet:
                                    props_dict[prop.name] = prop.val
                            results.append(props_dict)
            
            logger.info(f"PropertyCollector retrieved {len(results)} VMs in single API call")
            return results
            
        except Exception as e:
            logger.error(f"PropertyCollector failed: {e}", exc_info=True)
            # Fallback: Eski sequential yöntem
            logger.warning("Falling back to sequential property access")
            return self._collect_properties_fallback(container_view.view)

    def get_summary(self) -> Dict[str, Any]:
        """vCenter genel özet bilgileri (CPU/Memory/Storage/VM/Host sayıları)"""
        if not self.content:
            return {}

        try:
            # Host ve datastore özetleri
            container = self.content.rootFolder
            view_type = [vim.HostSystem, vim.Datastore, vim.VirtualMachine]
            container_view = self.content.viewManager.CreateContainerView(
                container, view_type, recursive=True
            )

            hosts: List[vim.HostSystem] = []
            datastores: List[vim.Datastore] = []
            vms: List[vim.VirtualMachine] = []

            for obj in container_view.view:
                if isinstance(obj, vim.HostSystem):
                    hosts.append(obj)
                elif isinstance(obj, vim.Datastore):
                    datastores.append(obj)
                elif isinstance(obj, vim.VirtualMachine):
                    vms.append(obj)

            container_view.Destroy()

            # CPU ve Memory (host üzerinden)
            total_cpu_ghz = 0.0
            used_cpu_ghz = 0.0
            total_mem_gb = 0.0
            used_mem_gb = 0.0

            connected_hosts = 0
            disconnected_hosts = 0
            maintenance_hosts = 0
            host_powered_on = 0
            host_powered_off = 0
            host_standby = 0
            host_inventory_items: List[Dict[str, Any]] = []

            for host in hosts:
                try:
                    hs = host.summary
                    rt = getattr(host, "runtime", None)
                    # CPU
                    cpu_mhz = hs.hardware.cpuMhz or 0
                    cpu_cores = hs.hardware.numCpuCores or 0
                    total_cpu_ghz += (cpu_mhz * cpu_cores) / 1000.0
                    used_cpu_ghz += (hs.quickStats.overallCpuUsage or 0) / 1000.0
                    # Memory
                    total_mem_gb += (hs.hardware.memorySize or 0) / (1024 ** 3)
                    used_mem_gb += (hs.quickStats.overallMemoryUsage or 0) / 1024.0  # MB to GB

                    # Host connection state
                    state = hs.runtime.connectionState
                    if state == "connected":
                        if hs.runtime.inMaintenanceMode:
                            maintenance_hosts += 1
                        else:
                            connected_hosts += 1
                    else:
                        disconnected_hosts += 1

                    # ESXi host power state (vim.HostSystem.PowerState)
                    if rt is not None and getattr(rt, "powerState", None) is not None:
                        try:
                            pws = rt.powerState
                            if pws == vim.HostSystem.PowerState.poweredOn:
                                host_powered_on += 1
                            elif pws == vim.HostSystem.PowerState.poweredOff:
                                host_powered_off += 1
                            elif pws == vim.HostSystem.PowerState.standBy:
                                host_standby += 1
                        except Exception:
                            pass

                    if len(host_inventory_items) < 150:
                        pname = getattr(host, "name", None) or "unknown"
                        pw_s = ""
                        if rt is not None and getattr(rt, "powerState", None) is not None:
                            pw_s = str(rt.powerState)
                        host_inventory_items.append(
                            {"name": pname, "power_state": pw_s}
                        )
                except Exception:
                    continue

            free_cpu_ghz = max(total_cpu_ghz - used_cpu_ghz, 0)
            free_mem_gb = max(total_mem_gb - used_mem_gb, 0)

            # Storage (datastore aggregate)
            total_storage_tb = 0.0
            free_storage_tb = 0.0
            for ds in datastores:
                try:
                    cap = ds.summary.capacity or 0
                    free = ds.summary.freeSpace or 0
                    total_storage_tb += cap / (1024 ** 4)  # bytes to TB
                    free_storage_tb += free / (1024 ** 4)
                except Exception:
                    continue
            used_storage_tb = max(total_storage_tb - free_storage_tb, 0)

            # VM power counts
            powered_on = 0
            powered_off = 0
            suspended = 0
            for vm in vms:
                try:
                    ps = vm.runtime.powerState
                    if ps == vim.VirtualMachinePowerState.poweredOn:
                        powered_on += 1
                    elif ps == vim.VirtualMachinePowerState.poweredOff:
                        powered_off += 1
                    elif ps == vim.VirtualMachinePowerState.suspended:
                        suspended += 1
                except Exception:
                    continue

            return {
                "cpu": {
                    "total_ghz": round(total_cpu_ghz, 2),
                    "used_ghz": round(used_cpu_ghz, 2),
                    "free_ghz": round(free_cpu_ghz, 2),
                },
                "memory": {
                    "total_gb": round(total_mem_gb, 2),
                    "used_gb": round(used_mem_gb, 2),
                    "free_gb": round(free_mem_gb, 2),
                },
                "storage": {
                    "total_tb": round(total_storage_tb, 2),
                    "used_tb": round(used_storage_tb, 2),
                    "free_tb": round(free_storage_tb, 2),
                },
                "vms": {
                    "total": len(vms),
                    "powered_on": powered_on,
                    "powered_off": powered_off,
                    "suspended": suspended,
                },
                "hosts": {
                    "total": len(hosts),
                    "connected": connected_hosts,
                    "disconnected": disconnected_hosts,
                    "maintenance": maintenance_hosts,
                    "powered_on": host_powered_on,
                    "powered_off": host_powered_off,
                    "standby": host_standby,
                    "items": host_inventory_items,
                },
            }
        except Exception as e:
            logger.error(f"get_summary failed: {e}", exc_info=True)
            return {}
    
    def _collect_properties_fallback(self, vm_list):
        """Fallback: Sequential property access (yavaş ama güvenli)"""
        results = []
        for vm in vm_list:
            try:
                props_dict = {
                    "obj": vm,
                    "name": vm.name,
                    "config.hardware.numCPU": vm.config.hardware.numCPU if vm.config and vm.config.hardware else 0,
                    "config.hardware.memoryMB": vm.config.hardware.memoryMB if vm.config and vm.config.hardware else 0,
                    "runtime.powerState": vm.runtime.powerState if vm.runtime else None,
                    "guest.ipAddress": vm.guest.ipAddress if vm.guest else None,
                    "guest.guestFullName": vm.guest.guestFullName if vm.guest else None,
                }
                results.append(props_dict)
            except Exception as e:
                logger.warning(f"Failed to extract VM properties: {e}")
                continue
        return results
    
    def _collect_properties(self, vm_list, vimtype, properties):
        """PropertyCollector API ile toplu property çekme (VMware best practice)
        
        Bu metod tek bir API çağrısında tüm VM'lerin property'lerini çeker.
        Sequential property access'e göre 10x daha hızlıdır.
        """
        if not vm_list:
            return []
            
        try:
            # Her VM için property'leri toplu olarak çek
            results = []
            
            # pyVmomi'de PropertyCollector karmaşıktır, daha basit yöntem kullanacağız:
            # Tüm property'leri bir kerede çekmek yerine, 
            # batch'ler halinde ve caching ile optimize edeceğiz
            
            for vm in vm_list:
                try:
                    props_dict = {"obj": vm}
                    
                    # Property'leri try-except ile güvenli çek
                    for prop_path in properties:
                        try:
                            # Nested property access (örn: "config.hardware.numCPU")
                            parts = prop_path.split('.')
                            value = vm
                            for part in parts:
                                if value is None:
                                    break
                                value = getattr(value, part, None)
                            props_dict[prop_path] = value
                        except Exception:
                            props_dict[prop_path] = None
                    
                    results.append(props_dict)
                except Exception as e:
                    logger.warning(f"Failed to collect properties for VM: {e}")
                    continue
            
            return results
            
        except Exception as e:
            logger.error(f"PropertyCollector batch failed: {e}")
            return []

    # ===== vSphere Tags (vAPI) entegrasyonu =====

    def _get_vcenter_cert_path(self) -> Optional[str]:
        """vCenter sertifika yolunu döndür"""
        if self.vcenter_id:
            cert_path = f"/app/certs/vcenter-{self.vcenter_id}-ca.pem"
            if os.path.exists(cert_path):
                return cert_path
        # Geriye dönük uyumluluk
        if os.path.exists(VCENTER_CA_CERT_PATH):
            return VCENTER_CA_CERT_PATH
        return None

    def _ensure_tagging_session(self) -> None:
        """vSphere Tagging API için HTTP session oluştur (connection pooling ile)."""
        # Önce instance-level session kontrolü (backward compatibility)
        if self._tag_session is not None:
            # Session'ı validate et
            if self._validate_tagging_session(self._tag_session, self._tag_base_url):
                return
            else:
                # Session geçersiz, temizle
                self._tag_session = None
                self._tag_base_url = None
        
        # Global session pool'dan session al veya oluştur
        pool_key = (self.hostname, self.port, self.username)
        lock = _get_tagging_session_lock()
        
        with lock:
            # Pool'dan mevcut session'ı kontrol et
            if pool_key in _tagging_session_pool:
                session, base_url, last_used, created_at = _tagging_session_pool[pool_key]
                now = time.time()
                
                # Session timeout kontrolü
                if now - created_at > TAGGING_SESSION_TIMEOUT_SECONDS:
                    # Session çok eski, kapat ve yeni oluştur
                    logger.debug(f"Tagging session expired (age: {now - created_at:.0f}s), closing")
                    try:
                        session.close()
                    except Exception:
                        pass
                    del _tagging_session_pool[pool_key]
                elif now - last_used > TAGGING_SESSION_IDLE_TIMEOUT_SECONDS:
                    # Session idle, kapat ve yeni oluştur
                    logger.debug(f"Tagging session idle (idle: {now - last_used:.0f}s), closing")
                    try:
                        session.close()
                    except Exception:
                        pass
                    del _tagging_session_pool[pool_key]
                else:
                    # Session geçerli, validate et
                    if self._validate_tagging_session(session, base_url):
                        # Session'ı kullan ve last_used güncelle
                        _tagging_session_pool[pool_key] = (session, base_url, now, created_at)
                        self._tag_session = session
                        self._tag_base_url = base_url
                        logger.debug(f"Reusing existing tagging session for {self.hostname}")
                        return
                    else:
                        # Session geçersiz, kapat ve yeni oluştur
                        logger.debug(f"Tagging session invalid, closing")
                        try:
                            session.close()
                        except Exception:
                            pass
                        del _tagging_session_pool[pool_key]
            
            # Yeni session oluştur
            try:
                base_url = f"https://{self.hostname}:{self.port}"
                session = requests.Session()
                # CA sertifikası varsa kullan, yoksa doğrulama yapma (mevcut davranış)
                cert_path = self._get_vcenter_cert_path()
                if cert_path:
                    logger.debug(f"vCenter CA sertifikası kullanılıyor: {cert_path}")
                    # SSL context oluştur ve hostname kontrolünü devre dışı bırak
                    ssl_context = ssl.create_default_context()
                    ssl_context.load_verify_locations(cert_path)
                    ssl_context.check_hostname = False  # IP adresi ile bağlanıldığında hostname eşleşmesi kontrolünü atla
                    # requests için custom SSL adapter oluştur
                    from requests.adapters import HTTPAdapter
                    
                    class CustomHTTPAdapter(HTTPAdapter):
                        def init_poolmanager(self, *args, **kwargs):
                            kwargs['ssl_context'] = ssl_context
                            # Hostname/IP mismatch durumunda doğrulamayı esnet
                            kwargs['assert_hostname'] = False
                            return super().init_poolmanager(*args, **kwargs)
                    
                    adapter = CustomHTTPAdapter()
                    session.mount('https://', adapter)
                else:
                    logger.debug(f"vCenter CA sertifikası bulunamadı (SSL doğrulama devre dışı)")
                session.verify = False  # self-signed sertifikalar için

                # vAPI session aç (timeout kısaltıldı: 10s -> 5s)
                resp = session.post(
                    f"{base_url}/rest/com/vmware/cis/session",
                    auth=(self.username, self.password),
                    timeout=5,  # Timeout kısaltıldı
                )
                if resp.status_code not in (200, 201):
                    # Session limit hatası kontrolü
                    error_text = resp.text or ""
                    if "maxUserSessionCountReached" in error_text or "session count is limited" in error_text.lower():
                        logger.warning(
                            "vcenter_tagging_session_limit_reached",
                            status_code=resp.status_code,
                            text=resp.text[:500],
                            message="vCenter session limit reached. Tags will not be fetched. Please close unused sessions or increase vCenter session limit.",
                        )
                    else:
                        logger.warning(
                            "vcenter_tagging_session_failed",
                            status_code=resp.status_code,
                            text=resp.text[:500],
                        )
                    return

                # Session'ı pool'a ekle
                now = time.time()
                _tagging_session_pool[pool_key] = (session, base_url, now, now)
                self._tag_session = session
                self._tag_base_url = base_url
                logger.info(f"vcenter_tagging_session_created (pooled)", hostname=self.hostname, pool_size=len(_tagging_session_pool))
            except Exception as e:
                logger.warning("vcenter_tagging_session_error", hostname=self.hostname, error=str(e))
                self._tag_session = None
                self._tag_base_url = None
    
    def _validate_tagging_session(self, session: Session, base_url: str) -> bool:
        """Tagging session'ın geçerli olup olmadığını kontrol et (hafif bir API çağrısı ile)."""
        if not session or not base_url:
            return False
        try:
            # Hafif bir API çağrısı ile session'ı validate et
            resp = session.get(
                f"{base_url}/rest/com/vmware/cis/session",
                timeout=2,  # Kısa timeout
            )
            return resp.status_code in (200, 201)
        except Exception:
            return False
    
    def _update_session_last_used(self) -> None:
        """Session pool'daki last_used timestamp'ini güncelle."""
        if not self._tag_session or not self._tag_base_url:
            return
        pool_key = (self.hostname, self.port, self.username)
        lock = _get_tagging_session_lock()
        with lock:
            if pool_key in _tagging_session_pool:
                session, base_url, _, created_at = _tagging_session_pool[pool_key]
                _tagging_session_pool[pool_key] = (session, base_url, time.time(), created_at)

    def _build_tag_cache(self) -> None:
        """Tag ID -> (category_name, tag_name) cache oluştur."""
        if not self._tag_session or not self._tag_base_url:
            return

        try:
            # Kategorileri al (session pool last_used güncelle)
            self._update_session_last_used()
            cat_resp = self._tag_session.get(
                f"{self._tag_base_url}/rest/com/vmware/cis/tagging/category",
                timeout=10,
            )
            if cat_resp.status_code != 200:
                logger.warning(
                    "vcenter_tagging_category_fetch_failed",
                    status_code=cat_resp.status_code,
                    text=cat_resp.text,
                )
                return
            cat_value = cat_resp.json().get("value", [])

            category_map: Dict[str, str] = {}
            # vSphere API genelde ID listesi döner; gerekirse tek tek detay çek
            if cat_value and isinstance(cat_value[0], str):
                for cat_id in cat_value:
                    try:
                        self._update_session_last_used()
                        detail_resp = self._tag_session.get(
                            f"{self._tag_base_url}/rest/com/vmware/cis/tagging/category/id:{cat_id}",
                            timeout=10,
                        )
                        if detail_resp.status_code != 200:
                            logger.warning(
                                "vcenter_tagging_category_detail_fetch_failed",
                                category_id=cat_id,
                                status_code=detail_resp.status_code,
                                text=detail_resp.text,
                            )
                            continue
                        detail = detail_resp.json().get("value", {})
                        name = detail.get("name", "")
                        if name:
                            category_map[cat_id] = name
                    except Exception as e:
                        logger.warning(
                            "vcenter_tagging_category_detail_error",
                            category_id=cat_id,
                            error=str(e),
                        )
            elif cat_value and isinstance(cat_value[0], dict):
                # Bazı sürümlerde zaten dict listesi döner
                for c in cat_value:
                    cid = c.get("id")
                    if not cid:
                        continue
                    name = c.get("name", "")
                    if name:
                        category_map[cid] = name

            # Tag'leri al
            self._update_session_last_used()
            tag_resp = self._tag_session.get(
                f"{self._tag_base_url}/rest/com/vmware/cis/tagging/tag",
                timeout=10,
            )
            if tag_resp.status_code != 200:
                logger.warning(
                    "vcenter_tagging_tag_fetch_failed",
                    status_code=tag_resp.status_code,
                    text=tag_resp.text,
                )
                return
            tag_value = tag_resp.json().get("value", [])

            cache: Dict[str, Dict[str, str]] = {}
            if tag_value and isinstance(tag_value[0], str):
                # ID listesi gelmişse detay endpoint'i kullan
                for tag_id in tag_value:
                    try:
                        self._update_session_last_used()
                        detail_resp = self._tag_session.get(
                            f"{self._tag_base_url}/rest/com/vmware/cis/tagging/tag/id:{tag_id}",
                            timeout=10,
                        )
                        if detail_resp.status_code != 200:
                            logger.warning(
                                "vcenter_tagging_tag_detail_fetch_failed",
                                tag_id=tag_id,
                                status_code=detail_resp.status_code,
                                text=detail_resp.text,
                            )
                            continue
                        detail = detail_resp.json().get("value", {})
                        tag_name = detail.get("name", "")
                        cat_id = detail.get("category_id")
                        cat_name = category_map.get(cat_id, "") if cat_id else ""
                        if not tag_name:
                            continue
                        cache[tag_id] = {
                            "category_name": cat_name,
                            "tag_name": tag_name,
                        }
                    except Exception as e:
                        logger.warning(
                            "vcenter_tagging_tag_detail_error",
                            tag_id=tag_id,
                            error=str(e),
                        )
            elif tag_value and isinstance(tag_value[0], dict):
                # Bazı sürümlerde dict listesi gelebilir
                for t in tag_value:
                    tag_id = t.get("id")
                    if not tag_id:
                        continue
                    tag_name = t.get("name", "")
                    cat_id = t.get("category_id")
                    cat_name = category_map.get(cat_id, "") if cat_id else ""
                    if not tag_name:
                        continue
                    cache[tag_id] = {
                        "category_name": cat_name,
                        "tag_name": tag_name,
                    }

            self._tag_cache = cache
            logger.info(
                "vcenter_tagging_cache_built",
                total_tags=len(cache),
                total_categories=len(category_map),
            )
        except Exception as e:
            logger.warning("vcenter_tagging_cache_error", error=str(e))

    def _get_vm_tags_from_vapi(self, vm_moid: str) -> List[Dict[str, str]]:
        """Belirli bir VM için vSphere Tag'lerini getir.

        Not: Kullanıcı 'düz target' istediği için HostTarget tarafında sadece
        tag ismini kullanacağız; kategori bilgisini şimdilik ignore ediyoruz.
        """
        try:
            self._ensure_tagging_session()
            if not self._tag_session or not self._tag_base_url:
                return []

            if not self._tag_cache:
                self._build_tag_cache()

            payload = {
                "object_id": {
                    "id": vm_moid,
                    "type": "VirtualMachine",
                }
            }
            # Session pool last_used güncelle
            self._update_session_last_used()
            resp = self._tag_session.post(
                f"{self._tag_base_url}/rest/com/vmware/cis/tagging/tag-association?~action=list-attached-tags",
                json=payload,
                timeout=10,
            )
            if resp.status_code != 200:
                logger.warning(
                    "vcenter_tagging_list_attached_failed",
                    vm_id=vm_moid,
                    status_code=resp.status_code,
                    text=resp.text,
                )
                return []

            tag_ids = resp.json().get("value", [])
            if not tag_ids:
                return []

            result: List[Dict[str, str]] = []
            for tag_id in tag_ids:
                info = self._tag_cache.get(tag_id)
                if not info:
                    continue
                tag_name = info.get("tag_name") or ""
                if not tag_name:
                    continue
                # HostTargetService, key boş olsa bile value'yu alıp
                # direkt "ACompany" / "BCompany" gibi kullanacak.
                result.append({"key": "", "value": tag_name})

            return result
        except Exception as e:
            logger.warning("vcenter_tagging_vm_tags_error", vm_id=vm_moid, error=str(e))
            return []
    
    def _get_all_vm_tags_batch(self, vm_moids: List[str]) -> Dict[str, List[Dict[str, str]]]:
        """Tüm VM'lerin tag'lerini tek seferde çek (batch) - PERFORMANS OPTİMİZASYONU
        
        vSphere Tagging API'si batch işlemleri destekler. Bu fonksiyon tüm VM'lerin
        tag'lerini tek API çağrısında çeker, böylece 100 VM için 100 çağrı yerine
        1 çağrı yapılır.
        """
        import time
        batch_start = time.time()
        
        if not vm_moids:
            return {}
        
        try:
            self._ensure_tagging_session()
            if not self._tag_session or not self._tag_base_url:
                return {}

            if not self._tag_cache:
                self._build_tag_cache()

            # Batch API çağrısı - tüm VM'ler için tek seferde
            payload = {
                "object_ids": [
                    {"id": moid, "type": "VirtualMachine"}
                    for moid in vm_moids
                ]
            }
            
            # Session pool last_used güncelle
            self._update_session_last_used()
            resp = self._tag_session.post(
                f"{self._tag_base_url}/rest/com/vmware/cis/tagging/tag-association?~action=list-attached-tags-on-objects",
                json=payload,
                timeout=30,  # Batch işlem için daha uzun timeout
            )
            
            result: Dict[str, List[Dict[str, str]]] = {}
            
            if resp.status_code == 200:
                data = resp.json().get("value", [])
                # vSphere API response formatı: 
                # [{"object_id": {"id": "vm-123", "type": "VirtualMachine"}, "tag_ids": ["tag-id-1", "tag-id-2"]}, ...]
                # veya alternatif format: {"vm-123": ["tag-id-1"], "vm-456": ["tag-id-2"]}
                
                if isinstance(data, dict):
                    # Dict formatı: {"vm-123": ["tag-id-1", "tag-id-2"], ...}
                    for moid, tag_ids in data.items():
                        tags = []
                        for tag_id in tag_ids:
                            info = self._tag_cache.get(tag_id)
                            if info:
                                tag_name = info.get("tag_name", "")
                                if tag_name:
                                    tags.append({"key": "", "value": tag_name})
                        result[moid] = tags
                elif isinstance(data, list):
                    # List formatı: [{"object_id": {"id": "vm-123"}, "tag_ids": ["tag-id-1"]}, ...]
                    for item in data:
                        if isinstance(item, dict):
                            obj_id = item.get("object_id", {})
                            if isinstance(obj_id, dict):
                                moid = obj_id.get("id")
                            else:
                                moid = obj_id  # Eğer direkt string ise
                            
                            tag_ids = item.get("tag_ids", [])
                            if moid:
                                tags = []
                                for tag_id in tag_ids:
                                    info = self._tag_cache.get(tag_id)
                                    if info:
                                        tag_name = info.get("tag_name", "")
                                        if tag_name:
                                            tags.append({"key": "", "value": tag_name})
                                result[moid] = tags
            else:
                logger.warning(
                    "vcenter_tagging_batch_failed",
                    status_code=resp.status_code,
                    text=resp.text[:200],
                    vm_count=len(vm_moids),
                )
                # Fallback: Her VM için tek tek çek
                logger.info(f"Batch tag fetch failed, falling back to individual calls for {len(vm_moids)} VMs")
                for moid in vm_moids:
                    result[moid] = self._get_vm_tags_from_vapi(moid)
            
            batch_duration = time.time() - batch_start
            logger.info(f"⏱️ Batch tag fetch: {batch_duration:.2f}s ({len(vm_moids)} VMs)")
            return result
            
        except Exception as e:
            logger.warning(f"Batch tag fetch error: {e}, falling back to parallel individual calls")
            # Fallback: Paralel tag çekme (thread pool ile)
            from concurrent.futures import ThreadPoolExecutor, as_completed
            result: Dict[str, List[Dict[str, str]]] = {}
            
            # Thread pool ile paralel çek (max 10 thread)
            with ThreadPoolExecutor(max_workers=10) as executor:
                future_to_moid = {
                    executor.submit(self._get_vm_tags_from_vapi, moid): moid
                    for moid in vm_moids
                }
                for future in as_completed(future_to_moid):
                    moid = future_to_moid[future]
                    try:
                        result[moid] = future.result(timeout=5)
                    except Exception as e:
                        logger.warning(f"Tag fetch failed for {moid}: {e}")
                        result[moid] = []
            
            batch_duration = time.time() - batch_start
            logger.info(f"⏱️ Parallel tag fetch (fallback): {batch_duration:.2f}s ({len(vm_moids)} VMs)")
            return result
    
    def _extract_vm_info(self, vm: vim.VirtualMachine) -> Optional[VMInfo]:
        """VM objesinden bilgi çıkar"""
        try:
            # IP address
            ip_address = None
            if vm.guest and vm.guest.ipAddress:
                ip_address = vm.guest.ipAddress
            
            # Power state
            power_state_map = {
                vim.VirtualMachinePowerState.poweredOn: "poweredOn",
                vim.VirtualMachinePowerState.poweredOff: "poweredOff",
                vim.VirtualMachinePowerState.suspended: "suspended",
            }
            power_state = power_state_map.get(vm.runtime.powerState, "unknown")
            
            # OS version
            os_version = None
            if vm.guest and vm.guest.guestFullName:
                os_version = vm.guest.guestFullName
            
            # Tags: Single VM refresh için tag'leri çek
            tags = self._get_vm_tags_from_vapi(vm._moId) or []
            
            # ISO mount durumu (disk size hesaplaması kaldırıldı - sadece VM Detay sayfasından alınacak)
            iso_mounted = False
            iso_mounted_path = None
            
            # VM objesi üzerinden device kontrolü - Sadece ISO mount için
            if vm.config and vm.config.hardware and hasattr(vm.config.hardware, 'device') and vm.config.hardware.device:
                devices = vm.config.hardware.device
                try:
                    for dev in devices:
                        if isinstance(dev, vim.vm.device.VirtualCdrom):
                            # ISO mount durumunu kontrol et
                            backing = getattr(dev, "backing", None)
                            connectable = getattr(dev, "connectable", None)
                            
                            # Connectable kontrolü: Device connected olmalı
                            is_connected = connectable and getattr(connectable, "connected", False) if connectable else False
                            
                            # Sadece ISO backing, geçerli bir fileName VE connected ise mounted kabul et
                            if isinstance(backing, vim.vm.device.VirtualCdrom.IsoBackingInfo):
                                file_name = getattr(backing, "fileName", None)
                                if file_name and is_connected:
                                    iso_mounted = True
                                    iso_mounted_path = file_name
                                    break  # İlk mounted ISO'yu bulduk, devam etmeye gerek yok
                except Exception as e:
                    logger.debug(f"ISO mount check failed for VM {vm.name}: {e}")
            
            # VM Tools Version
            tools_version = None
            if vm.guest and hasattr(vm.guest, "toolsVersion"):
                tools_version = vm.guest.toolsVersion
            # Fallback to config.tools.toolsVersion if guest.toolsVersion is not available
            if not tools_version and vm.config and hasattr(vm.config, "tools") and vm.config.tools:
                if hasattr(vm.config.tools, "toolsVersion"):
                    tools_version = vm.config.tools.toolsVersion
            # If toolsVersion is an integer, convert to string
            if tools_version is not None and isinstance(tools_version, int):
                tools_version = str(tools_version)

            esxi_single: Optional[str] = None
            try:
                rt = getattr(vm, "runtime", None)
                if rt and getattr(rt, "host", None) and getattr(rt.host, "name", None):
                    esxi_single = str(rt.host.name).strip()
            except Exception:
                esxi_single = None
            meta_single: Dict[str, Any] = {"vm_tools_version": tools_version}
            if esxi_single:
                meta_single["esxi_host_name"] = esxi_single

            return VMInfo(
                vm_id=vm._moId,
                name=vm.name,
                ip_address=ip_address,
                power_state=power_state,
                cpu_count=vm.config.hardware.numCPU if vm.config else 0,
                memory_mb=vm.config.hardware.memoryMB if vm.config else 0,
                os_version=os_version,
                tags=tags,
                metadata=meta_single,
                disk_count=None,  # Disk size hesaplaması kaldırıldı - sadece VM Detay sayfasından alınacak
                disk_total_gb=None,  # Disk size hesaplaması kaldırıldı - sadece VM Detay sayfasından alınacak
                iso_mounted=iso_mounted,  # False veya True (her zaman set edilir)
                iso_mounted_path=iso_mounted_path,  # None veya ISO path
            )
        except Exception as e:
            logger.error("vm_info_extraction_failed", vm_name=vm.name, error=str(e))
            return None
    
    def get_vm_by_id(self, vm_id: str) -> Optional[VMInfo]:
        """ID'ye göre VM getir"""
        vm = self._get_vm_by_id(vm_id)
        if vm:
            return self._extract_vm_info(vm)
        return None

    def get_vm_summary(self, vm_id: str, skip_tags: bool = False, disk_only: bool = False, skip_perf: bool = False) -> Optional[dict]:
        """Tek bir VM için özet bilgileri getir (hafif, tek VM odaklı)
        
        Args:
            vm_id: VM ID (moid)
            skip_tags: Tag çekmeyi atla (performans için, celery task gibi durumlarda)
            disk_only: Sadece disk bilgilerini çek (performans için, celery task gibi durumlarda)
            skip_perf: Perf series çekmeyi atla (performans için, celery task gibi durumlarda - çok yavaş)
        """
        vm = self._get_vm_by_id(vm_id)
        if not vm:
            return None

        try:
            config = getattr(vm, "config", None)
            
            # disk_only=True ise sadece disk bilgilerini çek ve döndür
            if disk_only:
                disks = []
                try:
                    for dev in (config.hardware.device if config and config.hardware else []):
                        if isinstance(dev, vim.vm.device.VirtualDisk):
                            # _extract_vm_info() ile aynı mantık: Önce dev.capacityInKB, sonra backing.capacityInKB
                            capacity_kb = None
                            dev_capacity = getattr(dev, "capacityInKB", None)
                            if dev_capacity is not None and dev_capacity > 0:
                                capacity_kb = dev_capacity
                            else:
                                backing = getattr(dev, "backing", None)
                                if backing:
                                    backing_capacity = getattr(backing, "capacityInKB", None)
                                    if backing_capacity is not None and backing_capacity > 0:
                                        capacity_kb = backing_capacity
                            
                            capacity_gb = round(capacity_kb / (1024 ** 2), 2) if capacity_kb else 0
                            backing = getattr(dev, "backing", None)
                            datastore_name = getattr(backing.datastore, "name", None) if backing else None
                            disks.append({
                                "label": getattr(dev, "deviceInfo", None).label if getattr(dev, "deviceInfo", None) else None,
                                "capacity_gb": capacity_gb,
                                "datastore": datastore_name,
                            })
                except Exception as e:
                    logger.warning(f"vm_summary_disk_only_error: {e}")
                
                return {
                    "hardware": {
                        "disks": disks,
                    }
                }
            
            # Normal flow (disk_only=False)
            guest = getattr(vm, "guest", None)
            summary = getattr(vm, "summary", None)
            runtime = getattr(vm, "runtime", None)
            guest = getattr(vm, "guest", None)
            summary = getattr(vm, "summary", None)
            config = getattr(vm, "config", None)
            runtime = getattr(vm, "runtime", None)

            # Power state
            power_state_map = {
                vim.VirtualMachinePowerState.poweredOn: "poweredOn",
                vim.VirtualMachinePowerState.poweredOff: "poweredOff",
                vim.VirtualMachinePowerState.suspended: "suspended",
            }
            power_state = power_state_map.get(runtime.powerState if runtime else None, "unknown")

            # Tools
            tools_status = None
            tools_version = None
            if guest and hasattr(guest, "toolsRunningStatus"):
                tools_status = guest.toolsRunningStatus
            if guest and hasattr(guest, "toolsVersion"):
                tools_version = guest.toolsVersion
            # Fallback to config.tools.toolsVersion if guest.toolsVersion is not available
            if not tools_version and config and hasattr(config, "tools") and config.tools:
                if hasattr(config.tools, "toolsVersion"):
                    tools_version = config.tools.toolsVersion

            # DNS / IP / Hostname
            dns_name = getattr(guest, "hostName", None)
            ip_addresses = []
            if guest and getattr(guest, "ipAddress", None):
                ip_addresses.append(guest.ipAddress)
            if guest and getattr(guest, "net", None):
                for net in guest.net or []:
                    for ip in getattr(net, "ipAddress", []) or []:
                        if ip not in ip_addresses:
                            ip_addresses.append(ip)

            # Usage
            cpu_mhz_used = None
            mem_mb_used = None
            storage_gb_used = None
            if summary and getattr(summary, "quickStats", None):
                cpu_mhz_used = summary.quickStats.overallCpuUsage
                mem_mb_used = summary.quickStats.hostMemoryUsage
            if summary and getattr(summary, "storage", None):
                committed = getattr(summary.storage, "committed", 0) or 0
                uncommitted = getattr(summary.storage, "uncommitted", 0) or 0
                storage_gb_used = (committed + uncommitted) / (1024 ** 3)

            # Hardware
            cpu_count = config.hardware.numCPU if config and config.hardware else 0
            memory_mb = config.hardware.memoryMB if config and config.hardware else 0

            disks = []
            nics = []
            iso = None
            datastores = []
            filesystems = []

            try:
                for dev in (config.hardware.device if config and config.hardware else []):
                    # Disks
                    if isinstance(dev, vim.vm.device.VirtualDisk):
                        # _extract_vm_info() ile aynı mantık: Önce dev.capacityInKB, sonra backing.capacityInKB
                        capacity_kb = None
                        dev_capacity = getattr(dev, "capacityInKB", None)
                        if dev_capacity is not None and dev_capacity > 0:
                            capacity_kb = dev_capacity
                        else:
                            # Eğer dev'den bulamadıysak backing'den kontrol et
                            backing = getattr(dev, "backing", None)
                            if backing:
                                backing_capacity = getattr(backing, "capacityInKB", None)
                                if backing_capacity is not None and backing_capacity > 0:
                                    capacity_kb = backing_capacity
                        
                        capacity_gb = round(capacity_kb / (1024 ** 2), 2) if capacity_kb else 0
                        backing = getattr(dev, "backing", None)
                        datastore_name = getattr(backing.datastore, "name", None) if backing else None
                        disks.append({
                            "label": getattr(dev, "deviceInfo", None).label if getattr(dev, "deviceInfo", None) else None,
                            "capacity_gb": capacity_gb,
                            "datastore": datastore_name,
                        })
                    # NICs
                    if isinstance(dev, vim.vm.device.VirtualEthernetCard):
                        backing = getattr(dev, "backing", None)
                        network_name = getattr(backing, "deviceName", None) or getattr(getattr(backing, "network", None), "name", None)
                        nics.append({
                            "label": getattr(dev, "deviceInfo", None).label if getattr(dev, "deviceInfo", None) else None,
                            "mac": getattr(dev, "macAddress", None),
                            "network": network_name,
                            "connected": getattr(getattr(dev, "connectable", None), "connected", None),
                        })
                    # ISO / CDROM
                    if isinstance(dev, vim.vm.device.VirtualCdrom):
                        backing = getattr(dev, "backing", None)
                        if backing and hasattr(backing, "fileName") and backing.fileName:
                            iso = backing.fileName
            except Exception as e:
                logger.warning(f"vm_summary_device_iter_error: {e}")

            # Datastores (list only)
            try:
                for ds in getattr(vm, "datastore", []) or []:
                    ds_name = getattr(ds, "name", None)
                    datastores.append(ds_name)
            except Exception as e:
                logger.warning(f"vm_summary_datastore_error: {e}")

            # Snapshots
            snapshot_count = 0
            snapshot_list = []
            try:
                if getattr(vm, "snapshot", None) and vm.snapshot.rootSnapshotList:
                    def count_snapshots(nodes):
                        total = 0
                        for n in nodes:
                            total += 1
                            if getattr(n, "childSnapshotList", None):
                                total += count_snapshots(n.childSnapshotList)
                        return total

                    def collect_snapshots(nodes):
                        res = []
                        for n in nodes:
                            res.append({
                                "id": getattr(n.snapshot, "_moId", None),
                                "name": getattr(n, "name", None),
                                "description": getattr(n, "description", None),
                                "create_time": getattr(n, "createTime", None).isoformat() if getattr(n, "createTime", None) else None,
                                "state": getattr(n, "state", None),
                            })
                            if getattr(n, "childSnapshotList", None):
                                res.extend(collect_snapshots(n.childSnapshotList))
                        return res

                    snapshot_count = count_snapshots(vm.snapshot.rootSnapshotList)
                    snapshot_list = collect_snapshots(vm.snapshot.rootSnapshotList)
            except Exception as e:
                logger.warning(f"vm_summary_snapshot_error: {e}")

            # Tags (vAPI) - skip_tags=True ise atla (performans için)
            tags = []
            if not skip_tags:
                try:
                    tags = self._get_vm_tags_from_vapi(vm._moId) or []
                except Exception:
                    tags = []

            # Host info
            host_name = None
            try:
                host_name = getattr(getattr(runtime, "host", None), "name", None)
            except Exception:
                pass

            # Perf series (small sparkline-ready) - skip_perf=True ise atla (performans için)
            cpu_series = []
            mem_series = []
            net_series = []
            disk_series = []
            if not skip_perf:
                try:
                    perf_manager = self.content.perfManager if self.content else None
                    if perf_manager:
                        # Minimal counters: overall CPU %, mem %, net rx/tx KBps, disk read/write KBps
                        counter_map = {}
                        for c in perf_manager.perfCounter:
                            full_name = f"{c.groupInfo.key}.{c.nameInfo.key}.{c.rollupType}"
                            counter_map[full_name] = c.key

                        query_specs = []
                        # last 10 samples (~5 min if 30s interval)
                        max_samples = 10
                        interval = 20  # seconds

                        def counter_id(name):
                            return counter_map.get(name)

                        ids = {
                            "cpu": counter_id("cpu.usage.average"),
                            "mem": counter_id("mem.usage.average"),
                            "net_rx": counter_id("net.received.average"),
                            "net_tx": counter_id("net.transmitted.average"),
                            "net_total": counter_id("net.usage.average"),
                            "disk_read": counter_id("disk.read.average"),
                            "disk_write": counter_id("disk.write.average"),
                        }
                        metric_ids = []
                        if ids["cpu"]:
                            metric_ids.append(vim.PerformanceManager.MetricId(counterId=ids["cpu"], instance=""))
                        if ids["mem"]:
                            metric_ids.append(vim.PerformanceManager.MetricId(counterId=ids["mem"], instance=""))
                        if ids["net_rx"]:
                            metric_ids.append(vim.PerformanceManager.MetricId(counterId=ids["net_rx"], instance=""))
                        if ids["net_tx"]:
                            metric_ids.append(vim.PerformanceManager.MetricId(counterId=ids["net_tx"], instance=""))
                        if ids["net_total"]:
                            metric_ids.append(vim.PerformanceManager.MetricId(counterId=ids["net_total"], instance=""))
                        if ids["disk_read"]:
                            metric_ids.append(vim.PerformanceManager.MetricId(counterId=ids["disk_read"], instance=""))
                        if ids["disk_write"]:
                            metric_ids.append(vim.PerformanceManager.MetricId(counterId=ids["disk_write"], instance=""))

                        if metric_ids:
                            qspec = vim.PerformanceManager.QuerySpec(
                                entity=vm,
                                metricId=metric_ids,
                                intervalId=interval,
                                maxSample=max_samples,
                            )
                            query_specs.append(qspec)

                        if query_specs:
                            results = perf_manager.QueryStats(query_specs)
                            for r in results:
                                for metric in r.value:
                                    cid = metric.id.counterId
                                    if cid == ids["cpu"]:
                                        # percent, convert to MHz using overallCpuUsage? Use raw percent; UI can show %
                                        for i, v in enumerate(metric.value or []):
                                            ts = None
                                            cpu_series.append({"idx": i, "percent": v})
                                    if cid == ids["mem"]:
                                        for i, v in enumerate(metric.value or []):
                                            mem_series.append({"idx": i, "percent": v})
                                    if cid == ids.get("net_rx"):
                                        for i, v in enumerate(metric.value or []):
                                            net_series.append({"idx": i, "rx_kbps": v})
                                    if cid == ids.get("net_tx"):
                                        for i, v in enumerate(metric.value or []):
                                            # merge with existing net idx
                                            if i < len(net_series):
                                                net_series[i]["tx_kbps"] = v
                                            else:
                                                net_series.append({"idx": i, "tx_kbps": v})
                                    if cid == ids.get("net_total"):
                                        for i, v in enumerate(metric.value or []):
                                            if i < len(net_series):
                                                net_series[i]["total_kbps"] = v
                                            else:
                                                net_series.append({"idx": i, "total_kbps": v})
                                    if cid == ids.get("disk_read"):
                                        for i, v in enumerate(metric.value or []):
                                            disk_series.append({"idx": i, "read_kbps": v})
                                    if cid == ids.get("disk_write"):
                                        for i, v in enumerate(metric.value or []):
                                            if i < len(disk_series):
                                                disk_series[i]["write_kbps"] = v
                                            else:
                                                disk_series.append({"idx": i, "write_kbps": v})
                except Exception as e:
                    logger.warning(f"vm_summary_perf_error: {e}")

            return {
                "vm_id": vm_id,
                "name": getattr(vm, "name", None),
                "power_state": power_state,
                "guest_os": getattr(getattr(config, "guestId", None), "value", None) or getattr(getattr(config, "guestId", None), "id", None) or getattr(config, "guestId", None),
                "guest_full_name": getattr(guest, "guestFullName", None),
                "vmware_tools": tools_status,
                "vmware_tools_version": tools_version,
                "dns_name": dns_name,
                "ip_addresses": ip_addresses,
                "host_name": host_name,
                "usage": {
                    "cpu_mhz_used": cpu_mhz_used,
                    "memory_mb_used": mem_mb_used,
                    "storage_gb_used": storage_gb_used,
                    "last_updated": datetime.utcnow().isoformat() + "Z",
                },
                "hardware": {
                    "cpu": cpu_count,
                    "memory_mb": memory_mb,
                    "disks": disks,
                    "nics": nics,
                    "datastores": datastores,
                    "iso": iso,
                    "version": getattr(config, "version", None),
                },
                "tags": tags,
                "snapshots": {
                    "count": snapshot_count,
                    "items": snapshot_list,
                },
                "perf_series": {
                    "cpu_percent": cpu_series,
                    "mem_percent": mem_series,
                    "net_kbps": net_series,
                    "disk_kbps": disk_series,
                },
            }
        except Exception as e:
            logger.error(f"get_vm_summary failed: {e}", exc_info=True)
            return None
    
    def power_on_vm(self, vm_id: str) -> bool:
        """VM'yi aç"""
        try:
            vm = self._get_vm_by_id(vm_id)
            if not vm:
                return False
            
            if vm.runtime.powerState == vim.VirtualMachinePowerState.poweredOn:
                return True
            
            task = vm.PowerOn()
            self._wait_for_task(task)
            return True
        except Exception as e:
            logger.error("power_on_failed", vm_id=vm_id, error=str(e))
            return False
    
    def power_off_vm(self, vm_id: str) -> bool:
        """VM'yi kapat"""
        try:
            vm = self._get_vm_by_id(vm_id)
            if not vm:
                return False
            
            if vm.runtime.powerState == vim.VirtualMachinePowerState.poweredOff:
                return True
            
            task = vm.PowerOff()
            self._wait_for_task(task)
            return True
        except Exception as e:
            logger.error("power_off_failed", vm_id=vm_id, error=str(e))
            return False
    
    def reboot_vm(self, vm_id: str) -> bool:
        """VM'yi yeniden başlat"""
        try:
            vm = self._get_vm_by_id(vm_id)
            if not vm:
                return False
            
            if vm.runtime.powerState == vim.VirtualMachinePowerState.poweredOff:
                logger.warning("reboot_failed_vm_off", vm_id=vm_id)
                return False
            
            # Guest OS reboot (daha güvenli)
            if vm.guest and vm.guest.toolsRunningStatus == "guestToolsRunning":
                try:
                    vm.RebootGuest()
                    return True
                except Exception as e:
                    logger.warning("reboot_guest_failed", vm_id=vm_id, error=str(e))
                    # Guest reboot başarısız olursa, force reboot (ResetVM) kullan
            
            # Force reboot (hard reset)
            task = vm.ResetVM_Task()
            self._wait_for_task(task)
            return True
        except Exception as e:
            logger.error("reboot_failed", vm_id=vm_id, error=str(e))
            return False
    
    def suspend_vm(self, vm_id: str) -> bool:
        """VM'yi suspend et (graceful)"""
        try:
            vm = self._get_vm_by_id(vm_id)
            if not vm:
                return False
            
            if vm.runtime.powerState == vim.VirtualMachinePowerState.suspended:
                return True
            
            if vm.runtime.powerState != vim.VirtualMachinePowerState.poweredOn:
                logger.warning("suspend_failed_vm_not_on", vm_id=vm_id)
                return False
            
            task = vm.Suspend()
            self._wait_for_task(task)
            return True
        except Exception as e:
            logger.error("suspend_failed", vm_id=vm_id, error=str(e))
            return False
    
    def shutdown_guest_vm(self, vm_id: str) -> bool:
        """Guest OS'i graceful shutdown yap"""
        try:
            vm = self._get_vm_by_id(vm_id)
            if not vm:
                return False
            
            if vm.runtime.powerState == vim.VirtualMachinePowerState.poweredOff:
                return True
            
            if vm.runtime.powerState != vim.VirtualMachinePowerState.poweredOn:
                logger.warning("shutdown_guest_failed_vm_not_on", vm_id=vm_id)
                return False
            
            # Guest tools kontrolü
            if not vm.guest or vm.guest.toolsRunningStatus != "guestToolsRunning":
                logger.warning("shutdown_guest_failed_no_tools", vm_id=vm_id)
                return False
            
            # ShutdownGuest() task döndürmez, direkt çalışır
            vm.ShutdownGuest()
            # Guest shutdown işlemi biraz zaman alabilir, kısa bir bekleme
            import time
            time.sleep(2)
            return True
        except Exception as e:
            logger.error("shutdown_guest_failed", vm_id=vm_id, error=str(e))
            return False
    
    def reset_vm(self, vm_id: str) -> bool:
        """VM'yi hard reset yap"""
        try:
            vm = self._get_vm_by_id(vm_id)
            if not vm:
                return False
            
            if vm.runtime.powerState == vim.VirtualMachinePowerState.poweredOff:
                logger.warning("reset_failed_vm_off", vm_id=vm_id)
                return False
            
            task = vm.ResetVM_Task()
            self._wait_for_task(task)
            return True
        except Exception as e:
            logger.error("reset_failed", vm_id=vm_id, error=str(e))
            return False
    
    def restart_guest_vm(self, vm_id: str) -> bool:
        """Guest OS'i graceful restart yap"""
        try:
            vm = self._get_vm_by_id(vm_id)
            if not vm:
                return False
            
            if vm.runtime.powerState == vim.VirtualMachinePowerState.poweredOff:
                logger.warning("restart_guest_failed_vm_off", vm_id=vm_id)
                return False
            
            # Guest tools kontrolü
            if not vm.guest or vm.guest.toolsRunningStatus != "guestToolsRunning":
                logger.warning("restart_guest_failed_no_tools", vm_id=vm_id)
                return False
            
            # RebootGuest() task döndürmez, direkt çalışır
            vm.RebootGuest()
            # Guest reboot işlemi biraz zaman alabilir, kısa bir bekleme
            import time
            time.sleep(2)
            return True
        except Exception as e:
            logger.error("restart_guest_failed", vm_id=vm_id, error=str(e))
            return False
    
    def create_snapshot(self, vm_id: str, snapshot_name: str, description: str = "", include_memory: bool = False, task_id: Optional[str] = None) -> Optional[str]:
        """Snapshot oluştur
        
        Args:
            vm_id: VM ID
            snapshot_name: Snapshot adı
            description: Snapshot açıklaması
            include_memory: Memory dahil edilsin mi
            task_id: Celery task ID (progress tracking için, optional)
        """
        try:
            vm = self._get_vm_by_id(vm_id)
            if not vm:
                return None
            
            task = vm.CreateSnapshot(
                name=snapshot_name,
                description=description,
                memory=include_memory,
                quiesce=False,
            )
            
            # VMware task bilgilerini hemen logla ve Redis'e yaz (cancel endpoint'inde kullanılacak)
            if task_id:
                try:
                    import json
                    import redis
                    from app.core.config import settings
                    
                    # VMware task bilgilerini al
                    vmware_task_moid = task._moId if hasattr(task, '_moId') else None
                    vmware_task_key = task.info.key if hasattr(task, 'info') and hasattr(task.info, 'key') else None
                    
                    logger.info(f"VMware task oluşturuldu: Moid={vmware_task_moid}, Key={vmware_task_key} for Celery task: {task_id}")
                    
                    if vmware_task_moid:
                        # Singleton Redis client kullan (connection leak önlemek için)
                        progress_redis_client = get_redis_client_progress()
                        if progress_redis_client is None:
                            logger.warning("Redis client for progress tracking is not available")
                        
                        # Mevcut progress data'yı oku
                        progress_key = f"snapshot_task:{task_id}"
                        progress_data_str = progress_redis_client.get(progress_key)
                        if progress_data_str:
                            try:
                                progress_data = json.loads(progress_data_str)
                            except json.JSONDecodeError:
                                progress_data = {}
                        else:
                            progress_data = {}
                        
                        # VMware task bilgisini ekle
                        progress_data['vmware_task_moid'] = str(vmware_task_moid)
                        if vmware_task_key:
                            progress_data['vmware_task_key'] = str(vmware_task_key)
                        
                        # Tekrar yaz (TTL: 2 saat)
                        progress_redis_client.setex(progress_key, 7200, json.dumps(progress_data))
                        logger.info(f"VMware task Moid Redis'e yazıldı: {vmware_task_moid} for Celery task: {task_id}")
                    else:
                        logger.warning(f"VMware task Moid alınamadı for Celery task: {task_id}")
                except Exception as moid_error:
                    logger.warning(f"VMware task Moid Redis'e yazılamadı: {moid_error}", exc_info=True)
            
            # Memory dahil snapshot işlemi çok uzun sürebilir, timeout'u artır
            # Memory olmadan: 60 saniye, Memory dahil: 7200 saniye (2 saat)
            # Büyük VM'lerde memory snapshot'ları saatlerce sürebilir
            timeout = 7200 if include_memory else 60
            snapshot = self._wait_for_task(task, timeout_seconds=timeout, vm=vm, task_id=task_id)
            # Task result bazen None dönebilir; başarıysa currentSnapshot üzerinden MOID alınabilir
            if snapshot and hasattr(snapshot, "_moId"):
                return snapshot._moId
            # Fallback: currentSnapshot
            try:
                if vm.snapshot and vm.snapshot.currentSnapshot:
                    return vm.snapshot.currentSnapshot._moId
            except Exception:
                pass
            # Başarıyla tamamlandıysa "success" döndür
            return "success"
        except Exception as e:
            logger.error("snapshot_create_failed", vm_id=vm_id, error=str(e))
            return None
    
    def get_console_ticket(self, vm_id: str) -> Optional[Dict[str, Any]]:
        """Console ticket bilgilerini al - VMRC ve WebMKS desteği"""
        try:
            vm = self._get_vm_by_id(vm_id)
            if not vm:
                logger.error(f"VM bulunamadı: {vm_id}")
                return None
            
            # VM'nin power state'ini kontrol et
            power_state = vm.runtime.powerState if vm.runtime else None
            logger.info(f"VM power state: {power_state}")
            
            if power_state != vim.VirtualMachinePowerState.poweredOn:
                logger.warning(f"VM powered on değil, power state: {power_state}")
                # Yine de ticket almaya çalışalım, bazı durumlarda çalışabilir
            
            # WebMKS ticket (HTML5 console için)
            webmks_ticket = None
            try:
                webmks_ticket = vm.AcquireTicket(ticketType='webmks')
                logger.info(f"WebMKS ticket başarıyla alındı")
            except Exception as e:
                logger.warning(f"WebMKS ticket alınamadı: {e}")
                import traceback
                logger.debug(f"WebMKS ticket hatası detayı: {traceback.format_exc()}")
            
            result = {}
            
            # VMRC ticket (VMRC client için)
            # ESXi 8.0+ versiyonlarında VMRC ticket desteği kaldırılmış
            # Alternatif: SessionManager ile clone ticket al ve vmrc://clone: URL formatı kullan
            vmrc_ticket = None
            vmrc_error = None
            clone_ticket = None
            
            try:
                # VM'nin power state'ini kontrol et
                if power_state != vim.VirtualMachinePowerState.poweredOn:
                    vmrc_error = f"VM powered on durumda değil (mevcut durum: {power_state})"
                    logger.warning(f"VMRC ticket alınamadı: {vmrc_error}")
                else:
                    # ESXi 8.0+ için clone ticket yöntemi
                    try:
                        # SessionManager'dan clone ticket al
                        session_manager = self.content.sessionManager
                        clone_ticket = session_manager.AcquireCloneTicket()
                        logger.info(f"Clone ticket başarıyla alındı (ilk 20 karakter): {clone_ticket[:20]}...")
                        
                        # VM MOID ve vCenter bilgileri ile VMRC clone URL oluştur
                        import urllib.parse
                        vm_moref = str(vm._moId)
                        
                        # Clone ticket genellikle hex formatında URL-safe karakterler içerir (örn: 524d2e40-133d...)
                        # URL encoding yapmadan direkt kullan (eğer özel karakter varsa ve sorun olursa encoding eklenebilir)
                        vmrc_url_clone = f"vmrc://clone:{clone_ticket}@{self.hostname}/?moid={vm_moref}"
                        
                        # Alternatif: vCenter username/password ile VMRC URL'i
                        # Format: vmrc://username:password@vcenter_host/?moid=vm_id
                        username_encoded = urllib.parse.quote(self.username, safe='')
                        password_encoded = urllib.parse.quote(self.password, safe='')
                        vmrc_url_userpass = f"vmrc://{username_encoded}:{password_encoded}@{self.hostname}/?moid={vm_moref}"
                        
                        # Clone ticket ile VMRC URL'i oluşturduk (birincil yöntem)
                        result['vmrc_url'] = vmrc_url_clone
                        result['vmrc_clone_ticket'] = clone_ticket
                        # Alternatif olarak username/password ile URL'i de ekle (fallback)
                        result['vmrc_url_username_password'] = vmrc_url_userpass
                        logger.info(f"VMRC clone URL oluşturuldu (birincil): vmrc://clone:***@{self.hostname}/?moid={vm_moref}")
                        logger.info(f"VMRC username/password URL hazırlandı (alternatif): vmrc://{username_encoded}:***@{self.hostname}/?moid={vm_moref}")
                        logger.debug(f"Clone ticket (ilk 50 karakter): {clone_ticket[:50]}...")
                        logger.debug(f"Clone ticket (uzunluk): {len(clone_ticket)} karakter")
                        
                    except Exception as e_clone:
                        logger.debug(f"Clone ticket alma başarısız: {e_clone}")
                        import traceback
                        logger.debug(f"Clone ticket hatası detayı: {traceback.format_exc()}")
                        # Clone ticket başarısız oldu, eski yöntemi dene (parametresiz AcquireTicket)
                        try:
                            ticket = vm.AcquireTicket()
                            if hasattr(ticket, 'ticket') and hasattr(ticket, 'host'):
                                ticket_port = getattr(ticket, 'port', None)
                                if ticket_port == 902 or ticket_port is None:
                                    vmrc_ticket = ticket
                                    logger.info(f"VMRC ticket başarıyla alındı (parametresiz, port: {ticket_port}) - Host: {vmrc_ticket.host}")
                                else:
                                    vmrc_ticket = ticket
                                    logger.info(f"VMRC ticket başarıyla alındı (parametresiz, port: {ticket_port}) - Host: {vmrc_ticket.host}")
                        except Exception as e_legacy:
                            error_msg = str(e_legacy)
                            error_type = type(e_legacy).__name__
                            logger.error(f"VMRC ticket alınamadı (Exception Type: {error_type}): {error_msg}")
                            import traceback
                            logger.error(f"VMRC ticket hatası detayı: {traceback.format_exc()}")
                            vmrc_error = "VMRC ticket alınamadı. ESXi 8.0+ versiyonlarında VMRC ticket desteği kaldırılmış olabilir. Lütfen HTML5 Console kullanın."
            except Exception as e:
                error_msg = str(e)
                error_type = type(e).__name__
                logger.error(f"VMRC ticket alınamadı (Exception Type: {error_type}): {error_msg}")
                import traceback
                logger.error(f"VMRC ticket hatası detayı: {traceback.format_exc()}")
                vmrc_error = f"VMRC ticket alınamadı: {error_msg}"
            
            if webmks_ticket:
                # HTML5 console URL - vCenter Web Client formatı
                # Format: https://vcenter-ip/ui/webconsole.html?vmId=vm-xxx&vmName=xxx&numMksConnections=0&serverGuid=xxx&locale=en-US
                vm_moref = str(vm._moId)
                vm_name = vm.name if vm.name else ""
                
                # vCenter instance UUID'sini al (serverGuid için)
                vcenter_instance_uuid = None
                if self.content and self.content.about:
                    vcenter_instance_uuid = self.content.about.instanceUuid
                    logger.info(f"vCenter instance UUID: {vcenter_instance_uuid}")
                else:
                    logger.warning("vCenter content veya about bilgisi bulunamadı")
                
                import urllib.parse
                if vcenter_instance_uuid:
                    # VM adını URL encode et
                    vm_name_encoded = urllib.parse.quote(vm_name)
                    # vCenter UI formatında URL oluştur - ticket parametresini ekle
                    # Ticket ile authenticated erişim için URL oluştur
                    webmks_url = f"https://{self.hostname}/ui/webconsole.html?vmId={vm_moref}&vmName={vm_name_encoded}&numMksConnections=0&serverGuid={vcenter_instance_uuid}&locale=en-US&ticket={webmks_ticket.ticket}"
                    logger.info(f"HTML5 Console URL oluşturuldu (vCenter UI formatı, ticket ile): {webmks_url}")
                    logger.info(f"WebMKS Ticket: {webmks_ticket.ticket[:20]}... (ilk 20 karakter) - WebSocket bağlantısı için kullanılacak")
                    logger.info(f"WebMKS Host: {webmks_ticket.host}")
                    logger.info(f"WebMKS Port: {getattr(webmks_ticket, 'port', 'N/A')}")
                    result['webmks_url'] = webmks_url
                else:
                    # Fallback: instance UUID yoksa
                    vm_name_encoded = urllib.parse.quote(vm_name)
                    webmks_url = f"https://{self.hostname}/ui/webconsole.html?vmId={vm_moref}&vmName={vm_name_encoded}&numMksConnections=0&locale=en-US&ticket={webmks_ticket.ticket}"
                    logger.warning("vCenter instance UUID bulunamadı, serverGuid olmadan URL oluşturuldu")
                    logger.info(f"HTML5 Console URL oluşturuldu (serverGuid olmadan, ticket ile): {webmks_url}")
                    result['webmks_url'] = webmks_url
                
                result['webmks_ticket'] = webmks_ticket.ticket
                result['webmks_host'] = webmks_ticket.host
                result['webmks_port'] = str(webmks_ticket.port) if hasattr(webmks_ticket, 'port') else '443'
            
            # VMRC URL zaten clone ticket ile oluşturulduysa, bunu kullan
            # Eğer clone ticket başarısız olduysa ve vmrc_ticket varsa, eski yöntemi kullan
            if 'vmrc_url' not in result and vmrc_ticket:
                # VMRC protocol URL (eski yöntem - parametresiz ticket)
                vmrc_port = getattr(vmrc_ticket, 'port', 902)
                result['vmrc_url'] = f"vmrc://{vmrc_ticket.host}:{vmrc_port}/?moid={vm._moId}&ticket={vmrc_ticket.ticket}"
                result['vmrc_ticket'] = vmrc_ticket.ticket
                result['vmrc_host'] = vmrc_ticket.host
                result['vmrc_port'] = str(vmrc_port)
                logger.info(f"VMRC URL oluşturuldu (eski yöntem): {result['vmrc_url']}")
            elif 'vmrc_url' not in result:
                # VMRC ticket veya clone ticket alınamadı
                if vmrc_error:
                    result['vmrc_error'] = vmrc_error
                else:
                    result['vmrc_error'] = "VMRC ticket alınamadı. ESXi 8.0+ versiyonlarında VMRC ticket desteği kaldırılmış olabilir. Lütfen HTML5 Console kullanın."
            
            # VM IP adresi (SSH console için)
            if vm.guest and vm.guest.ipAddress:
                result['vm_ip'] = vm.guest.ipAddress
            
            # VM power state bilgisini de ekle
            result['vm_power_state'] = str(power_state) if power_state else "unknown"
            
            return result if result else None
        except Exception as e:
            logger.error("console_ticket_failed", vm_id=vm_id, error=str(e))
            return None
    
    def _check_cdrom_lock_status(self, vm: vim.VirtualMachine, cdrom_device: vim.vm.device.VirtualCdrom) -> bool:
        """
        CD-ROM device'ın guest lock durumunu kontrol et.
        
        Args:
            vm: VirtualMachine objesi
            cdrom_device: VirtualCdrom device objesi
            
        Returns:
            True if device is locked by guest, False otherwise
        """
        try:
            # VM runtime'dan device runtime info'yu kontrol et
            if hasattr(vm, 'runtime') and vm.runtime:
                device_runtime_info = getattr(vm.runtime, 'deviceRuntimeInfo', None)
                if device_runtime_info:
                    for device_runtime in device_runtime_info:
                        if hasattr(device_runtime, 'key') and device_runtime.key == cdrom_device.key:
                            # VirtualDeviceRuntimeInfo içinde locked property'sini kontrol et
                            if hasattr(device_runtime, 'locked') and device_runtime.locked:
                                logger.info(f"CD-ROM device locked detected: key={cdrom_device.key}")
                                return True
                            
                            # Alternatif: runtime state'den kontrol
                            if hasattr(device_runtime, 'runtimeState'):
                                runtime_state = device_runtime.runtimeState
                                # Guest tarafından kullanılıyor olabilir
                                if hasattr(runtime_state, 'locked') and runtime_state.locked:
                                    logger.info(f"CD-ROM device locked in runtime state: key={cdrom_device.key}")
                                    return True
            
            # Guest operations state kontrolü (alternatif yöntem)
            if hasattr(vm, 'guest') and vm.guest:
                # Guest tools çalışıyorsa ve CD-ROM kullanılıyorsa lock olabilir
                # Bu durumda direkt kontrol edemeyiz, ama mount/disconnect sırasında exception alabiliriz
                pass
            
            return False
        except Exception as e:
            logger.warning(f"CD-ROM lock status check failed: {e}, assuming not locked")
            return False
    
    def _disconnect_cdrom_device(self, vm: vim.VirtualMachine, cdrom_device: vim.vm.device.VirtualCdrom, max_retries: int = 3) -> bool:
        """
        CD-ROM device'ı disconnect et (lock override).
        NOT: Bu metod sadece disconnect yapar, backing değiştirmez.
        Eğer backing değişikliği de gerekiyorsa, disconnect_iso metodunu kullanın.
        Bu metod mount işleminde mevcut ISO'yu disconnect etmek için kullanılır.
        
        Args:
            vm: VirtualMachine objesi
            cdrom_device: VirtualCdrom device objesi
            max_retries: Maksimum retry sayısı
            
        Returns:
            True if successful, False otherwise
        """
        for attempt in range(1, max_retries + 1):
            try:
                logger.info(f"CD-ROM device disconnect attempt {attempt}/{max_retries}: key={cdrom_device.key}")
                
                # Device'ı disconnect et
                spec = vim.vm.device.VirtualDeviceSpec()
                spec.operation = vim.vm.device.VirtualDeviceSpec.Operation.edit
                spec.device = cdrom_device
                
                # Connectable bilgilerini güncelle
                if not hasattr(spec.device, "connectable") or spec.device.connectable is None:
                    spec.device.connectable = vim.vm.device.VirtualDeviceConnectInfo()
                spec.device.connectable.connected = False
                spec.device.connectable.startConnected = False
                
                # Backing'i değiştirmeden sadece disconnect et
                # Bu işlem lock'u override eder
                config_spec = vim.vm.ConfigSpec()
                config_spec.deviceChange = [spec]
                
                task = vm.ReconfigVM_Task(config_spec)
                # VM parametresini ver ki question state'inde otomatik cevap verebilsin
                self._wait_for_task(task, timeout_seconds=60, vm=vm)
                
                logger.info(f"CD-ROM device disconnected successfully: key={cdrom_device.key}")
                return True
                
            except Exception as e:
                logger.warning(f"CD-ROM disconnect attempt {attempt} failed: {e}")
                if attempt < max_retries:
                    # Retry öncesi bekle
                    time.sleep(2)
                else:
                    logger.error(f"CD-ROM disconnect failed after {max_retries} attempts: {e}")
                    return False
        
        return False
    
    def mount_iso(self, vm_id: str, datastore_path: str) -> bool:
        """
        ISO mount et - Guest lock kontrolü ve önce disconnect sonra mount yaklaşımı.
        """
        max_retries = 3
        for attempt in range(1, max_retries + 1):
            try:
                logger.info(f"ISO mount attempt {attempt}/{max_retries}: vm_id={vm_id}, datastore_path={datastore_path}")
                vm = self._get_vm_by_id(vm_id)
                if not vm:
                    logger.error(f"VM bulunamadı: {vm_id}")
                    return False
                
                # CD/DVD device bul
                cdrom = None
                for device in vm.config.hardware.device:
                    if isinstance(device, vim.vm.device.VirtualCdrom):
                        cdrom = device
                        break
                
                if not cdrom:
                    logger.error(f"VM'de CD/DVD device bulunamadı: {vm_id}")
                    return False
                
                logger.info(f"CD/DVD device bulundu: key={cdrom.key}, controllerKey={cdrom.controllerKey}")
                
                # Lock durumunu kontrol et
                is_locked = self._check_cdrom_lock_status(vm, cdrom)
                if is_locked:
                    logger.info(f"CD-ROM device locked detected, will override with disconnect: vm_id={vm_id}")
                
                # Mevcut ISO varsa önce disconnect et (lock override için)
                current_backing = getattr(cdrom, "backing", None)
                is_iso_mounted = isinstance(current_backing, vim.vm.device.VirtualCdrom.IsoBackingInfo)
                connectable = getattr(cdrom, "connectable", None)
                is_connected = connectable and getattr(connectable, "connected", False) if connectable else False
                
                if is_iso_mounted and is_connected:
                    logger.info(f"Mevcut ISO mounted, önce disconnect ediliyor: vm_id={vm_id}")
                    disconnect_success = self._disconnect_cdrom_device(vm, cdrom)
                    
                    # Disconnect sonrası device'ı yeniden al (state güncellenmiş olabilir)
                    # Disconnect başarısız olsa bile device state'i güncellenmiş olabilir
                    vm = self._get_vm_by_id(vm_id)
                    if not vm:
                        logger.error(f"VM bulunamadı (disconnect sonrası): {vm_id}")
                        raise Exception("VM bulunamadı (disconnect sonrası)")
                    
                    # Device'ı yeniden bul
                    cdrom = None
                    for device in vm.config.hardware.device:
                        if isinstance(device, vim.vm.device.VirtualCdrom):
                            cdrom = device
                            break
                    
                    if not cdrom:
                        logger.error(f"CD-ROM device bulunamadı (disconnect sonrası): {vm_id}")
                        raise Exception("CD-ROM device bulunamadı (disconnect sonrası)")
                    
                    if not disconnect_success:
                        logger.warning(f"Disconnect başarısız ama mount işlemine devam ediliyor: vm_id={vm_id}")
                    else:
                        logger.info(f"Disconnect başarılı, mount işlemine devam ediliyor: vm_id={vm_id}")
                
                # Yeni ISO'yu mount et
                spec = vim.vm.device.VirtualDeviceSpec()
                spec.operation = vim.vm.device.VirtualDeviceSpec.Operation.edit
                spec.device = cdrom

                # Backing'i ISO olacak şekilde güncelle
                iso_backing = vim.vm.device.VirtualCdrom.IsoBackingInfo()
                iso_backing.fileName = datastore_path
                spec.device.backing = iso_backing

                # Connectable bilgilerini güncelle
                if not hasattr(spec.device, "connectable") or spec.device.connectable is None:
                    spec.device.connectable = vim.vm.device.VirtualDeviceConnectInfo()
                spec.device.connectable.connected = True
                spec.device.connectable.startConnected = True
                
                config_spec = vim.vm.ConfigSpec()
                config_spec.deviceChange = [spec]
                
                logger.info(f"VM reconfig task başlatılıyor: {vm_id}")
                task = vm.ReconfigVM_Task(config_spec)
                logger.info(f"Task oluşturuldu, bekleniyor: {task}, initial state: {task.info.state}")
                # vCenter VM reconfig işlemleri bazen uzun sürebilir, özellikle büyük VM'lerde
                # VM parametresini ver ki question state'inde otomatik cevap verebilsin
                self._wait_for_task(task, timeout_seconds=300, vm=vm)  # 5 dakika timeout
                logger.info(f"ISO mount başarılı: {vm_id}, {datastore_path}")
                return True
                
            except Exception as e:
                logger.warning(f"ISO mount attempt {attempt} failed: {e}")
                if attempt < max_retries:
                    # Retry öncesi bekle
                    time.sleep(2)
                    logger.info(f"Retrying ISO mount in 2 seconds...")
                else:
                    logger.error("iso_mount_failed", vm_id=vm_id, datastore_path=datastore_path, error=str(e), exc_info=True)
                    return False
        
        return False
    
    def disconnect_iso(self, vm_id: str) -> bool:
        """
        ISO disconnect et - Tek bir ReconfigVM_Task ile (guest lock override).
        Disconnect ve backing değişikliği aynı anda yapılır, böylece VMware dialog'u göstermez.
        Bu yaklaşım guest lock durumunda otomatik "Yes" der ve lock'u override eder.
        
        Args:
            vm_id: VM ID
            
        Returns:
            True if successful, False otherwise
        """
        max_retries = 3
        for attempt in range(1, max_retries + 1):
            try:
                logger.info(f"ISO disconnect attempt {attempt}/{max_retries}: vm_id={vm_id}")
                vm = self._get_vm_by_id(vm_id)
                if not vm:
                    logger.error(f"VM bulunamadı: {vm_id}")
                    return False
                
                # CD/DVD device bul
                cdrom = None
                for device in vm.config.hardware.device:
                    if isinstance(device, vim.vm.device.VirtualCdrom):
                        cdrom = device
                        break
                
                if not cdrom:
                    logger.error(f"VM'de CD/DVD device bulunamadı: {vm_id}")
                    return False
                
                logger.info(f"CD/DVD device bulundu: key={cdrom.key}, controllerKey={cdrom.controllerKey}")
                
                # Lock durumunu kontrol et
                is_locked = self._check_cdrom_lock_status(vm, cdrom)
                if is_locked:
                    logger.info(f"CD-ROM device locked detected, will use two-stage approach: {vm_id}")
                
                # İKİ AŞAMALI İŞLEM (VMRC gibi):
                # 1. Önce sadece disconnect yap (backing değiştirmeden) - lock override
                # 2. Sonra backing değişikliği yap (opsiyonel, başarısız olsa bile disconnect yapılmış olur)
                
                # Aşama 1: Sadece disconnect (backing değiştirmeden)
                logger.info(f"Aşama 1: Device disconnect (lock override, backing değiştirmeden): {vm_id}")
                disconnect_success = self._disconnect_cdrom_device(vm, cdrom)
                
                if not disconnect_success:
                    logger.warning(f"Disconnect başarısız ama backing değişikliğini deneyeceğiz: vm_id={vm_id}")
                
                # Disconnect sonrası device'ı yeniden al (state güncellenmiş olabilir)
                vm = self._get_vm_by_id(vm_id)
                if not vm:
                    logger.error(f"VM bulunamadı (disconnect sonrası): {vm_id}")
                    raise Exception("VM bulunamadı (disconnect sonrası)")
                
                # Device'ı yeniden bul
                cdrom = None
                for device in vm.config.hardware.device:
                    if isinstance(device, vim.vm.device.VirtualCdrom):
                        cdrom = device
                        break
                
                if not cdrom:
                    logger.error(f"CD-ROM device bulunamadı (disconnect sonrası): {vm_id}")
                    raise Exception("CD-ROM device bulunamadı (disconnect sonrası)")
                
                # Device'ın güncel state'ini kontrol et
                connectable = getattr(cdrom, "connectable", None)
                is_connected = connectable and getattr(connectable, "connected", False) if connectable else False
                current_backing = getattr(cdrom, "backing", None)
                is_iso_backing = isinstance(current_backing, vim.vm.device.VirtualCdrom.IsoBackingInfo)
                
                logger.info(f"Device state after disconnect: connected={is_connected}, iso_backing={is_iso_backing}")
                
                # Aşama 2: Backing değişikliği (opsiyonel - başarısız olsa bile disconnect yapılmış olur)
                if is_iso_backing:
                    logger.info(f"Aşama 2: Backing değiştir (AtapiBackingInfo): {vm_id}")
                    try:
                        spec = vim.vm.device.VirtualDeviceSpec()
                        spec.operation = vim.vm.device.VirtualDeviceSpec.Operation.edit
                        spec.device = cdrom
                        
                        # Backing'i AtapiBackingInfo'ya değiştir (fiziksel CD-ROM backing)
                        atapi_backing = vim.vm.device.VirtualCdrom.AtapiBackingInfo()
                        spec.device.backing = atapi_backing
                        
                        # Connectable bilgilerini güncelle (mutlaka False yap)
                        if not hasattr(spec.device, "connectable") or spec.device.connectable is None:
                            spec.device.connectable = vim.vm.device.VirtualDeviceConnectInfo()
                        spec.device.connectable.connected = False
                        spec.device.connectable.startConnected = False
                        
                        config_spec = vim.vm.ConfigSpec()
                        config_spec.deviceChange = [spec]
                        
                        logger.info(f"VM reconfig task başlatılıyor (backing change): {vm_id}")
                        task = vm.ReconfigVM_Task(config_spec)
                        # VM parametresini ver ki question state'inde otomatik cevap verebilsin
                        self._wait_for_task(task, timeout_seconds=300, vm=vm)  # 5 dakika timeout
                        logger.info(f"Backing değişikliği başarılı: {vm_id}")
                    except vmodl.fault.InvalidDeviceBacking as backing_error:
                        # Backing değişikliği başarısız ama disconnect yapılmış, bu yeterli
                        logger.warning(f"Backing değişikliği başarısız ama disconnect yapılmış (yeterli): {backing_error}")
                        # Disconnect yapılmış olduğu için başarılı sayılabilir
                    except Exception as backing_error:
                        logger.warning(f"Backing değişikliği hatası ama disconnect yapılmış: {backing_error}")
                        # Disconnect yapılmış olduğu için başarılı sayılabilir
                else:
                    logger.info(f"Backing zaten ISO değil, backing değişikliği gerekmiyor: vm_id={vm_id}")
                
                # Disconnect yapılmış olduğu için başarılı
                logger.info(f"ISO disconnect başarılı (disconnect yapıldı): {vm_id}")
                return True
                
            except vmodl.fault.InvalidDeviceBacking as e:
                # "Incompatible device backing" hatası - iki aşamalı yaklaşımı dene
                logger.warning(f"Incompatible device backing error (attempt {attempt}), trying two-stage approach: {e}")
                
                # İki aşamalı yaklaşım: Önce sadece disconnect, sonra backing değişikliği
                try:
                    vm = self._get_vm_by_id(vm_id)
                    if not vm:
                        raise Exception("VM bulunamadı")
                    
                    # CD/DVD device bul
                    cdrom = None
                    for device in vm.config.hardware.device:
                        if isinstance(device, vim.vm.device.VirtualCdrom):
                            cdrom = device
                            break
                    
                    if not cdrom:
                        raise Exception("CD-ROM device bulunamadı")
                    
                    # Aşama 1: Sadece disconnect (backing değiştirmeden)
                    logger.info(f"Two-stage approach - Stage 1: Disconnect only: {vm_id}")
                    disconnect_success = self._disconnect_cdrom_device(vm, cdrom)
                    
                    if disconnect_success:
                        logger.info(f"Disconnect successful, ISO is now disconnected: {vm_id}")
                        # Disconnect başarılı, bu yeterli
                        return True
                    else:
                        logger.warning(f"Disconnect failed in two-stage approach: {vm_id}")
                        # Retry mekanizmasına devam et
                        if attempt < max_retries:
                            wait_time = 5 * attempt
                            time.sleep(wait_time)
                            continue
                        else:
                            return False
                            
                except Exception as two_stage_error:
                    logger.warning(f"Two-stage approach failed: {two_stage_error}")
                    if attempt < max_retries:
                        wait_time = 5 * attempt
                        time.sleep(wait_time)
                        continue
                    else:
                        logger.error("iso_disconnect_failed", vm_id=vm_id, error=f"Incompatible device backing: {e}", exc_info=True)
                        return False
            except Exception as e:
                logger.warning(f"ISO disconnect attempt {attempt} failed: {e}")
                if attempt < max_retries:
                    # Retry öncesi bekle
                    time.sleep(2)
                    logger.info(f"Retrying ISO disconnect in 2 seconds...")
                else:
                    logger.error("iso_disconnect_failed", vm_id=vm_id, error=str(e), exc_info=True)
                    return False
        
        return False
    
    def get_mounted_iso(self, vm_id: str) -> Optional[str]:
        """
        VM üzerindeki CD/DVD cihazında takılı ISO varsa datastore path'ini döndür.
        Yoksa None döner.
        
        Not: ISO mount'lu sayılması için:
        1. Backing tipi IsoBackingInfo olmalı
        2. fileName geçerli olmalı
        3. Device connected olmalı (connectable.connected = True)
        """
        try:
            vm = self._get_vm_by_id(vm_id)
            if not vm:
                return None
            
            for device in vm.config.hardware.device:
                if isinstance(device, vim.vm.device.VirtualCdrom):
                    backing = getattr(device, "backing", None)
                    connectable = getattr(device, "connectable", None)
                    
                    # Connectable kontrolü: Device connected olmalı
                    # VMRC'den disconnect edildiğinde connectable.connected = False olur
                    is_connected = connectable and getattr(connectable, "connected", False) if connectable else False
                    
                    # Sadece ISO backing, geçerli bir fileName VE connected ise mounted kabul et
                    if isinstance(backing, vim.vm.device.VirtualCdrom.IsoBackingInfo):
                        file_name = getattr(backing, "fileName", None)
                        if file_name and is_connected:
                            return file_name
            return None
        except Exception as e:
            logger.error("get_mounted_iso_failed", vm_id=vm_id, error=str(e))
            return None
    
    def list_iso_files(self, datastore_name: str, directory_path: str = "") -> List[Dict[str, Any]]:
        """
        Belirli bir datastore ve klasör altındaki ISO dosyalarını listele.
        
        Args:
            datastore_name: Datastore adı (örn: "datastore1")
            directory_path: Datastore içindeki klasör yolu (örn: "ISOS" veya "ISOS/subdir")
        
        Returns:
            [
              {
                "name": "ubuntu.iso",
                "datastore_path": "[datastore1] ISOS/ubuntu.iso",
                "size": 123456789
              },
              ...
            ]
        """
        if not self.content:
            return []

        try:
            # Datastore objesini bul
            container_view = self.content.viewManager.CreateContainerView(
                self.content.rootFolder, [vim.Datastore], True
            )
            datastores = list(container_view.view)
            container_view.Destroy()

            target_datastore = None
            for ds in datastores:
                if ds.name == datastore_name:
                    target_datastore = ds
                    break

            if not target_datastore:
                logger.warning(f"Datastore bulunamadı: {datastore_name}")
                return []

            browser = target_datastore.browser

            # DatastoreBrowser için path formatı: "[datastore1] ISOS"
            base_path = ""
            if directory_path:
                base_path = directory_path.strip("/").replace("\\", "/")

            if base_path:
                datastore_path = f"[{datastore_name}] {base_path}"
            else:
                datastore_path = f"[{datastore_name}]"

            search_spec = vim.host.DatastoreBrowser.SearchSpec()
            search_spec.query = [vim.host.DatastoreBrowser.IsoImageQuery()]
            # Without FileQueryFlags, Search often returns path-only rows (no fileSize/modification).
            details = vim.FileQueryFlags()
            details.fileSize = True
            details.modification = True
            search_spec.details = details

            task = browser.Search(datastore_path, search_spec)
            result = self._wait_for_task(task)

            iso_files: List[Dict[str, Any]] = []
            if result and getattr(result, "file", None):
                for f in result.file:
                    filename = getattr(f, "path", None)
                    if not filename:
                        continue

                    if base_path:
                        relative_path = f"{base_path}/{filename}"
                    else:
                        relative_path = filename

                    datastore_path_full = f"[{datastore_name}] {relative_path}"

                    mod_raw = getattr(f, "modification", None)
                    modified_iso: Optional[str] = None
                    if mod_raw is not None:
                        try:
                            if hasattr(mod_raw, "isoformat"):
                                modified_iso = mod_raw.isoformat()
                            else:
                                modified_iso = str(mod_raw)
                        except Exception:
                            modified_iso = None

                    iso_files.append(
                        {
                            "name": filename,
                            "datastore_path": datastore_path_full,
                            "size": getattr(f, "fileSize", None),
                            "modified": modified_iso,
                            "file_type": "ISO",
                        }
                    )

            return iso_files
        except Exception as e:
            logger.error(
                "list_iso_files_failed",
                datastore=datastore_name,
                directory=directory_path,
                error=str(e),
            )
            return []
    
    def get_datastores(self) -> List[Dict[str, str]]:
        """Datastore listesi"""
        if not self.content:
            return []
        
        datastores = []
        container = self.content.rootFolder
        view_type = [vim.Datastore]
        recursive = True
        
        container_view = self.content.viewManager.CreateContainerView(
            container, view_type, recursive
        )
        
        for ds in container_view.view:
            datastores.append({
                "name": ds.name,
                "type": ds.summary.type,
                "url": ds.info.url,
            })
        
        container_view.Destroy()
        return datastores
    
    def _wait_for_task(self, task, timeout_seconds: int = 60, vm: Optional[vim.VirtualMachine] = None, task_id: Optional[str] = None):
        """
        Task'in tamamlanmasını bekle (timeout ile) - PyVmomi WaitForTask kullanarak
        
        Args:
            task: Task objesi
            timeout_seconds: Timeout süresi (saniye)
            vm: VirtualMachine objesi (question state'inde otomatik cevap vermek için)
            task_id: Celery task ID (progress tracking için, optional)
        """
        import time
        from pyVmomi import vim
        
        # PyVmomi'nin built-in WaitForTask fonksiyonunu kullan
        # Bu fonksiyon task state'ini otomatik olarak günceller
        try:
            # Task_id varsa VMware task Moid'ini Redis'e kaydet (cancel endpoint'inde kullanılacak)
            if task_id:
                try:
                    import json
                    # Singleton Redis client kullan (connection leak önlemek için)
                    progress_redis_client = get_redis_client_progress()
                    if progress_redis_client is None:
                        logger.warning("Redis client for progress tracking is not available")
                    
                    # VMware task bilgilerini al
                    vmware_task_moid = task._moId if hasattr(task, '_moId') else None
                    vmware_task_key = task.info.key if hasattr(task, 'info') and hasattr(task.info, 'key') else None
                    
                    if progress_redis_client and vmware_task_moid:
                        # Mevcut progress data'yı oku
                        progress_key = f"snapshot_task:{task_id}"
                        try:
                            progress_data_str = progress_redis_client.get(progress_key)
                            if progress_data_str:
                                try:
                                    progress_data = json.loads(progress_data_str)
                                except json.JSONDecodeError:
                                    progress_data = {}
                            else:
                                progress_data = {}
                            
                            # VMware task bilgisini ekle
                            progress_data['vmware_task_moid'] = str(vmware_task_moid)
                            if vmware_task_key:
                                progress_data['vmware_task_key'] = str(vmware_task_key)
                            
                            # Tekrar yaz (TTL: 2 saat)
                            progress_redis_client.setex(progress_key, 7200, json.dumps(progress_data))
                            logger.info(f"VMware task Moid kaydedildi: {vmware_task_moid} for Celery task: {task_id}")
                        except Exception as redis_error:
                            logger.warning(f"Failed to save VMware task Moid to Redis: {redis_error}")
                    elif not progress_redis_client:
                        logger.warning("Cannot save VMware task Moid: Redis client not available")
                    else:
                        logger.warning(f"VMware task Moid alınamadı for Celery task: {task_id}")
                except Exception as moid_error:
                    logger.warning(f"VMware task Moid kaydedilemedi: {moid_error}", exc_info=True)
            
            # WaitForTask kullan (eğer mevcut ise)
            # Eğer yoksa manuel polling yap
            start_time = time.time()
            last_progress = -1
            last_progress_update = 0  # Son progress update zamanı (saniye)
            progress_update_interval = 1.0  # Progress update interval (saniye) - ISO Upload gibi düzenli güncelleme
            
            while True:
                # Cancel flag kontrolü - Her loop'un BAŞINDA kontrol et (öncelikli)
                should_cancel = False
                if task_id:
                    try:
                        # Singleton Redis client kullan (connection leak önlemek için)
                        cancel_redis_client = get_redis_client_cancel()
                        if cancel_redis_client is None:
                            logger.warning("Redis client for cancel flag is not available, skipping cancel check")
                        else:
                            cancel_flag_key = f"snapshot_task_cancel:{task_id}"
                            
                            logger.debug(f"Checking cancel flag for task: {task_id}, key: {cancel_flag_key}")
                            # Key'i bytes olarak encode et (decode_responses=False kullanıyoruz)
                            cancel_flag_key_bytes = cancel_flag_key.encode('utf-8')
                            cancel_flag = cancel_redis_client.get(cancel_flag_key_bytes)
                            # Eğer None dönerse string key ile de dene (backward compatibility)
                            if cancel_flag is None:
                                cancel_flag = cancel_redis_client.get(cancel_flag_key)
                            logger.debug(f"Cancel flag value for task {task_id}: {cancel_flag} (type: {type(cancel_flag)})")
                            
                            # Bytes ise decode et veya string ise direkt kullan
                            if cancel_flag:
                                if isinstance(cancel_flag, bytes):
                                    cancel_flag = cancel_flag.decode('utf-8')
                                # "1" veya "true" veya "True" ise cancel
                                if cancel_flag in ["1", "true", "True"]:
                                    should_cancel = True
                                    logger.info(f"Cancel flag detected for task: {task_id}, cancelling vCenter task (state: {task.info.state if hasattr(task, 'info') else 'unknown'})")
                                else:
                                    logger.debug(f"Cancel flag found but value is not '1': {cancel_flag}")
                            else:
                                logger.debug(f"No cancel flag found for task: {task_id} (key: {cancel_flag_key})")
                                # Debug: Tüm cancel flag key'lerini listele
                                try:
                                    all_cancel_keys = cancel_redis_client.keys("snapshot_task_cancel:*")
                                    logger.debug(f"All cancel flag keys in Redis: {[k.decode('utf-8') if isinstance(k, bytes) else k for k in all_cancel_keys]}")
                                    # Eğer key listede varsa ama get() None dönüyorsa, bu bir sorun
                                    if cancel_flag_key.encode('utf-8') in all_cancel_keys or cancel_flag_key in all_cancel_keys:
                                        logger.warning(f"CRITICAL: Cancel flag key exists in Redis but get() returns None! Key: {cancel_flag_key}")
                                        # Tekrar dene
                                        cancel_flag = cancel_redis_client.get(cancel_flag_key)
                                        logger.warning(f"Retry get() result: {cancel_flag} (type: {type(cancel_flag)})")
                                except Exception as keys_error:
                                    logger.debug(f"Failed to list cancel keys: {keys_error}")
                    except Exception as cancel_check_error:
                        logger.error(f"Failed to check cancel flag: {cancel_check_error}", exc_info=True)
                
                # Cancel isteği varsa task'ı hemen cancel et (diğer kontrollerden önce)
                if should_cancel:
                    try:
                        # Task'ı cancel et
                        logger.info(f"Cancelling vCenter task: {task_id}")
                        task.CancelTask()
                        logger.info(f"vCenter task CancelTask() called successfully")
                        
                        # Cancel işlemi sırasında question varsa otomatik "OK" cevabı ver
                        if vm:
                            max_question_retries = 5
                            for question_retry in range(max_question_retries):
                                time.sleep(0.5)  # Question'ın oluşması için bekle
                                try:
                                    if hasattr(vm, 'runtime') and hasattr(vm.runtime, 'question'):
                                        question = vm.runtime.question
                                        if question:
                                            logger.info(f"VMware question detected after cancel, answering automatically: {question.text if hasattr(question, 'text') else 'Cancel Task?'}")
                                            question_id = question.id
                                            choices = question.choice.choiceInfo if hasattr(question.choice, 'choiceInfo') else []
                                            if choices:
                                                # "OK", "Yes", "Cancel" içeren seçeneği bul
                                                answer_choice = None
                                                for choice in choices:
                                                    choice_label = choice.label.lower() if hasattr(choice, 'label') else ""
                                                    choice_key = choice.key.lower() if hasattr(choice, 'key') else ""
                                                    # "ok", "yes", "cancel" içeren seçeneği bul
                                                    if any(keyword in choice_label or keyword in choice_key 
                                                           for keyword in ['ok', 'yes', 'cancel']):
                                                        answer_choice = choice.key
                                                        logger.info(f"Answering cancel question with choice: {choice_label or choice_key} (key: {choice.key})")
                                                        break
                                                
                                                # Eğer uygun seçenek bulunamazsa, ilk seçeneği kullan (genelde "OK")
                                                if answer_choice is None and choices:
                                                    answer_choice = choices[0].key
                                                    logger.info(f"Using first choice as answer: {choices[0].label if hasattr(choices[0], 'label') else choices[0].key}")
                                                
                                                if answer_choice:
                                                    try:
                                                        vm.AnswerVM(question_id, answer_choice)
                                                        logger.info(f"Successfully answered cancel question: question_id={question_id}, answer={answer_choice}")
                                                        time.sleep(1)  # Cevap sonrası bekle
                                                        break  # Question cevaplandı, loop'tan çık
                                                    except Exception as answer_error:
                                                        logger.warning(f"Failed to answer cancel question: {answer_error}")
                                                else:
                                                    logger.warning("Cancel question has no answer choice")
                                            else:
                                                logger.warning("Cancel question has no choices")
                                            break  # Question bulundu ve işlendi, loop'tan çık
                                except Exception as question_check_error:
                                    # Question kontrolü başarısız, devam et
                                    pass
                        
                        # Cancel işlemi tamamlandı, exception fırlat
                        logger.info(f"Raising cancellation exception for task: {task_id}")
                        raise Exception("Task cancelled by user")
                    except Exception as cancel_error:
                        if "Task cancelled by user" in str(cancel_error):
                            raise  # Cancel exception'ı yukarı fırlat
                        else:
                            logger.error(f"Failed to cancel vCenter task: {cancel_error}", exc_info=True)
                
                # Task state'ini güncelle (task objesini yeniden query et)
                # PyVmomi'de task state'i otomatik güncellenmez, manuel kontrol etmek gerekir
                try:
                    # VM'de pending question var mı kontrol et (task state'inde question yok, VM'de tutulur)
                    if vm:
                        try:
                            # VM runtime'dan question'ı kontrol et
                            if hasattr(vm, 'runtime') and hasattr(vm.runtime, 'question'):
                                question = vm.runtime.question
                                if question:
                                    # VMware bir soru soruyor - otomatik "Yes" cevabı ver (VMRC gibi)
                                    logger.info("VMware question detected on VM, answering automatically with 'Yes'")
                                    question_id = question.id
                                    choices = question.choice.choiceInfo
                                    if choices:
                                        # "Yes" seçeneğini bul
                                        answer_choice = None
                                        for choice in choices:
                                            choice_label = choice.label.lower() if hasattr(choice, 'label') else ""
                                            choice_key = choice.key.lower() if hasattr(choice, 'key') else ""
                                            # "yes", "ok", "disconnect", "override" içeren seçeneği bul
                                            if any(keyword in choice_label or keyword in choice_key 
                                                   for keyword in ['yes', 'ok', 'disconnect', 'override', 'continue', 'anyway']):
                                                answer_choice = choice.key
                                                logger.info(f"Answering question with choice: {choice_label or choice_key} (key: {choice.key})")
                                                break
                                        
                                        # Eğer uygun seçenek bulunamazsa, ilk seçeneği kullan
                                        if answer_choice is None and choices:
                                            answer_choice = choices[0].key
                                            logger.info(f"Using first choice as answer: {choices[0].label if hasattr(choices[0], 'label') else choices[0].key} (key: {choices[0].key})")
                                        
                                        if answer_choice:
                                            try:
                                                logger.info(f"Calling AnswerVM: question_id={question_id}, answer_choice={answer_choice}, vm={vm.name if hasattr(vm, 'name') else 'unknown'}")
                                                vm.AnswerVM(question_id, answer_choice)
                                                logger.info(f"Successfully answered VM question: question_id={question_id}, answer={answer_choice}")
                                                # Cevap verildikten sonra task'in devam etmesini bekle
                                                time.sleep(2)  # 2 saniye bekle, task state'inin güncellenmesi için
                                            except Exception as answer_error:
                                                logger.error(f"Failed to answer VM question: {answer_error}", exc_info=True)
                                        else:
                                            logger.warning("No answer choice found for question")
                                    else:
                                        logger.warning("Question has no choices")
                        except Exception as question_check_error:
                            # Question kontrolü başarısız, devam et (normal olabilir)
                            pass
                    
                    # Task'in güncel state'ini al
                    # Not: task.info.state direkt okunabilir ama güncellenmeyebilir
                    # Bu yüzden task'i property collector ile takip etmek daha iyi
                    # Ancak basit bir çözüm için task'i yeniden query edebiliriz
                    state = task.info.state
                    
                    # Progress tracking - ISO Upload gibi düzenli güncelleme
                    current_time = time.time()
                    elapsed_time = current_time - start_time
                    
                    # Progress hesaplama: Task state'ine göre progress tahmin et
                    # vCenter task'larında progress bilgisi olmayabilir, bu yüzden elapsed time'a göre tahmin ediyoruz
                    if state == vim.TaskInfo.State.running:
                        # Task çalışıyor - elapsed time'a göre progress tahmin et (max %90, task tamamlanana kadar)
                        # Timeout'un %90'ına kadar progress artır, sonra %90'da sabit tut
                        estimated_progress = min(int((elapsed_time / timeout_seconds) * 90), 90)
                    elif state == vim.TaskInfo.State.queued:
                        # Task kuyrukta - %5-10 arası göster
                        estimated_progress = 5
                    else:
                        # Diğer durumlar için mevcut progress'i kullan
                        estimated_progress = last_progress if last_progress >= 0 else 10
                    
                    # vCenter'dan gelen gerçek progress bilgisi varsa onu kullan
                    if hasattr(task.info, 'progress') and task.info.progress is not None:
                        estimated_progress = task.info.progress
                    
                    # Progress değiştiyse veya belirli aralıklarla güncelle (ISO Upload gibi)
                    if estimated_progress != last_progress or (current_time - last_progress_update) >= progress_update_interval:
                        if estimated_progress != last_progress:
                            logger.info(f"Task progress: {estimated_progress}% (state: {state})")
                            last_progress = estimated_progress
                        
                        last_progress_update = current_time
                        
                        # Celery task için progress'i Redis'e yaz (ISO Upload gibi düzenli güncelleme)
                        if task_id:
                            try:
                                import json
                                from datetime import datetime
                                
                                # Singleton Redis client kullan (connection leak önlemek için)
                                redis_client = get_redis_client_progress()
                                if redis_client is None:
                                    logger.warning("Redis client for progress tracking is not available, skipping progress update")
                                    continue
                                
                                # State'e göre mesaj belirle
                                if state == vim.TaskInfo.State.running:
                                    message = f"Snapshot oluşturuluyor... {estimated_progress}%"
                                elif state == vim.TaskInfo.State.queued:
                                    message = "Snapshot kuyruğa alındı, bekleniyor..."
                                else:
                                    message = f"Snapshot işleniyor... {estimated_progress}%"
                                
                                progress_data = {
                                    "task_id": task_id,
                                    "status": "running" if state == vim.TaskInfo.State.running else "creating",
                                    "progress": estimated_progress,
                                    "message": message,
                                    "updated_at": datetime.utcnow().isoformat(),
                                }
                                redis_client.setex(f"snapshot_task:{task_id}", 7200, json.dumps(progress_data))
                            except Exception as redis_error:
                                logger.warning(f"Failed to update Redis progress: {redis_error}")
                    
                    # Task tamamlandı mı kontrol et
                    if state == vim.TaskInfo.State.success:
                        logger.info("Task başarıyla tamamlandı")
                        return task.info.result
                    elif state == vim.TaskInfo.State.error:
                        error_msg = str(task.info.error) if task.info.error else "Unknown error"
                        logger.error(f"Task hata ile tamamlandı: {error_msg}")
                        raise Exception(f"Task failed: {error_msg}")
                    # NOT: PyVmomi'de TaskInfo.State.question yok, question'lar VM'de tutulur (yukarıda kontrol edildi)
                    elif state == vim.TaskInfo.State.running:
                        # Task hala çalışıyor, devam et
                        pass
                    elif state == vim.TaskInfo.State.queued:
                        # Task kuyrukta, bekliyor
                        pass
                    
                    # Timeout kontrolü
                    elapsed = time.time() - start_time
                    if elapsed > timeout_seconds:
                        logger.error(f"Task timeout: {elapsed:.1f} saniye geçti, state: {state}")
                        raise Exception(f"Task timeout after {timeout_seconds} seconds (current state: {state})")
                    
                    # CPU'yu meşgul etmemek için bekleme
                    time.sleep(1)  # 1 saniye bekle (daha uzun bekleme = daha az CPU kullanımı)
                    
                except Exception as e:
                    # Task query hatası - task tamamlanmış olabilir, son bir kontrol yap
                    try:
                        final_state = task.info.state
                        if final_state == vim.TaskInfo.State.success:
                            return task.info.result
                        elif final_state == vim.TaskInfo.State.error:
                            error_msg = str(task.info.error) if task.info.error else "Unknown error"
                            raise Exception(f"Task failed: {error_msg}")
                    except:
                        pass
                    raise e
                    
        except Exception as e:
            logger.error(f"Task wait error: {e}")
            raise
    
    def upload_file_to_datastore(
        self,
        datastore_name: str,
        file_path: str,
        local_file_path: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        """
        vCenter HTTP API kullanarak datastore'a dosya upload et (SSH gerektirmez)
        
        Args:
            datastore_name: Datastore adı (örn: "datastore1")
            file_path: Datastore içindeki hedef path (örn: "ISOS/filename.iso")
            local_file_path: Yerel dosya yolu
            progress_callback: Progress callback fonksiyonu (sent, total) -> None
        
        Returns:
            bool: Upload başarılı ise True
        """
        if not self.service_instance:
            if not self.connect():
                raise Exception("vCenter'a bağlanılamadı")
        
        try:
            # vCenter HTTP upload URL'i oluştur
            # Format: https://vcenter-host/folder/[datastore]path?dcPath=datacenter&dsName=datastore
            protocol = "https" if self.port == 443 else "http"
            base_url = f"{protocol}://{self.hostname}:{self.port}"
            
            # Datastore'u bul
            datastore = None
            datacenter = None
            container = self.content.rootFolder
            view_type = [vim.Datastore]
            recursive = True
            
            container_view = self.content.viewManager.CreateContainerView(
                container, view_type, recursive
            )
            
            for ds in container_view.view:
                if ds.name == datastore_name:
                    datastore = ds
                    # Datastore'un parent'ı datacenter olmalı
                    parent = ds.parent
                    while parent:
                        if isinstance(parent, vim.Datacenter):
                            datacenter = parent
                            break
                        parent = parent.parent if hasattr(parent, 'parent') else None
                    break
            
            container_view.Destroy()
            
            if not datastore:
                raise Exception(f"Datastore '{datastore_name}' bulunamadı")
            
            if not datacenter:
                raise Exception(f"Datastore '{datastore_name}' için datacenter bulunamadı")
            
            # vSphere 8.0 HTTP upload için doğru endpoint formatı
            # Format: https://vcenter-host/folder/[datastore]path/to/file?dcPath=datacenter&dsName=datastore
            # NOT: file_path zaten "ISOS/filename.iso" formatında geliyor
            # vSphere'de path formatı: [datastore]folder/file.iso
            # URL'de: /folder/[datastore]folder/file.iso
            from urllib.parse import quote, urlencode
            
            # Path'i oluştur: vSphere HTTP upload için path formatı
            # NOT: Path'te [datastore] prefix'i OLMAMALI, sadece klasör/dosya yolu olmalı
            # dsName query parametresi ile datastore belirtiliyor
            # Format: /folder/ISOS/filename.iso?dcPath=datacenter&dsName=datastore1
            if file_path.startswith('['):
                # [datastore] prefix'i varsa kaldır
                # [datastore1]ISOS/filename.iso -> ISOS/filename.iso
                import re
                file_path = re.sub(r'^\[.*?\]', '', file_path).lstrip('/')
                logger.warning(f"File path'ten [datastore] prefix'i kaldırıldı: {file_path}")
            
            # Path'i encode et - sadece klasör/dosya yolu
            encoded_path = quote(file_path, safe='/')
            
            # URL oluştur - path formatı: /folder/ISOS/filename.iso (datastore prefix'i YOK)
            upload_url = f"{base_url}/folder/{encoded_path}"
            
            logger.info(f"Upload URL oluşturuldu: {upload_url}")
            logger.info(f"Datastore: {datastore_name}, File path: {file_path}")
            logger.info(f"Encoded path: {encoded_path}")
            
            # Query parametreleri
            params = {
                "dcPath": datacenter.name,
                "dsName": datastore_name,
            }
            
            # Session oluştur ve authentication yap
            session = requests.Session()
            # CA sertifikası varsa kullan, yoksa doğrulama yapma (mevcut davranış)
            cert_path = self._get_vcenter_cert_path()
            if cert_path:
                logger.info(f"vCenter CA sertifikası kullanılıyor: {cert_path}")
                # SSL context oluştur ve hostname kontrolünü devre dışı bırak
                ssl_context = ssl.create_default_context()
                ssl_context.load_verify_locations(cert_path)
                ssl_context.check_hostname = False  # IP adresi ile bağlanıldığında hostname eşleşmesi kontrolünü atla
                # requests için custom SSL adapter oluştur
                from requests.adapters import HTTPAdapter
                from urllib3.poolmanager import PoolManager
                
                class CustomHTTPAdapter(HTTPAdapter):
                    def init_poolmanager(self, *args, **kwargs):
                        kwargs['ssl_context'] = ssl_context
                        return super().init_poolmanager(*args, **kwargs)
                
                adapter = CustomHTTPAdapter()
                session.mount('https://', adapter)
            else:
                logger.debug(f"vCenter CA sertifikası bulunamadı (SSL doğrulama devre dışı)")
            session.verify = False  # Self-signed certs için
            urllib3.disable_warnings(InsecureRequestWarning)
            
            # vSphere 8.0 için authentication
            # Önce Basic auth dene
            session.auth = (self.username, self.password)
            
            # Alternatif: Session cookie için /ui/login endpoint'ini dene
            try:
                login_url = f"{base_url}/ui/login"
                login_data = {
                    "username": self.username,
                    "password": self.password,
                }
                login_response = session.post(
                    login_url,
                    json=login_data,
                    timeout=30,
                )
                if login_response.status_code in [200, 201]:
                    logger.info("Session cookie başarıyla alındı")
            except Exception as login_error:
                logger.warning(f"Session login denenemedi, Basic auth kullanılıyor: {login_error}")
            
            # Dosya bilgilerini al
            file_size = os.path.getsize(local_file_path)
            
            # Progress callback başlangıcı
            if progress_callback:
                progress_callback(0, file_size)
            
            # vSphere 8.0 HTTP upload için POST kullanılır
            # Headers
            headers = {
                "Content-Type": "application/octet-stream",
            }
            
            # Dosyayı chunk'lar halinde oku ve upload et (progress tracking için)
            chunk_size = 1024 * 1024  # 1MB chunks
            uploaded = 0
            
            with open(local_file_path, 'rb') as f:
                full_url = f"{upload_url}?{urlencode(params)}"
                logger.info(f"Upload başlatılıyor: {full_url}")
                logger.info(f"Datastore: {datastore_name}, Path: {file_path}, Size: {file_size} bytes")
                
                # Chunked upload için dosyayı parçalara böl
                chunks = []
                while True:
                    chunk = f.read(chunk_size)
                    if not chunk:
                        break
                    chunks.append(chunk)
                
                # Tüm chunk'ları birleştir (vCenter API genellikle tüm dosyayı bir seferde bekler)
                # Ancak progress tracking için chunk'ları tek tek işleyebiliriz
                all_data = b''.join(chunks)
                
                # Progress callback - başlangıç
                if progress_callback:
                    progress_callback(0, file_size)
                
                # Chunked upload simülasyonu - her chunk'tan sonra progress güncelle
                # Not: vCenter API'si chunked upload'ı desteklemeyebilir, bu yüzden
                # tüm dosyayı gönderiyoruz ama progress'i simüle ediyoruz
                def upload_with_progress():
                    nonlocal uploaded
                    # Dosyayı chunk'lara böl ve progress callback'i çağır
                    chunk_count = len(chunks)
                    for i, chunk in enumerate(chunks):
                        uploaded += len(chunk)
                        if progress_callback:
                            # Progress'i güncelle (gerçek upload henüz başlamadı)
                            progress_callback(uploaded, file_size)
                        # Küçük bir gecikme ekle (UI'nin güncellenmesi için)
                        time.sleep(0.1)
                
                # Progress tracking'i başlat (thread'de çalıştır)
                import threading
                progress_thread = threading.Thread(target=upload_with_progress, daemon=True)
                progress_thread.start()
                
                # Önce PUT dene
                response = session.put(
                    upload_url,
                    params=params,
                    data=all_data,
                    headers=headers,
                    timeout=600,  # 10 dakika timeout (büyük dosyalar için)
                    stream=False,
                )
                
                logger.info(f"PUT response: HTTP {response.status_code}")
                
                # PUT başarısızsa POST dene
                if response.status_code not in [200, 201, 204]:
                    logger.warning(f"PUT başarısız, POST deneniyor...")
                    response = session.post(
                        upload_url,
                        params=params,
                        data=all_data,
                        headers=headers,
                        timeout=600,
                        stream=False,
                    )
                    logger.info(f"POST response: HTTP {response.status_code}")
                
                # Progress'i %100'e güncelle
                if progress_callback:
                    progress_callback(file_size, file_size)
                
                if response.status_code not in [200, 201, 204]:
                    logger.error(f"Response headers: {dict(response.headers)}")
                    logger.error(f"Response text: {response.text[:1000]}")
                
                if response.status_code in [200, 201, 204]:
                    logger.info(f"ISO dosyası başarıyla upload edildi: {file_path}")
                    return True
                else:
                    error_msg = f"Upload başarısız: HTTP {response.status_code}"
                    if response.text:
                        error_msg += f" - {response.text[:500]}"
                    logger.error(error_msg)
                    raise Exception(error_msg)
                    
        except Exception as e:
            logger.error(f"HTTP upload hatası: {e}", exc_info=True)
            raise

    def get_top_talkers(self, limit: int = 10) -> List[Dict[str, Any]]:
        """En çok kaynak kullanan VM'leri getir (CPU/RAM/Disk/Network)"""
        if not self.content:
            return []
        
        try:
            # Tüm VM'leri al
            container = self.content.rootFolder
            view_type = [vim.VirtualMachine]
            container_view = self.content.viewManager.CreateContainerView(
                container, view_type, recursive=True
            )
            
            vms = list(container_view.view)
            container_view.Destroy()
            
            # VM metriklerini topla (QuickStats kullanarak hızlı metrikler)
            vm_metrics = []
            for vm in vms:
                try:
                    if vm.runtime.powerState != vim.VirtualMachinePowerState.poweredOn:
                        continue
                    
                    # QuickStats'ten hızlı metrikler
                    stats = vm.summary.quickStats
                    config = vm.config if vm.config else None
                    
                    # CPU kullanımı (MHz)
                    cpu_usage_mhz = stats.overallCpuUsage or 0
                    cpu_allocated_mhz = (config.hardware.numCPU * vm.runtime.host.summary.hardware.cpuMhz) if config and vm.runtime.host else 0
                    cpu_percent = (cpu_usage_mhz / cpu_allocated_mhz * 100) if cpu_allocated_mhz > 0 else 0
                    
                    # Memory kullanımı (MB)
                    memory_usage_mb = stats.guestMemoryUsage or stats.hostMemoryUsage or 0
                    memory_allocated_mb = config.hardware.memoryMB if config else 0
                    memory_percent = (memory_usage_mb / memory_allocated_mb * 100) if memory_allocated_mb > 0 else 0
                    
                    # Disk kullanımı (GB) - VM'deki tüm disklerin toplamı
                    disk_usage_gb = 0.0
                    disk_allocated_gb = 0.0
                    
                    # Tahsis edilen disk alanı: Tüm VirtualDisk'lerin capacityInKB toplamı
                    if config and config.hardware.device:
                        for device in config.hardware.device:
                            if isinstance(device, vim.vm.device.VirtualDisk):
                                if hasattr(device, "capacityInKB") and device.capacityInKB is not None:
                                    disk_allocated_gb += device.capacityInKB / (1024 * 1024)  # KB to GB
                    
                    # Kullanılan disk alanı: VM summary'den committed değeri (daha doğru)
                    if hasattr(vm, 'summary') and hasattr(vm.summary, 'storage'):
                        storage = vm.summary.storage
                        if hasattr(storage, 'committed') and storage.committed is not None:
                            disk_usage_gb = storage.committed / (1024 ** 3)  # bytes to GB
                        # Eğer committed yoksa, uncommitted ile birlikte toplam kullanımı al
                        elif hasattr(storage, 'uncommitted') and storage.uncommitted is not None:
                            # uncommitted genellikle thin provisioning için kullanılır, committed ile birlikte toplam alan
                            committed = getattr(storage, 'committed', 0) or 0
                            uncommitted = storage.uncommitted or 0
                            disk_usage_gb = (committed + uncommitted) / (1024 ** 3)  # bytes to GB
                    
                    disk_percent = (disk_usage_gb / disk_allocated_gb * 100) if disk_allocated_gb > 0 else 0
                    
                    # Network kullanımı (Mbps) - Şimdilik 0, performance manager ile çekilebilir
                    network_received_mbps = 0.0
                    network_transmitted_mbps = 0.0
                    
                    # Toplam skor (weighted average - network olmadan)
                    total_score = (cpu_percent * 0.4 + memory_percent * 0.4 + disk_percent * 0.2)
                    
                    vm_metrics.append({
                        "vm_id": vm._moId,
                        "vm_name": vm.name,
                        "cpu_usage_mhz": cpu_usage_mhz,
                        "cpu_allocated_mhz": cpu_allocated_mhz,
                        "cpu_percent": round(cpu_percent, 2),
                        "memory_usage_mb": memory_usage_mb,
                        "memory_allocated_mb": memory_allocated_mb,
                        "memory_percent": round(memory_percent, 2),
                        "disk_usage_gb": round(disk_usage_gb, 2),
                        "disk_allocated_gb": round(disk_allocated_gb, 2),
                        "disk_percent": round(disk_percent, 2),
                        "network_received_mbps": network_received_mbps,
                        "network_transmitted_mbps": network_transmitted_mbps,
                        "total_score": round(total_score, 2),
                    })
                except Exception as e:
                    logger.warning(f"VM metrikleri çekilemedi: {vm.name if hasattr(vm, 'name') else 'Unknown'}: {e}")
                    continue
            
            # Toplam skora göre sırala ve limit'e göre döndür
            vm_metrics.sort(key=lambda x: x["total_score"], reverse=True)
            return vm_metrics[:limit]
            
        except Exception as e:
            logger.error(f"get_top_talkers failed: {e}", exc_info=True)
            return []
    
    def get_connection_status(self) -> Dict[str, Any]:
        """vCenter bağlantı durumunu kontrol et"""
        try:
            # Mevcut bağlantıyı kontrol et
            if self.service_instance and self.content:
                # Basit bir API çağrısı yaparak bağlantının aktif olduğunu doğrula
                try:
                    _ = self.content.about
                    return {
                        "connected": True,
                        "status": "Bağlı",
                        "version": self.content.about.version if hasattr(self.content.about, 'version') else "Unknown",
                    }
                except Exception as e:
                    # Bağlantı kopmuş olabilir, connection pool'dan invalidate et
                    logger.warning(f"Connection check failed for vCenter {self.vcenter_id}, attempting reconnect: {e}")
                    if self.vcenter_id:
                        from app.services.vcenter_connection_pool import connection_pool
                        connection_pool.invalidate_connection(self.vcenter_id)
                    
                    # Eski bağlantıyı temizle
                    self.disconnect()
                    
                    # Yeniden bağlanmayı dene
                    if self.connect():
                        return {
                            "connected": True,
                            "status": "Bağlı",
                            "version": self.content.about.version if hasattr(self.content.about, 'version') else "Unknown",
                        }
                    else:
                        return {
                            "connected": False,
                            "status": "Bağlantı Kesik",
                            "version": None,
                        }
            else:
                # Bağlantı yok, bağlanmayı dene
                if self.connect():
                    return {
                        "connected": True,
                        "status": "Bağlı",
                        "version": self.content.about.version if hasattr(self.content.about, 'version') else "Unknown",
                    }
                else:
                    return {
                        "connected": False,
                        "status": "Bağlantı Kesik",
                        "version": None,
                    }
        except Exception as e:
            logger.error(f"get_connection_status failed: {e}", exc_info=True)
            # Connection pool'dan invalidate et
            if self.vcenter_id:
                try:
                    from app.services.vcenter_connection_pool import connection_pool
                    connection_pool.invalidate_connection(self.vcenter_id)
                except Exception:
                    pass
            
            return {
                "connected": False,
                "status": "Bağlantı Kesik",
                "version": None,
                "error": str(e),
            }
    
    def get_alarms(self) -> Dict[str, int]:
        """vCenter alarm sayılarını getir (Ciddi, Orta, Bilgilendirme)"""
        if not self.content:
            return {"critical": 0, "warning": 0, "info": 0}
        
        try:
            alarm_manager = self.content.alarmManager
            if not alarm_manager:
                return {"critical": 0, "warning": 0, "info": 0}
            
            # Tüm alarm tanımlarını al
            alarm_defs = alarm_manager.GetAlarm()
            
            # Alarm durumlarını say
            critical_count = 0
            warning_count = 0
            info_count = 0
            
            # Tüm entity'lerdeki aktif alarm'ları kontrol et
            container = self.content.rootFolder
            view_type = [vim.ManagedEntity]
            container_view = self.content.viewManager.CreateContainerView(
                container, view_type, recursive=True
            )
            
            for entity in container_view.view:
                try:
                    # Entity'nin alarm durumunu kontrol et
                    alarm_state = alarm_manager.GetAlarmState(entity)
                    if alarm_state:
                        for state in alarm_state:
                            severity = state.overallStatus
                            if severity == vim.ManagedEntityStatus.red:
                                critical_count += 1
                            elif severity == vim.ManagedEntityStatus.yellow:
                                warning_count += 1
                            elif severity == vim.ManagedEntityStatus.green:
                                # Green genellikle bilgilendirme değil, ama sayıyoruz
                                pass
                except Exception:
                    continue
            
            container_view.Destroy()
            
            return {
                "critical": critical_count,
                "warning": warning_count,
                "info": info_count,
            }
        except Exception as e:
            logger.error(f"get_alarms failed: {e}", exc_info=True)
            return {"critical": 0, "warning": 0, "info": 0}
    
    def get_vm_performance_metrics(self, hours: int = 1, limit: int = 10) -> List[Dict[str, Any]]:
        """Son N saat içinde en çok CPU, RAM veya Network kullanan VM'leri getir"""
        if not self.content:
            return []
        
        try:
            from datetime import datetime, timedelta
            perf_manager = self.content.perfManager
            
            # Zaman aralığını hesapla
            end_time = datetime.now()
            start_time = end_time - timedelta(hours=hours)
            
            # Tüm VM'leri al
            container = self.content.rootFolder
            view_type = [vim.VirtualMachine]
            container_view = self.content.viewManager.CreateContainerView(
                container, view_type, recursive=True
            )
            
            vms = [vm for vm in container_view.view if vm.runtime.powerState == vim.VirtualMachinePowerState.poweredOn]
            container_view.Destroy()
            
            if not vms:
                return []
            
            # Performance counter ID'lerini al
            # CPU: cpu.usage.average (counterId: 1)
            # Memory: mem.usage.average (counterId: 6)
            # Network: net.received.average (counterId: 104), net.transmitted.average (counterId: 105)
            
            vm_metrics = []
            
            for vm in vms:
                try:
                    # QuickStats'ten anlık metrikler (performance manager yerine daha hızlı)
                    stats = vm.summary.quickStats
                    config = vm.config if vm.config else None
                    
                    # CPU kullanımı (MHz)
                    cpu_usage_mhz = stats.overallCpuUsage or 0
                    cpu_allocated_mhz = (config.hardware.numCPU * vm.runtime.host.summary.hardware.cpuMhz) if config and vm.runtime.host else 0
                    cpu_percent = (cpu_usage_mhz / cpu_allocated_mhz * 100) if cpu_allocated_mhz > 0 else 0
                    
                    # Memory kullanımı (MB)
                    memory_usage_mb = stats.guestMemoryUsage or stats.hostMemoryUsage or 0
                    memory_allocated_mb = config.hardware.memoryMB if config else 0
                    memory_percent = (memory_usage_mb / memory_allocated_mb * 100) if memory_allocated_mb > 0 else 0
                    
                    # Network kullanımı (Mbps) - QuickStats'te yok, 0 olarak bırakıyoruz
                    network_mbps = 0.0
                    
                    # En yüksek kullanım yüzdesini bul (CPU, RAM, Network arasından)
                    max_usage_percent = max(cpu_percent, memory_percent, network_mbps)
                    
                    vm_metrics.append({
                        "vm_id": vm._moId,
                        "vm_name": vm.name,
                        "cpu_percent": round(cpu_percent, 2),
                        "cpu_usage_mhz": cpu_usage_mhz,
                        "memory_percent": round(memory_percent, 2),
                        "memory_usage_mb": memory_usage_mb,
                        "network_mbps": network_mbps,
                        "max_usage_percent": round(max_usage_percent, 2),
                    })
                except Exception as e:
                    logger.warning(f"VM performance metrics çekilemedi: {vm.name if hasattr(vm, 'name') else 'Unknown'}: {e}")
                    continue
            
            # En yüksek kullanıma göre sırala
            vm_metrics.sort(key=lambda x: x["max_usage_percent"], reverse=True)
            
            return vm_metrics[:limit]
            
        except Exception as e:
            logger.error(f"get_vm_performance_metrics failed: {e}", exc_info=True)
            return []
    
    def get_critical_alarms(self, limit: int = 5) -> List[Dict[str, Any]]:
        """En kritik alarm'ları getir (severity'ye göre sıralı)"""
        if not self.content:
            return []
        
        try:
            alarm_manager = self.content.alarmManager
            if not alarm_manager:
                return []
            
            all_alarms = []
            
            # Tüm entity'lerdeki aktif alarm'ları topla
            container = self.content.rootFolder
            view_type = [vim.ManagedEntity]
            container_view = self.content.viewManager.CreateContainerView(
                container, view_type, recursive=True
            )
            
            for entity in container_view.view:
                try:
                    # Entity'nin alarm durumunu kontrol et
                    alarm_states = alarm_manager.GetAlarmState(entity)
                    if alarm_states:
                        for alarm_state in alarm_states:
                            try:
                                alarm = alarm_state.alarm
                                severity = alarm_state.overallStatus
                                
                                # Sadece red (critical) ve yellow (warning) alarm'ları al
                                if severity in [vim.ManagedEntityStatus.red, vim.ManagedEntityStatus.yellow]:
                                    # Alarm bilgilerini topla
                                    alarm_info = alarm.info if hasattr(alarm, 'info') else None
                                    alarm_name = alarm_info.name if alarm_info and hasattr(alarm_info, 'name') else "Unknown Alarm"
                                    alarm_description = alarm_info.description if alarm_info and hasattr(alarm_info, 'description') else ""
                                    
                                    # Entity bilgilerini al
                                    entity_name = entity.name if hasattr(entity, 'name') else "Unknown"
                                    entity_type = type(entity).__name__.replace("vim.", "") if hasattr(entity, '__class__') else "Unknown"
                                    
                                    # Severity'yi string'e çevir
                                    severity_str = "critical" if severity == vim.ManagedEntityStatus.red else "warning"
                                    
                                    # Zaman bilgisi
                                    alarm_time = None
                                    if hasattr(alarm_state, 'time') and alarm_state.time:
                                        try:
                                            from datetime import datetime
                                            if isinstance(alarm_state.time, datetime):
                                                alarm_time = alarm_state.time.isoformat()
                                            else:
                                                alarm_time = str(alarm_state.time)
                                        except Exception:
                                            alarm_time = None
                                    
                                    all_alarms.append({
                                        "alarm_name": alarm_name,
                                        "description": alarm_description,
                                        "severity": severity_str,
                                        "entity_name": entity_name,
                                        "entity_type": entity_type,
                                        "entity_id": entity._moId if hasattr(entity, '_moId') else None,
                                        "time": alarm_time,
                                        "acknowledged": alarm_state.acknowledged if hasattr(alarm_state, 'acknowledged') else False,
                                    })
                            except Exception as e:
                                logger.warning(f"Failed to process alarm state: {e}")
                                continue
                except Exception as e:
                    logger.warning(f"Failed to get alarm state for entity: {e}")
                    continue
            
            container_view.Destroy()
            
            # Severity'ye göre sırala (critical önce, sonra warning)
            def sort_key(alarm):
                severity_order = {"critical": 0, "warning": 1}
                return (severity_order.get(alarm["severity"], 99), alarm.get("time", ""))
            
            all_alarms.sort(key=sort_key)
            
            # Limit'e göre döndür
            return all_alarms[:limit]
            
        except Exception as e:
            logger.error(f"get_critical_alarms failed: {e}", exc_info=True)
            return []

