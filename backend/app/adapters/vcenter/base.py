from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
from dataclasses import dataclass


@dataclass
class VMInfo:
    """VM bilgileri için data class"""
    vm_id: str
    name: str
    ip_address: Optional[str]
    power_state: str
    cpu_count: int
    memory_mb: int
    os_version: Optional[str]
    tags: List[Dict[str, str]]
    metadata: Dict[str, Any]
    # Opsiyonel disk bilgileri (vCenter'dan toplu çekilebilir)
    disk_count: Optional[int] = None
    disk_total_gb: Optional[float] = None
    # ISO mount bilgileri (PropertyCollector'dan parse edilir)
    iso_mounted: Optional[bool] = None
    iso_mounted_path: Optional[str] = None


class VCenterAdapter(ABC):
    """vCenter adapter interface"""
    
    @abstractmethod
    def connect(self) -> bool:
        """vCenter'a bağlan"""
        pass
    
    @abstractmethod
    def disconnect(self) -> None:
        """Bağlantıyı kapat"""
        pass
    
    @abstractmethod
    def get_all_vms(self) -> List[VMInfo]:
        """Tüm VM'leri getir"""
        pass
    
    @abstractmethod
    def get_vm_by_id(self, vm_id: str) -> Optional[VMInfo]:
        """ID'ye göre VM getir"""
        pass
    
    @abstractmethod
    def get_summary(self) -> Dict[str, Any]:
        """vCenter genel özet bilgileri (CPU/Memory/Storage/VM/Host sayıları)"""
        pass
    
    @abstractmethod
    def power_on_vm(self, vm_id: str) -> bool:
        """VM'yi aç"""
        pass
    
    @abstractmethod
    def power_off_vm(self, vm_id: str) -> bool:
        """VM'yi kapat"""
        pass
    
    @abstractmethod
    def reboot_vm(self, vm_id: str) -> bool:
        """VM'yi yeniden başlat"""
        pass
    
    @abstractmethod
    def suspend_vm(self, vm_id: str) -> bool:
        """VM'yi suspend et"""
        pass
    
    @abstractmethod
    def shutdown_guest_vm(self, vm_id: str) -> bool:
        """Guest OS'i graceful shutdown yap"""
        pass
    
    @abstractmethod
    def reset_vm(self, vm_id: str) -> bool:
        """VM'yi hard reset yap"""
        pass
    
    @abstractmethod
    def restart_guest_vm(self, vm_id: str) -> bool:
        """Guest OS'i graceful restart yap"""
        pass
    
    @abstractmethod
    def create_snapshot(self, vm_id: str, snapshot_name: str, description: str = "", include_memory: bool = False, task_id: Optional[str] = None) -> Optional[str]:
        """Snapshot oluştur, snapshot ID döndür
        
        Args:
            vm_id: VM ID
            snapshot_name: Snapshot adı
            description: Snapshot açıklaması
            include_memory: Memory dahil edilsin mi
            task_id: Celery task ID (progress tracking için, optional)
        """
        pass
    
    @abstractmethod
    def get_console_ticket(self, vm_id: str) -> Optional[dict]:
        """Console ticket bilgileri - VMRC ve WebMKS desteği"""
        pass
    
    @abstractmethod
    def mount_iso(self, vm_id: str, datastore_path: str) -> bool:
        """ISO mount et"""
        pass
    
    @abstractmethod
    def get_datastores(self) -> List[Dict[str, str]]:
        """Datastore listesi"""
        pass









