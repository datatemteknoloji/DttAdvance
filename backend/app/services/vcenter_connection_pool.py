"""
vCenter Connection Pool - pyVmomi bağlantılarını cache'leyip yönetir
Her vCenter için bir persistent connection açık tutar
"""
import threading
from typing import Dict, Optional
from datetime import datetime, timedelta
from app.adapters.vcenter.pyvmomi_adapter import PyVmomiAdapter
from app.core.logging import get_logger

logger = get_logger(__name__)


class VCenterConnection:
    """vCenter pyVmomi bağlantı bilgileri"""
    def __init__(self, adapter: PyVmomiAdapter, connected_at: datetime):
        self.adapter = adapter
        self.connected_at = connected_at
        self.last_used = datetime.now()
        self.is_active = True
    
    def is_valid(self) -> bool:
        """Bağlantı geçerli mi kontrol et"""
        if not self.is_active:
            return False
        if not self.adapter or not self.adapter.service_instance:
            return False
        # Bağlantı 60 dakikadan eski ise yeniden bağlanmayı öner
        if datetime.now() - self.connected_at > timedelta(hours=1):
            return False
        return True
    
    def mark_used(self):
        """Bağlantı kullanıldı olarak işaretle"""
        self.last_used = datetime.now()


class VCenterConnectionPool:
    """
    vCenter pyVmomi bağlantılarını yönetir ve cache'ler
    Thread-safe singleton pattern
    """
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(VCenterConnectionPool, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._connections: Dict[int, VCenterConnection] = {}  # {vcenter_id: VCenterConnection}
    
    def get_connection(
        self,
        vcenter_id: int,
        hostname: str,
        port: int,
        username: str,
        password: str
    ) -> Optional[PyVmomiAdapter]:
        """
        vCenter için geçerli bir connection al veya oluştur
        Thread-safe - CRITICAL: Lock sadece cache okuma/yazma için tutulur,
        connect() sırasında lock serbest bırakılır (13+ saniye bloklama önlenir)
        """
        # 1. Lock ile cache'den oku
        with self._lock:
            if vcenter_id in self._connections:
                connection = self._connections[vcenter_id]
                if connection.is_valid():
                    connection.mark_used()
                    return connection.adapter
                else:
                    # Geçersiz connection'ı temizle
                    try:
                        if connection.adapter:
                            connection.adapter.disconnect()
                    except Exception as e:
                        logger.warning(f"Error disconnecting old connection for vCenter ID {vcenter_id}: {e}")
                    del self._connections[vcenter_id]
        
        # 2. Lock SERBEST - Yeni connection oluştur (bu 10+ saniye sürebilir)
        # Lock tutulmadığı için diğer vCenter'lar bloklanmaz
        adapter = PyVmomiAdapter(
            hostname=hostname,
            port=port,
            username=username,
            password=password,
            vcenter_id=vcenter_id
        )
        if adapter.connect():
            # 3. Lock ile cache'e yaz
            with self._lock:
                connection = VCenterConnection(adapter=adapter, connected_at=datetime.now())
                self._connections[vcenter_id] = connection
                logger.info(f"New persistent connection created and cached for vCenter ID: {vcenter_id}")
            return adapter
        else:
            logger.error(f"Failed to create connection for vCenter ID: {vcenter_id}")
            return None
    
    def invalidate_connection(self, vcenter_id: int):
        """Connection'ı geçersiz kıl ve kapat"""
        with self._lock:
            if vcenter_id in self._connections:
                connection = self._connections[vcenter_id]
                try:
                    if connection.adapter:
                        connection.adapter.disconnect()
                except Exception as e:
                    logger.warning(f"Error disconnecting connection for vCenter ID {vcenter_id}: {e}")
                del self._connections[vcenter_id]
                logger.info(f"Connection invalidated for vCenter ID: {vcenter_id}")
    
    def cleanup_idle_connections(self, idle_minutes: int = 30):
        """Idle connection'ları temizle (background task için)"""
        with self._lock:
            now = datetime.now()
            idle_vcenters = []
            
            for vcenter_id, connection in self._connections.items():
                idle_time = now - connection.last_used
                if idle_time > timedelta(minutes=idle_minutes):
                    idle_vcenters.append(vcenter_id)
            
            for vcenter_id in idle_vcenters:
                connection = self._connections[vcenter_id]
                try:
                    if connection.adapter:
                        connection.adapter.disconnect()
                except Exception as e:
                    logger.warning(f"Error disconnecting idle connection for vCenter ID {vcenter_id}: {e}")
                del self._connections[vcenter_id]
                logger.info(f"Idle connection cleaned up for vCenter ID: {vcenter_id}")
    
    def get_connection_count(self) -> int:
        """Cache'deki connection sayısını döndür"""
        with self._lock:
            return len(self._connections)


# Singleton instance
connection_pool = VCenterConnectionPool()

