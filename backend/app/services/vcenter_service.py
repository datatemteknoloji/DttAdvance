from sqlalchemy.orm import Session
from typing import List, Optional
import ipaddress
import socket
from app.models.vcenter import VCenter
from app.repositories.vcenter_repository import VCenterRepository
from app.adapters.vcenter.pyvmomi_adapter import PyVmomiAdapter
from app.core.security import encrypt_secret, decrypt_secret
from app.core.logging import get_logger
from app.services.vcenter_connection_pool import connection_pool

logger = get_logger(__name__)


class VCenterService:
    def __init__(self, db: Session):
        self.db = db
        self.vcenter_repo = VCenterRepository(db)
        self._active_vcenters_cache: Optional[List[VCenter]] = None
    
    def _is_ip_address(self, hostname: str) -> bool:
        """Hostname IP adresi mi kontrol et"""
        try:
            ipaddress.ip_address(hostname)
            return True
        except ValueError:
            return False
    
    def _resolve_ip(self, hostname: str) -> str | None:
        """FQDN'den IP resolve et"""
        try:
            ip = socket.gethostbyname(hostname)
            return ip
        except socket.gaierror:
            return None
    
    def create_vcenter(
        self,
        environment_name: str,
        hostname: str,  # IP veya FQDN
        port: int,
        username: str,
        password: str,
        iso_path: str | None = None,
    ) -> VCenter:
        """Yeni vCenter ekle - Unique validation ile"""
        # 1. Hostname unique kontrolü
        existing = self.vcenter_repo.get_by_hostname(hostname)
        if existing:
            raise ValueError(f"Bu hostname/IP ({hostname}) zaten kayıtlı: {existing.environment_name}")
        
        # 2. IP bazlı duplicate kontrolü
        connection_ip = None
        if self._is_ip_address(hostname):
            # Hostname zaten IP ise
            connection_ip = hostname
            # Aynı IP'ye sahip başka bir kayıt var mı? (farklı hostname ile)
            existing_by_ip = self.vcenter_repo.get_by_connection_ip(hostname)
            if existing_by_ip:
                raise ValueError(f"Bu IP ({hostname}) başka bir vCenter'a ait: {existing_by_ip.environment_name} (hostname: {existing_by_ip.hostname})")
        else:
            # FQDN ise IP'yi resolve et ve kontrol et
            resolved_ip = self._resolve_ip(hostname)
            if resolved_ip:
                connection_ip = resolved_ip
                # Resolve edilen IP'ye sahip başka bir kayıt var mı?
                existing_by_ip = self.vcenter_repo.get_by_connection_ip(resolved_ip)
                if existing_by_ip and existing_by_ip.hostname != hostname:
                    raise ValueError(f"Bu FQDN'nin IP'si ({resolved_ip}) başka bir vCenter'a ait: {existing_by_ip.environment_name} (hostname: {existing_by_ip.hostname})")
        
        encrypted_password = encrypt_secret(password)
        
        vcenter = VCenter(
            environment_name=environment_name,
            hostname=hostname,
            connection_ip=connection_ip,  # Metadata olarak sakla
            port=port,
            username=username,
            encrypted_password=encrypted_password,
            iso_path=iso_path,
            is_active=True,  # Explicit olarak True set et - hata durumunda bile görülebilmeli
        )
        
        return self.vcenter_repo.create(vcenter)
    
    def get_all_vcenters(self, include_inactive: bool = False) -> List[VCenter]:
        """Tüm vCenter'ları getir
        
        Args:
            include_inactive: True ise aktif olmayan vCenter'lar da dahil edilir
        """
        if not include_inactive and self._active_vcenters_cache is not None:
            return self._active_vcenters_cache

        vcenters = self.vcenter_repo.get_all(include_inactive=include_inactive)
        if not include_inactive:
            self._active_vcenters_cache = vcenters
        return vcenters
    
    def _vcenter_still_exists(self, vcenter_id: int) -> bool:
        """Uzun süren döngülerde vCenter bu arada silindi mi? (silinene bağlanmayı önler)

        Sorgu hata verirse eski davranış korunur (True döner).
        """
        try:
            exists = self.db.query(VCenter.id).filter(VCenter.id == vcenter_id).first() is not None
        except Exception as e:
            logger.warning("vcenter_exists_check_failed", vcenter_id=vcenter_id, error=str(e))
            try:
                self.db.rollback()
            except Exception:
                pass
            return True
        if not exists:
            logger.info("vcenter_deleted_during_iteration_skipped", vcenter_id=vcenter_id)
        return exists

    def get_vcenter_by_id(self, vcenter_id: int) -> Optional[VCenter]:
        """ID'ye göre vCenter getir"""
        return self.vcenter_repo.get_by_id(vcenter_id)
    
    def get_adapter(self, vcenter: VCenter, use_cache: bool = True) -> PyVmomiAdapter:
        """
        vCenter için adapter instance oluştur veya cache'den al
        use_cache=False ise her zaman yeni adapter oluşturur (test için)
        """
        password = decrypt_secret(vcenter.encrypted_password)
        
        # Connection pool kullan (cache'li bağlantı)
        if use_cache:
            adapter = connection_pool.get_connection(
                vcenter_id=vcenter.id,
                hostname=vcenter.hostname,
                port=vcenter.port,
                username=vcenter.username,
                password=password
            )
            if adapter:
                return adapter
        
        # Cache'den alınamadı veya use_cache=False ise yeni adapter oluştur
        return PyVmomiAdapter(
            hostname=vcenter.hostname,
            port=vcenter.port,
            username=vcenter.username,
            password=password,
            vcenter_id=vcenter.id,
        )
    
    def update_vcenter(
        self,
        vcenter_id: int,
        environment_name: str | None = None,
        hostname: str | None = None,
        port: int | None = None,
        username: str | None = None,
        password: str | None = None,
        iso_path: str | None = None,
    ) -> VCenter:
        """vCenter güncelle"""
        vcenter = self.get_vcenter_by_id(vcenter_id)
        if not vcenter:
            raise ValueError("vCenter bulunamadı")
        
        if environment_name is not None:
            vcenter.environment_name = environment_name
        if hostname is not None:
            vcenter.hostname = hostname
        if port is not None:
            vcenter.port = port
        if username is not None:
            vcenter.username = username
        if password is not None:
            vcenter.encrypted_password = encrypt_secret(password)
        if iso_path is not None:
            vcenter.iso_path = iso_path
        
        return self.vcenter_repo.update(vcenter)
    
    def delete_vcenter(self, vcenter_id: int) -> None:
        """vCenter sil"""
        vcenter = self.get_vcenter_by_id(vcenter_id)
        if not vcenter:
            raise ValueError("vCenter bulunamadı")
        
        self.vcenter_repo.delete(vcenter_id)
    
    def test_connection(self, vcenter_id: int) -> bool:
        """vCenter bağlantı testi - cache kullanmaz, her zaman yeni bağlantı test eder"""
        vcenter = self.get_vcenter_by_id(vcenter_id)
        if not vcenter:
            logger.error("vcenter_not_found", vcenter_id=vcenter_id)
            return False
        
        try:
            # Test için cache kullanma, her zaman yeni adapter oluştur
            adapter = self.get_adapter(vcenter, use_cache=False)
        except Exception as e:
            logger.error("vcenter_adapter_creation_failed", vcenter_id=vcenter_id, error=str(e))
            # Şifre çözme hatası olabilir - kullanıcıya bilgi ver
            if "InvalidSignature" in str(e) or "Signature did not match" in str(e):
                raise ValueError("Şifre çözme hatası: vCenter şifresi yanlış şifrelenmiş. Lütfen vCenter kaydını düzenleyip şifreyi yeniden girin.")
            raise
        
        try:
            result = adapter.connect()
            adapter.disconnect()  # Test bağlantısı, disconnect et
            return result
        except Exception as e:
            error_str = str(e)
            logger.error("vcenter_connection_test_failed", vcenter_id=vcenter_id, error=error_str)
            
            # InvalidLogin hatasını yakala ve daha açıklayıcı mesaj ver
            if "InvalidLogin" in error_str or "incorrect user name or password" in error_str.lower():
                raise ValueError("vCenter bağlantısı başarısız: Kullanıcı adı veya şifre yanlış. Lütfen vCenter kaydını düzenleyip kullanıcı adı ve şifrenin doğru olduğundan emin olun.")
            
            # Diğer hatalar için genel mesaj
            raise ValueError(f"vCenter bağlantısı başarısız: {error_str}")

    def get_summary(self, vcenter: VCenter) -> Optional[dict]:
        """Belirli bir vCenter için özet (CPU/Memory/Storage/VM/Host)."""
        adapter = self.get_adapter(vcenter, use_cache=True)
        # Connection pool'dan alınan adapter zaten bağlı olabilir
        if not adapter.service_instance:
            if not adapter.connect():
                logger.error("vcenter_summary_failed", vcenter_id=vcenter.id, reason="connection_failed")
                return None
        try:
            summary = adapter.get_summary()
            if summary is None:
                return None
            return summary
        except Exception as e:
            logger.error("vcenter_summary_error", vcenter_id=vcenter.id, error=str(e))
            return None
        # Connection pool bağlantıyı yönetir, disconnect etme
    
    def get_top_talkers(self, limit: int = 10) -> List[dict]:
        """Tüm vCenter'lar için en çok kaynak kullanan VM'leri getir"""
        all_talkers = []
        vcenters = self.get_all_vcenters()
        
        for vcenter in vcenters:
            if not self._vcenter_still_exists(vcenter.id):
                continue  # döngü sürerken silindi (stale liste)
            adapter = self.get_adapter(vcenter, use_cache=True)
            # Connection pool'dan alınan adapter zaten bağlı olabilir
            if not adapter.service_instance:
                if not adapter.connect():
                    continue
            try:
                talkers = adapter.get_top_talkers(limit=limit)
                for talker in talkers:
                    talker["vcenter_id"] = vcenter.id
                    talker["vcenter_name"] = vcenter.environment_name or vcenter.hostname
                all_talkers.extend(talkers)
            except Exception as e:
                logger.error(f"get_top_talkers failed for vcenter {vcenter.id}: {e}")
            # Connection pool bağlantıyı yönetir, disconnect etme
        
        # Tüm vCenter'lar için toplam skora göre sırala
        all_talkers.sort(key=lambda x: x.get("total_score", 0), reverse=True)
        return all_talkers[:limit]
    
    def get_connection_statuses(self) -> List[dict]:
        """Tüm vCenter'lar için bağlantı durumlarını getir
        
        CRITICAL: Her vCenter için ayrı try-catch ile izole edilmiş.
        Bir vCenter'da hata olsa bile diğerleri işlenir.
        """
        statuses = []
        try:
            vcenters = self.get_all_vcenters()
        except Exception as e:
            # DB query hatası - boş liste döndür
            logger.error(f"get_all_vcenters failed in get_connection_statuses: {e}", exc_info=True)
            return []
        
        for vcenter in vcenters:
            if not self._vcenter_still_exists(vcenter.id):
                continue  # döngü sürerken silindi (stale liste)
            try:
                # Adapter oluşturma hatası olabilir (decrypt hatası, vb.)
                try:
                    adapter = self.get_adapter(vcenter, use_cache=True)
                except Exception as adapter_error:
                    logger.error(f"get_adapter failed for vcenter {vcenter.id}: {adapter_error}", exc_info=True)
                    statuses.append({
                        "vcenter_id": vcenter.id,
                        "vcenter_name": vcenter.environment_name or vcenter.hostname,
                        "hostname": vcenter.hostname,
                        "connected": False,
                        "status": "Bağlantı Kesik",
                        "version": None,
                        "error": f"Adapter creation failed: {str(adapter_error)}",
                    })
                    continue
                
                # Connection pool'dan alınan adapter zaten bağlı olabilir
                if not adapter.service_instance:
                    # get_connection_status içinde connect çağrılabilir, bu yüzden burada kontrol etmeye gerek yok
                    pass
                
                try:
                    status = adapter.get_connection_status()
                    status["vcenter_id"] = vcenter.id
                    status["vcenter_name"] = vcenter.environment_name or vcenter.hostname
                    status["hostname"] = vcenter.hostname
                    statuses.append(status)
                except Exception as e:
                    logger.error(f"get_connection_status failed for vcenter {vcenter.id}: {e}", exc_info=True)
                    statuses.append({
                        "vcenter_id": vcenter.id,
                        "vcenter_name": vcenter.environment_name or vcenter.hostname,
                        "hostname": vcenter.hostname,
                        "connected": False,
                        "status": "Bağlantı Kesik",
                        "version": None,
                        "error": str(e),
                    })
            except Exception as e:
                # Beklenmeyen hata - bu vCenter'ı atla, diğerlerine devam et
                logger.error(f"Unexpected error processing vcenter {vcenter.id} in get_connection_statuses: {e}", exc_info=True)
                statuses.append({
                    "vcenter_id": vcenter.id,
                    "vcenter_name": vcenter.environment_name or vcenter.hostname,
                    "hostname": vcenter.hostname,
                    "connected": False,
                    "status": "Bağlantı Kesik",
                    "version": None,
                    "error": f"Unexpected error: {str(e)}",
                })
            # Connection pool bağlantıyı yönetir, disconnect etme
        
        return statuses
    
    def get_all_alarms(self) -> List[dict]:
        """Tüm vCenter'lar için alarm sayılarını getir"""
        alarms = []
        vcenters = self.get_all_vcenters()
        
        for vcenter in vcenters:
            if not self._vcenter_still_exists(vcenter.id):
                continue  # döngü sürerken silindi (stale liste)
            adapter = self.get_adapter(vcenter, use_cache=True)
            # Connection pool'dan alınan adapter zaten bağlı olabilir
            if not adapter.service_instance:
                if not adapter.connect():
                    alarms.append({
                        "vcenter_id": vcenter.id,
                        "vcenter_name": vcenter.environment_name or vcenter.hostname,
                        "critical": 0,
                        "warning": 0,
                        "info": 0,
                    })
                    continue
            try:
                alarm_counts = adapter.get_alarms()
                alarm_counts["vcenter_id"] = vcenter.id
                alarm_counts["vcenter_name"] = vcenter.environment_name or vcenter.hostname
                alarms.append(alarm_counts)
            except Exception as e:
                logger.error(f"get_alarms failed for vcenter {vcenter.id}: {e}")
                alarms.append({
                    "vcenter_id": vcenter.id,
                    "vcenter_name": vcenter.environment_name or vcenter.hostname,
                    "critical": 0,
                    "warning": 0,
                    "info": 0,
                })
            # Connection pool bağlantıyı yönetir, disconnect etme
        
        return alarms
    
    def get_vm_performance_metrics(self, hours: int = 1, limit: int = 10) -> List[dict]:
        """Tüm vCenter'lar için son N saat içinde en çok kaynak kullanan VM'leri getir"""
        all_metrics = []
        vcenters = self.get_all_vcenters()
        
        for vcenter in vcenters:
            if not self._vcenter_still_exists(vcenter.id):
                continue  # döngü sürerken silindi (stale liste)
            adapter = self.get_adapter(vcenter, use_cache=True)
            # Connection pool'dan alınan adapter zaten bağlı olabilir
            if not adapter.service_instance:
                if not adapter.connect():
                    continue
            try:
                metrics = adapter.get_vm_performance_metrics(hours=hours, limit=limit * 2)
                for metric in metrics:
                    metric["vcenter_id"] = vcenter.id
                    metric["vcenter_name"] = vcenter.environment_name or vcenter.hostname
                all_metrics.extend(metrics)
            except Exception as e:
                logger.error(f"get_vm_performance_metrics failed for vcenter {vcenter.id}: {e}")
            # Connection pool bağlantıyı yönetir, disconnect etme
        
        # En yüksek kullanıma göre sırala
        all_metrics.sort(key=lambda x: x.get("max_usage_percent", 0), reverse=True)
        
        return all_metrics[:limit]
    
    def get_critical_alarms(self, limit: int = 5) -> List[dict]:
        """Tüm vCenter'lar için en kritik alarm'ları getir"""
        all_alarms = []
        vcenters = self.get_all_vcenters()
        
        for vcenter in vcenters:
            if not self._vcenter_still_exists(vcenter.id):
                continue  # döngü sürerken silindi (stale liste)
            adapter = self.get_adapter(vcenter, use_cache=True)
            # Connection pool'dan alınan adapter zaten bağlı olabilir
            if not adapter.service_instance:
                if not adapter.connect():
                    continue
            try:
                alarms = adapter.get_critical_alarms(limit=limit * 2)  # Her vCenter'dan daha fazla al, sonra toplam limit uygula
                for alarm in alarms:
                    alarm["vcenter_id"] = vcenter.id
                    alarm["vcenter_name"] = vcenter.environment_name or vcenter.hostname
                all_alarms.extend(alarms)
            except Exception as e:
                logger.error(f"get_critical_alarms failed for vcenter {vcenter.id}: {e}")
            # Connection pool bağlantıyı yönetir, disconnect etme
        
        # Tüm alarm'ları severity'ye göre sırala
        def sort_key(alarm):
            severity_order = {"critical": 0, "warning": 1}
            return (severity_order.get(alarm.get("severity", "warning"), 99), alarm.get("time", ""))
        
        all_alarms.sort(key=sort_key)
        
        # Toplam limit'e göre döndür
        return all_alarms[:limit]

    def get_vcenter_alarm_details(self, vcenter_id: int, include_info: bool = True) -> List[dict]:
        """
        Belirli bir vCenter için alarm detaylarını getir.
        Şu an için yalnızca critical ve warning alarm'lar adapter'dan geldiği için,
        info seviyesini ayrı endpoint'ten desteklemek gerekebilir.
        """
        vcenter = self.get_vcenter_by_id(vcenter_id)
        if not vcenter:
            raise ValueError("vCenter bulunamadı")

        adapter = self.get_adapter(vcenter, use_cache=True)
        # Connection pool'dan alınan adapter zaten bağlı olabilir
        if not adapter.service_instance:
            if not adapter.connect():
                return []
        try:
            # Adapter şu an sadece critical ve warning döndürüyor
            alarms = adapter.get_critical_alarms(limit=500)
            for alarm in alarms:
                alarm["vcenter_id"] = vcenter.id
                alarm["vcenter_name"] = vcenter.environment_name or vcenter.hostname
            return alarms
        # Connection pool bağlantıyı yönetir, disconnect etme
        except Exception as e:
            logger.error(f"get_vcenter_alarm_details failed for vcenter {vcenter_id}: {e}")
            return []

