from sqlalchemy.orm import Session, joinedload
from typing import List, Optional, Dict, Tuple
from app.models.vm import VM
from app.models.vm import PowerState
from app.models.user import User, UserRole
from app.models.user_host_target import UserHostTarget
from app.models.user_host_target_exclusion import UserHostTargetExclusion
from app.models.local_group import LocalGroup
from app.models.host_target import LocalGroupHostTarget
from app.models.ad_user import ADUser
from app.repositories.vm_repository import VMRepository
from app.repositories.vcenter_repository import VCenterRepository
from app.services.vcenter_service import VCenterService
from app.adapters.vcenter.base import VMInfo
from app.core.logging import get_logger
from app.repositories.ad_repository import ADUserRepository
from app.services.host_target_service import HostTargetService
from app.services.cache_service import get_json_cache, set_json_cache
from app.services.email_service import EmailService
from datetime import datetime, timedelta

logger = get_logger(__name__)


class VMService:
    def __init__(self, db: Session):
        self.db = db
        self.vm_repo = VMRepository(db)
        self.vcenter_repo = VCenterRepository(db)
        self.vcenter_service = VCenterService(db)
        self.host_target_service = HostTargetService(db)
    
    def _resolve_host_target_names(self, user: Optional[User]) -> Tuple[Optional[List[str]], bool]:
        """RBAC filtrelemesi için host target setini döndürür."""
        from app.models.user import UserType

        if user and user.role == UserRole.ADMIN:
            return None, True

        host_target_names: Optional[List[str]] = None

        if user and user.user_type == UserType.LOCAL:
            local_user = (
                self.db.query(User)
                .options(
                    joinedload(User.host_targets).joinedload(UserHostTarget.host_target),
                    joinedload(User.host_target_exclusions).joinedload(
                        UserHostTargetExclusion.host_target
                    ),
                    joinedload(User.local_groups)
                    .joinedload(LocalGroup.host_targets)
                    .joinedload(LocalGroupHostTarget.host_target),
                )
                .filter(User.id == user.id)
                .first()
            )
            if local_user:
                effective_targets = self.host_target_service.get_effective_host_targets_for_local_user(
                    local_user
                )

                if not effective_targets:
                    return [], False

                host_target_names = list(effective_targets)

        elif user and user.id and user.id > 1000000:
            ad_user_repo = ADUserRepository(self.db)
            ad_user: Optional[ADUser] = ad_user_repo.get_by_username(user.username)
            if ad_user:
                effective_targets = self.host_target_service.get_effective_host_targets_for_ad_user(ad_user)

                if not effective_targets:
                    return [], False

                host_target_names = list(effective_targets)

        return host_target_names, False

    def get_all_vms(self, user: Optional[User] = None) -> List[VM]:
        """RBAC filtreli VM listesi."""
        host_target_names, include_untagged_for_admin = self._resolve_host_target_names(user)
        if include_untagged_for_admin:
            return self.vm_repo.get_all_admin_including_untagged()

        return self.vm_repo.get_all_for_rbac(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
        )

    def get_monitoring_vcenters(self, user: Optional[User] = None) -> List[Dict]:
        """Monitoring için RBAC kapsamındaki vCenter listesi."""
        host_target_names, include_untagged_for_admin = self._resolve_host_target_names(user)
        return self.vm_repo.get_monitoring_vcenters_for_rbac(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
        )

    def get_monitoring_vms_paginated(
        self,
        user: Optional[User],
        page: int,
        page_size: int,
        vcenter_ids: Optional[List[int]] = None,
        power_state: Optional[PowerState] = None,
        vm_names: Optional[List[str]] = None,
        query_text: Optional[str] = None,
    ) -> Tuple[List[VM], int]:
        """Monitoring VM listesi için hedefli/sayfalı RBAC sorgusu."""
        host_target_names, include_untagged_for_admin = self._resolve_host_target_names(user)
        return self.vm_repo.get_monitoring_vms_paginated_for_rbac(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
            page=page,
            page_size=page_size,
            vcenter_ids=vcenter_ids,
            power_state=power_state,
            vm_names=vm_names,
            query_text=query_text,
        )

    def get_authorized_vm_by_name_for_monitoring(
        self,
        user: Optional[User],
        vm_name: str,
        vcenter_id: Optional[int] = None,
    ) -> Optional[VM]:
        """Monitoring için tek VM adı üzerinden RBAC kontrollü VM getir."""
        host_target_names, include_untagged_for_admin = self._resolve_host_target_names(user)
        return self.vm_repo.get_authorized_vm_by_name_for_monitoring(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
            vm_name=vm_name,
            vcenter_id=vcenter_id,
        )

    def get_authorized_vms_by_names_for_monitoring(
        self,
        user: Optional[User],
        vm_names: List[str],
    ) -> List[VM]:
        """Monitoring batch istekleri için hedefli RBAC VM listesi."""
        host_target_names, include_untagged_for_admin = self._resolve_host_target_names(user)
        return self.vm_repo.get_authorized_vms_by_names_for_monitoring(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
            vm_names=vm_names,
        )

    def get_monitoring_vcenter_label_candidates(
        self,
        user: Optional[User],
        vcenter_ids: List[int],
    ) -> List[str]:
        """Monitoring host filtreleri için vCenter label adaylarını döndür."""
        host_target_names, include_untagged_for_admin = self._resolve_host_target_names(user)
        return self.vm_repo.get_monitoring_vcenter_label_candidates_for_rbac(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
            vcenter_ids=vcenter_ids,
        )

    def get_monitoring_host_names_for_vcenters(
        self,
        user: Optional[User],
        vcenter_ids: List[int],
        cap: int,
    ) -> List[str]:
        """Monitoring filtreleri için vCenter bazlı host_name listesi."""
        host_target_names, include_untagged_for_admin = self._resolve_host_target_names(user)
        return self.vm_repo.get_monitoring_host_names_for_vcenters_for_rbac(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
            vcenter_ids=vcenter_ids,
            cap=cap,
        )

    def get_vms_paginated(
        self,
        user: Optional[User],
        page: int,
        page_size: int,
        sort_field: str,
        sort_order: str,
        search_term: Optional[str],
        search_type: Optional[str],
        show_all: bool,
    ) -> Tuple[List[VM], int, Dict[str, int]]:
        host_target_names, include_untagged_for_admin = self._resolve_host_target_names(user)
        return self.vm_repo.get_paginated_for_rbac(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
            page=page,
            page_size=page_size,
            sort_field=sort_field,
            sort_order=sort_order,
            search_term=search_term,
            search_type=search_type,
            show_all=show_all,
        )

    def get_vms_paginated_keyset(
        self,
        user: Optional[User],
        page_size: int,
        sort_field: str,
        sort_order: str,
        search_term: Optional[str],
        search_type: Optional[str],
        show_all: bool,
        cursor_payload: Optional[dict],
    ):
        host_target_names, include_untagged_for_admin = self._resolve_host_target_names(user)
        return self.vm_repo.get_paginated_keyset_for_rbac(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
            page_size=page_size,
            sort_field=sort_field,
            sort_order=sort_order,
            search_term=search_term,
            search_type=search_type,
            show_all=show_all,
            cursor_payload=cursor_payload,
        )

    def get_vms_for_export(
        self,
        user: Optional[User],
        sort_field: str,
        sort_order: str,
        search_term: Optional[str],
        search_type: Optional[str],
        show_all: bool,
    ) -> List[VM]:
        """VM listesi ile aynı RBAC/filtre/sıralama; sayfalama yok (CSV/PDF vb. export)."""
        host_target_names, include_untagged_for_admin = self._resolve_host_target_names(user)
        return self.vm_repo.get_all_for_rbac_export(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
            show_all=show_all,
            search_term=search_term,
            search_type=search_type,
            sort_field=sort_field,
            sort_order=sort_order,
        )

    def get_vm_by_id(self, vm_id: int, user: Optional[User] = None) -> Optional[VM]:
        """ID'ye göre VM getir (RBAC kontrolü ile)"""
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return None
        
        # RBAC kontrolü
        if user and user.role.value == "customer":
            if user.customer_id:
                # Customer tag kontrolü
                tags = vm.tags or []
                has_access = any(
                    tag.get("customer_id") == user.customer_id for tag in tags
                )
                if not has_access:
                    return None
        
        return vm
    
    def sync_vms_from_vcenter(self, vcenter_id: int) -> int:
        """vCenter'dan VM'leri senkronize et (Optimize edilmiş batch işlemler ile)"""
        import time
        start_time = time.time()
        
        vcenter = self.vcenter_repo.get_by_id(vcenter_id)
        if not vcenter:
            return 0
        
        adapter = self.vcenter_service.get_adapter(vcenter)
        connect_start = time.time()
        if not adapter.connect():
            logger.error("vcenter_sync_failed", vcenter_id=vcenter_id, reason="connection_failed")
            return 0
        logger.info(f"⏱️ vCenter connect: {time.time() - connect_start:.2f}s")
        
        try:
            # vCenter hostname zaten database'de var, frontend direkt hostname'i gösterecek
            # vcenter_name field'ına güncelleme yapmaya gerek yok
            
            get_vms_start = time.time()
            vm_infos = adapter.get_all_vms()
            logger.info(f"⏱️ get_all_vms: {time.time() - get_vms_start:.2f}s ({len(vm_infos)} VMs)")
            if not vm_infos:
                return 0
            
            # VM listesini hazırla (batch işlem için) - ISO bilgileri PropertyCollector'dan geliyor
            prepare_start = time.time()
            vm_list = []
            for vm_info in vm_infos:
                vm = VM(
                    vcenter_id=vcenter_id,
                    vm_id=vm_info.vm_id,
                    name=vm_info.name,
                    ip_address=vm_info.ip_address,
                    power_state=PowerState(vm_info.power_state),
                    cpu_count=vm_info.cpu_count,
                    memory_mb=vm_info.memory_mb,
                    os_version=vm_info.os_version,
                    tags=vm_info.tags,
                    vm_metadata=vm_info.metadata,
                    # ISO mount bilgileri PropertyCollector'dan parse edildi
                    iso_mounted=vm_info.iso_mounted if vm_info.iso_mounted is not None else False,
                    iso_mounted_path=vm_info.iso_mounted_path,
                    iso_mounted_last_check=datetime.utcnow(),  # Her zaman set edilir (sync zamanı)
                )
                vm_list.append(vm)
            logger.info(f"⏱️ VM list prepare: {time.time() - prepare_start:.2f}s")
            
            # Batch create/update - Tek seferde tüm VM'leri işle (ISO bilgileri dahil)
            batch_start = time.time()
            count = self.vm_repo.batch_create_or_update(vm_list)
            logger.info(f"⏱️ batch_create_or_update: {time.time() - batch_start:.2f}s ({count} VMs)")
            
            # ISO mount check loop'u kaldırıldı - ISO bilgileri PropertyCollector'dan geliyor
            # Bu optimizasyon sayesinde 128 VM için ~8-10 saniye tasarruf ediliyor
            
            # HostTarget tablolarını VMware tag'lerinden güncelle
            try:
                self.host_target_service.sync_host_targets_from_vms(vm_list)
            except Exception as e:
                logger.warning(f"Failed to sync host targets from VMs: {e}")
            
            logger.info(f"⏱️ TOTAL sync_vms_from_vcenter: {time.time() - start_time:.2f}s")
            
            # Orphan cleanup: vCenter'da olmayan VM'leri DB'den kaldır
            # Not: VM dosyaları datastore'da olsa bile, eğer inventory'de yoksa
            # (CreateContainerView ile bulunamazsa) bu VM'ler sync edilmeyecek
            # ve DB'den silinmesi gerekir. Bu durum, VM silindiğinde ama dosyalar
            # datastore'da kaldığında oluşur.
            vm_ids_from_vcenter = [vm.vm_id for vm in vm_list]
            
            # Silinmeden önce orphan VM'leri logla
            existing_vms_before_cleanup = self.vm_repo.get_all_by_vcenter_id(vcenter_id)
            orphan_vms_before = [vm for vm in existing_vms_before_cleanup if vm.vm_id not in vm_ids_from_vcenter]
            
            deleted_count = self.vm_repo.delete_by_vcenter_id(vcenter_id, vm_ids_from_vcenter)
            
            if deleted_count > 0:
                orphan_names = [vm.name for vm in orphan_vms_before]
                logger.info(
                    "orphan_vms_removed",
                    vcenter_id=vcenter_id,
                    deleted_count=deleted_count,
                    orphan_names=orphan_names[:10],  # İlk 10'unu göster
                    message=f"VM'ler vCenter inventory'de bulunamadığı için DB'den silindi. "
                           f"Bu VM'ler muhtemelen silinmiş ama dosyaları datastore'da kalmış. "
                           f"Not: VM adı ile hostname farklı olabilir, bu normal bir durumdur."
                )
            
            logger.info("vcenter_sync_completed", vcenter_id=vcenter_id, vm_count=count, deleted_orphans=deleted_count)
            return count
        except Exception as e:
            logger.error("vcenter_sync_error", vcenter_id=vcenter_id, error=str(e))
            self.db.rollback()
            raise
        finally:
            adapter.disconnect()
    
    def power_on_vm(self, vm_id: int, user: Optional[User] = None) -> bool:
        """VM'yi aç"""
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return False
        
        # Önceki power state'i sakla
        previous_state = vm.power_state.value if vm.power_state else "unknown"
        
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return False
        
        try:
            # _wait_for_task ile task tamamlanana kadar bekleniyor
            result = adapter.power_on_vm(vm.vm_id)
            if result:
                # Power işleminden sonra VM bilgilerini vCenter'dan refresh et
                # IP adresi ve diğer bilgiler güncellenebilir
                # Task tamamlandı, VM bilgilerini güncelle
                self.refresh_single_vm_from_vcenter(vm_id, adapter=adapter)
                
                # E-posta bildirimi gönder
                try:
                    email_service = EmailService(self.db)
                    # Kullanıcı bilgilerini context'e ekle
                    user_context = {}
                    if user:
                        user_context = {
                            "username": user.username,
                            "user_type": user.user_type.value if user.user_type else "Unknown",
                            "user_role": user.role.value if user.role else "Unknown"
                        }
                    else:
                        user_context = {
                            "username": "System",
                            "user_type": "System",
                            "user_role": "System"
                        }
                    
                    email_service.send_notification_email(
                        notification_type="vm_power_state",
                        context={
                            "vm_id": vm.id,
                            "vm_name": vm.name,
                            "previous_state": previous_state,
                            "current_state": "poweredOn",
                            "action": "power_on",
                            "changed_at": datetime.utcnow().isoformat(),
                            "vcenter_name": vm.vcenter.vcenter_name if vm.vcenter else None,
                            **user_context
                        }
                    )
                except Exception as e:
                    logger.error(f"Failed to send VM power state email notification: {e}", exc_info=True)
            return result
        finally:
            adapter.disconnect()
    
    def power_off_vm(self, vm_id: int, user: Optional[User] = None) -> bool:
        """VM'yi kapat"""
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return False
        
        # Önceki power state'i sakla
        previous_state = vm.power_state.value if vm.power_state else "unknown"
        
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return False
        
        try:
            # _wait_for_task ile task tamamlanana kadar bekleniyor
            result = adapter.power_off_vm(vm.vm_id)
            if result:
                # Power işleminden sonra VM bilgilerini vCenter'dan refresh et
                # IP adresi kaldırılabilir (VM kapalıyken IP yok)
                # Task tamamlandı, VM bilgilerini güncelle
                self.refresh_single_vm_from_vcenter(vm_id, adapter=adapter)
                
                # E-posta bildirimi gönder
                try:
                    email_service = EmailService(self.db)
                    # Kullanıcı bilgilerini context'e ekle
                    user_context = {}
                    if user:
                        user_context = {
                            "username": user.username,
                            "user_type": user.user_type.value if user.user_type else "Unknown",
                            "user_role": user.role.value if user.role else "Unknown"
                        }
                    else:
                        user_context = {
                            "username": "System",
                            "user_type": "System",
                            "user_role": "System"
                        }
                    
                    email_service.send_notification_email(
                        notification_type="vm_power_state",
                        context={
                            "vm_id": vm.id,
                            "vm_name": vm.name,
                            "previous_state": previous_state,
                            "current_state": "poweredOff",
                            "action": "power_off",
                            "changed_at": datetime.utcnow().isoformat(),
                            "vcenter_name": vm.vcenter.vcenter_name if vm.vcenter else None,
                            **user_context
                        }
                    )
                except Exception as e:
                    logger.error(f"Failed to send VM power state email notification: {e}", exc_info=True)
            return result
        finally:
            adapter.disconnect()
    
    def reboot_vm(self, vm_id: int, user: Optional[User] = None) -> bool:
        """VM'yi yeniden başlat"""
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return False
        
        # Önceki power state'i sakla
        previous_state = vm.power_state.value if vm.power_state else "unknown"
        
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return False
        
        try:
            # _wait_for_task ile task tamamlanana kadar bekleniyor
            # Not: RebootGuest() için task yok, ama ResetVM_Task() için var
            result = adapter.reboot_vm(vm.vm_id)
            if result:
                # Reboot sonrası IP adresi gibi bilgiler değişebilir, refresh et
                # Task tamamlandı (veya RebootGuest başarılı), VM bilgilerini güncelle
                self.refresh_single_vm_from_vcenter(vm_id, adapter=adapter)
                
                # E-posta bildirimi gönder
                try:
                    email_service = EmailService(self.db)
                    # Kullanıcı bilgilerini context'e ekle
                    user_context = {}
                    if user:
                        user_context = {
                            "username": user.username,
                            "user_type": user.user_type.value if user.user_type else "Unknown",
                            "user_role": user.role.value if user.role else "Unknown"
                        }
                    else:
                        user_context = {
                            "username": "System",
                            "user_type": "System",
                            "user_role": "System"
                        }
                    
                    email_service.send_notification_email(
                        notification_type="vm_power_state",
                        context={
                            "vm_id": vm.id,
                            "vm_name": vm.name,
                            "previous_state": previous_state,
                            "current_state": "poweredOn",  # Reboot sonrası genelde poweredOn
                            "action": "reboot",
                            "changed_at": datetime.utcnow().isoformat(),
                            "vcenter_name": vm.vcenter.vcenter_name if vm.vcenter else None,
                            **user_context
                        }
                    )
                except Exception as e:
                    logger.error(f"Failed to send VM power state email notification: {e}", exc_info=True)
            return result
        finally:
            adapter.disconnect()
    
    def suspend_vm(self, vm_id: int) -> bool:
        """VM'yi suspend et"""
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return False
        
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return False
        
        try:
            result = adapter.suspend_vm(vm.vm_id)
            if result:
                self.refresh_single_vm_from_vcenter(vm_id, adapter=adapter)
            return result
        finally:
            adapter.disconnect()
    
    def shutdown_guest_vm(self, vm_id: int) -> bool:
        """Guest OS'i graceful shutdown yap"""
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return False
        
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return False
        
        try:
            result = adapter.shutdown_guest_vm(vm.vm_id)
            if result:
                # Guest shutdown asenkron bir işlem, power state değişikliği frontend'de polling ile takip edilecek
                # İlk refresh'i hemen yap (işlem başladı)
                import time
                time.sleep(2)  # Kısa bir bekleme
                self.refresh_single_vm_from_vcenter(vm_id, adapter=adapter)
            return result
        finally:
            adapter.disconnect()
    
    def reset_vm(self, vm_id: int) -> bool:
        """VM'yi hard reset yap"""
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return False
        
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return False
        
        try:
            result = adapter.reset_vm(vm.vm_id)
            if result:
                self.refresh_single_vm_from_vcenter(vm_id, adapter=adapter)
            return result
        finally:
            adapter.disconnect()
    
    def restart_guest_vm(self, vm_id: int) -> bool:
        """Guest OS'i graceful restart yap"""
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return False
        
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return False
        
        try:
            result = adapter.restart_guest_vm(vm.vm_id)
            if result:
                # Guest restart asenkron bir işlem, power state değişikliği frontend'de polling ile takip edilecek
                # İlk refresh'i hemen yap (işlem başladı)
                import time
                time.sleep(2)  # Kısa bir bekleme
                self.refresh_single_vm_from_vcenter(vm_id, adapter=adapter)
            return result
        finally:
            adapter.disconnect()
    
    def create_snapshot(self, vm_id: int, snapshot_name: str, description: str = "", include_memory: bool = False, task_id: Optional[str] = None) -> Optional[str]:
        """Snapshot oluştur
        
        Args:
            vm_id: VM ID
            snapshot_name: Snapshot adı
            description: Snapshot açıklaması
            include_memory: Memory dahil edilsin mi
            task_id: Celery task ID (progress tracking için, optional)
        """
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return None
        
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return None
        
        try:
            return adapter.create_snapshot(vm.vm_id, snapshot_name, description, include_memory, task_id=task_id)
        finally:
            adapter.disconnect()

    def delete_vm_snapshot(self, vm_id: int, snapshot_moid: str, user: Optional[User] = None) -> bool:
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return False
        if user and user.role != UserRole.ADMIN:
            if not self.get_vm_by_id(vm_id, user=user):
                return False
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return False
        try:
            vm_obj = adapter._get_vm_by_id(vm.vm_id)
            if not vm_obj or not getattr(vm_obj, "snapshot", None):
                return False

            def find_and_delete(nodes):
                for n in nodes:
                    snap = getattr(n, "snapshot", None)
                    if snap and getattr(snap, "_moId", None) == snapshot_moid:
                        task = snap.RemoveSnapshot_Task(removeChildren=False)
                        adapter._wait_for_task(task)
                        return True
                    if getattr(n, "childSnapshotList", None):
                        if find_and_delete(n.childSnapshotList):
                            return True
                return False

            return find_and_delete(vm_obj.snapshot.rootSnapshotList)
        except Exception as e:
            logger.error(f"delete_vm_snapshot_failed vm_id={vm_id} snap={snapshot_moid} error={e}", exc_info=True)
            return False
        finally:
            adapter.disconnect()
    
    def get_console_ticket(self, vm_id: int) -> Optional[dict]:
        """Console ticket bilgileri - VMRC ve WebMKS desteği (Persistent connection kullanır)"""
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return None
        
        # Persistent connection pool kullan
        from app.services.vcenter_connection_pool import connection_pool
        from app.core.security import decrypt_secret
        
        vcenter = vm.vcenter
        password = decrypt_secret(vcenter.encrypted_password)
        
        adapter = connection_pool.get_connection(
            vcenter_id=vcenter.id,
            hostname=vcenter.hostname,
            port=vcenter.port,
            username=vcenter.username,
            password=password
        )
        
        if not adapter:
            logger.error(f"Failed to get persistent connection for vCenter ID: {vcenter.id}")
            return None
        
        # Connection pool'dan alınan adapter zaten bağlı, disconnect etmeye gerek yok
        try:
            return adapter.get_console_ticket(vm.vm_id)
        except Exception as e:
            logger.error(f"Error getting console ticket: {e}")
            # Hata durumunda connection'ı invalidate et (muhtemelen bağlantı kopmuş)
            connection_pool.invalidate_connection(vcenter.id)
            return None
    
    def mount_iso(self, vm_id: int, datastore_path: str) -> bool:
        """ISO mount - VM kapalıyken daha güvenli ve hızlıdır
        
        NOT: vm.vcenter relationship'i üzerinden doğru vCenter'a bağlanır.
        Çoklu vCenter desteği için her VM kendi vCenter'ına bağlanır.
        """
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return False
        
        # VM açıksa uyarı logla (ama mount işlemini engelleme - kullanıcı karar versin)
        if vm.power_state == PowerState.POWERED_ON:
            logger.warning(
                f"ISO mount işlemi açık VM üzerinde yapılıyor: {vm_id} ({vm.name}). "
                "Bu işlem uzun sürebilir veya sorun çıkarabilir. "
                "VM kapalıyken mount yapmak daha güvenli ve hızlıdır."
            )
        
        # vm.vcenter relationship'i üzerinden doğru vCenter'a bağlan
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return False
        
        try:
            result = adapter.mount_iso(vm.vm_id, datastore_path)
            
            # Başarılı mount sonrası DB'yi güncelle
            if result:
                iso_name = datastore_path.split("/")[-1] if "/" in datastore_path else datastore_path
                vm.iso_mounted = True
                vm.iso_mounted_path = datastore_path
                vm.iso_mounted_last_check = datetime.utcnow()
                self.db.commit()
                logger.info(f"VM {vm_id} için ISO mount durumu DB'ye kaydedildi: {datastore_path}")
            
            return result
        finally:
            adapter.disconnect()
    
    def disconnect_iso(self, vm_id: int) -> bool:
        """ISO disconnect - Guest lock kontrolü ve override ile
        
        NOT: vm.vcenter relationship'i üzerinden doğru vCenter'a bağlanır.
        Çoklu vCenter desteği için her VM kendi vCenter'ına bağlanır.
        """
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return False
        
        # VM açıksa uyarı logla (ama disconnect işlemini engelleme)
        if vm.power_state == PowerState.POWERED_ON:
            logger.warning(
                f"ISO disconnect işlemi açık VM üzerinde yapılıyor: {vm_id} ({vm.name}). "
                "Guest lock durumu kontrol edilecek ve override edilecek."
            )
        
        # vm.vcenter relationship'i üzerinden doğru vCenter'a bağlan
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return False
        
        try:
            result = adapter.disconnect_iso(vm.vm_id)
            
            # Başarılı disconnect sonrası DB'yi güncelle
            if result:
                vm.iso_mounted = False
                vm.iso_mounted_path = None
                vm.iso_mounted_last_check = datetime.utcnow()
                self.db.commit()
                logger.info(f"VM {vm_id} için ISO disconnect durumu DB'ye kaydedildi")
            
            return result
        finally:
            adapter.disconnect()
    
    def get_mounted_iso(self, vm_id: int) -> Optional[str]:
        """VM üzerindeki CD/DVD cihazında takılı ISO varsa datastore path'ini döndür"""
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return None
        
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return None
        
        try:
            return adapter.get_mounted_iso(vm.vm_id)
        finally:
            adapter.disconnect()
    
    def get_datastores(self, vm_id: int) -> List[dict]:
        """VM'nin vCenter'ındaki datastore'ları getir"""
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return []
        
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return []
        
        try:
            return adapter.get_datastores()
        finally:
            adapter.disconnect()
    
    def refresh_single_vm_from_vcenter(self, vm_id: int, adapter=None) -> bool:
        """Tek bir VM'yi vCenter'dan güncelle (hızlı güncelleme)
        
        Args:
            vm_id: VM ID
            adapter: Opsiyonel adapter (eğer verilirse kullanılır, yoksa yeni bağlantı oluşturulur)
        """
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            logger.warning(f"VM not found for refresh: {vm_id}")
            return False
        
        should_disconnect = False
        if adapter is None:
            adapter = self.vcenter_service.get_adapter(vm.vcenter)
            if not adapter.connect():
                logger.error(f"Failed to connect to vCenter for VM refresh: {vm_id}")
                return False
            should_disconnect = True
        
        try:
            vm_info = adapter.get_vm_by_id(vm.vm_id)
            if not vm_info:
                logger.warning(f"VM not found in vCenter: {vm.vm_id}")
                return False
            
            # VM bilgilerini güncelle
            vm.name = vm_info.name
            # IP adresini şifrele (repository'de yapılacak, burada sadece atama)
            vm.ip_address = vm_info.ip_address
            vm.power_state = PowerState(vm_info.power_state)
            vm.cpu_count = vm_info.cpu_count
            vm.memory_mb = vm_info.memory_mb
            # OS version: Eğer yeni bilgi None ise mevcut değeri koru (guest tools henüz hazır olmayabilir)
            if vm_info.os_version:
                vm.os_version = vm_info.os_version
            # Eğer os_version None ise mevcut değeri koru (değiştirme)
            vm.tags = vm_info.tags
            # vm_metadata merge: Mevcut değerleri koru (disk_total_gb gibi), sadece yeni alanları ekle/güncelle
            if vm_info.metadata:
                if vm.vm_metadata:
                    vm.vm_metadata = {**vm.vm_metadata, **vm_info.metadata}
                else:
                    vm.vm_metadata = vm_info.metadata
            
            # ISO durumunu da güncelle (vm_info'dan geliyor, ekstra API çağrısı yok)
            vm.iso_mounted = vm_info.iso_mounted if vm_info.iso_mounted is not None else False
            vm.iso_mounted_path = vm_info.iso_mounted_path
            vm.iso_mounted_last_check = datetime.utcnow()
            
            # Summary data'yı da güncelle (summary sayfası için)
            try:
                summary_data = adapter.get_vm_summary(vm.vm_id)
                if summary_data:
                    vm.summary_data = summary_data
                    vm.summary_data_generated_at = datetime.utcnow()
                    
                    # Disk size'ı hesapla ve vm_metadata'ya yaz
                    if "hardware" in summary_data and "disks" in summary_data["hardware"]:
                        disks = summary_data["hardware"]["disks"]
                        total_disk_gb = sum(disk.get("capacity_gb", 0) for disk in disks)
                        if total_disk_gb > 0:
                            if not vm.vm_metadata:
                                vm.vm_metadata = {}
                            vm.vm_metadata["disk_total_gb"] = round(total_disk_gb, 2)
                            logger.info(f"VM {vm_id} ({vm.name}): Disk size updated to {total_disk_gb:.2f} GB (from {len(disks)} disks)")
                    
                    logger.info(f"Summary data updated for VM {vm_id} ({vm.name})")
            except Exception as e:
                logger.warning(f"Failed to update summary data for VM {vm_id}: {e}")
                # Summary data güncellenemezse bile devam et
            
            self.vm_repo.update(vm)
            logger.info(f"VM refreshed from vCenter: {vm_id} ({vm.name})")
            return True
        except Exception as e:
            logger.error(f"Error refreshing VM from vCenter: {vm_id}", exc_info=True)
            self.db.rollback()
            return False
        finally:
            if should_disconnect:
                adapter.disconnect()

    def get_vm_snapshots(self, vm_id: int, user: Optional[User] = None) -> List[dict]:
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return []
        if user and user.role != UserRole.ADMIN:
            if not self.get_vm_by_id(vm_id, user=user):
                return []
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return []
        try:
            summary = adapter.get_vm_summary(vm.vm_id)
            return summary.get("snapshots", {}).get("items", []) if summary else []
        finally:
            adapter.disconnect()

    def delete_vm_snapshot(self, vm_id: int, snapshot_moid: str, user: Optional[User] = None) -> bool:
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return False
        if user and user.role != UserRole.ADMIN:
            if not self.get_vm_by_id(vm_id, user=user):
                return False
        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            return False
        try:
            vm_obj = adapter._get_vm_by_id(vm.vm_id)
            if not vm_obj or not getattr(vm_obj, "snapshot", None):
                return False

            def find_and_delete(nodes):
                for n in nodes:
                    snap = getattr(n, "snapshot", None)
                    if snap and getattr(snap, "_moId", None) == snapshot_moid:
                        task = snap.RemoveSnapshot_Task(removeChildren=False)
                        adapter._wait_for_task(task)
                        return True
                    if getattr(n, "childSnapshotList", None):
                        if find_and_delete(n.childSnapshotList):
                            return True
                return False

            return find_and_delete(vm_obj.snapshot.rootSnapshotList)
        except Exception as e:
            logger.error(f"delete_vm_snapshot_failed vm_id={vm_id} snap={snapshot_moid} error={e}", exc_info=True)
            return False
        finally:
            adapter.disconnect()

    def get_vm_summary(self, vm_id: int, user: Optional[User] = None) -> Optional[dict]:
        """Tek bir VM için özet bilgileri getir (tek VM odaklı, hafif)"""
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return None

        # RBAC kontrolü
        if user and user.role != UserRole.ADMIN:
            # get_vm_by_id zaten RBAC yapıyor; tekrar kullan
            if not self.get_vm_by_id(vm_id, user=user):
                return None

        adapter = self.vcenter_service.get_adapter(vm.vcenter)
        if not adapter.connect():
            logger.error(f"vm_summary_connect_failed vm_id={vm_id}")
            return None

        try:
            return adapter.get_vm_summary(vm.vm_id)
        except Exception as e:
            logger.error(f"vm_summary_failed vm_id={vm_id} error={e}", exc_info=True)
            return None
        finally:
            adapter.disconnect()

    def get_vm_summary_cached(self, vm_id: int, user: Optional[User] = None, ttl_seconds: int = 600) -> Optional[dict]:
        """DB'den VM summary getir, yoksa vCenter'dan çek ve DB'ye kaydet"""
        vm = self.vm_repo.get_by_id(vm_id)
        if not vm:
            return None

        # RBAC kontrolü
        if user and user.role != UserRole.ADMIN:
            if not self.get_vm_by_id(vm_id, user=user):
                return None

        # DB'den summary data'yı kontrol et
        if vm.summary_data and vm.summary_data_generated_at:
            # Summary data varsa ve çok eski değilse (TTL içinde) DB'den döndür
            age = datetime.utcnow() - vm.summary_data_generated_at.replace(tzinfo=None) if vm.summary_data_generated_at else timedelta(seconds=ttl_seconds + 1)
            if age.total_seconds() < ttl_seconds:
                return {
                    "generated_at": vm.summary_data_generated_at.isoformat() + "Z" if vm.summary_data_generated_at else None,
                    "data": vm.summary_data
                }

        # DB'de yoksa veya eski ise vCenter'dan çek ve DB'ye kaydet
        data = self.get_vm_summary(vm_id, user=user)
        if data:
            vm.summary_data = data
            vm.summary_data_generated_at = datetime.utcnow()
            
            # Disk size'ı hesapla ve vm_metadata'ya yaz
            if "hardware" in data and "disks" in data["hardware"]:
                disks = data["hardware"]["disks"]
                total_disk_gb = sum(disk.get("capacity_gb", 0) for disk in disks)
                if total_disk_gb > 0:
                    if not vm.vm_metadata:
                        vm.vm_metadata = {}
                    vm.vm_metadata["disk_total_gb"] = round(total_disk_gb, 2)
                    logger.info(f"VM {vm_id} ({vm.name}): Disk size updated to {total_disk_gb:.2f} GB (from {len(disks)} disks)")
            
            self.vm_repo.update(vm)
            return {
                "generated_at": vm.summary_data_generated_at.isoformat() + "Z",
                "data": data
            }
        return None

