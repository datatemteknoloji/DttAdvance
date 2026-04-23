from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, or_, Float, case
from typing import List, Optional, Dict, Tuple
import ipaddress
from app.models.vm import VM, PowerState
from app.models.user import User, UserRole
from app.models.vcenter import VCenter
from app.core.security import encrypt_secret
from app.utils.vm_denorm import compute_vm_denormalized


class VMRepository:
    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def _apply_denorm_to_vm(vm: VM) -> None:
        t, d, v = compute_vm_denormalized(vm.tags, vm.vm_metadata)
        vm.tags_search_text = t
        vm.disk_total_gb_cached = d
        vm.vm_tools_version_cached = v
    
    def get_all(self, user: Optional[User] = None) -> List[VM]:
        """Eski API ile uyumluluk için basit get_all.

        NOT: RBAC için yeni get_all_for_rbac metodunu kullanın.
        """
        return self.db.query(VM).all()
    
    def get_by_id(self, vm_id: int) -> Optional[VM]:
        return self.db.query(VM).filter(VM.id == vm_id).first()
    
    def get_by_vmware_id(self, vmware_id: str, vcenter_id: int) -> Optional[VM]:
        """VMware ID ve vCenter ID ile VM getir (composite unique için)"""
        return self.db.query(VM).filter(
            VM.vm_id == vmware_id,
            VM.vcenter_id == vcenter_id
        ).first()
    
    def create_or_update(self, vm: VM) -> VM:
        # IP adresini şifrele
        if vm.ip_address and not vm.encrypted_ip_address:
            vm.encrypted_ip_address = encrypt_secret(vm.ip_address)
            vm.ip_address = None
        
        # vcenter_id ile birlikte kontrol et (composite unique için)
        existing = self.get_by_vmware_id(vm.vm_id, vm.vcenter_id)
        if existing:
            # Update existing
            existing.name = vm.name
            if vm.encrypted_ip_address:
                existing.encrypted_ip_address = vm.encrypted_ip_address
                existing.ip_address = None
            elif vm.ip_address:
                existing.encrypted_ip_address = encrypt_secret(vm.ip_address)
                existing.ip_address = None
            existing.power_state = vm.power_state
            existing.cpu_count = vm.cpu_count
            existing.memory_mb = vm.memory_mb
            existing.os_version = vm.os_version
            existing.tags = vm.tags
            existing.vm_metadata = vm.vm_metadata
            VMRepository._apply_denorm_to_vm(existing)
            self.db.commit()
            self.db.refresh(existing)
            return existing
        else:
            # Create new
            self.db.add(vm)
            VMRepository._apply_denorm_to_vm(vm)
            self.db.commit()
            self.db.refresh(vm)
            return vm
    
    def batch_create_or_update(self, vm_list: List[VM]) -> int:
        """Batch create or update - Çok daha hızlı
        
        NOT: vm_list içindeki tüm VM'ler aynı vcenter_id'ye sahip olmalı
        (sync_vms_from_vcenter metodundan çağrıldığı için bu garanti)
        """
        if not vm_list:
            return 0
        
        # Tüm VM'ler aynı vcenter_id'ye sahip olmalı (sync işlemi vCenter bazlı)
        vcenter_id = vm_list[0].vcenter_id
        
        # Mevcut VM'leri toplu sorgula (vcenter_id ile filtrele - çoklu vCenter desteği için kritik)
        vm_ids = [vm.vm_id for vm in vm_list]
        existing_vms = {
            vm.vm_id: vm 
            for vm in self.db.query(VM).filter(
                VM.vm_id.in_(vm_ids),
                VM.vcenter_id == vcenter_id
            ).all()
        }
        
        vms_to_update = []
        vms_to_create = []
        
        for vm in vm_list:
            # IP adresini şifrele
            if vm.ip_address and not vm.encrypted_ip_address:
                vm.encrypted_ip_address = encrypt_secret(vm.ip_address)
                vm.ip_address = None
            
            if vm.vm_id in existing_vms:
                # Update existing
                existing = existing_vms[vm.vm_id]
                existing.name = vm.name
                if vm.encrypted_ip_address:
                    existing.encrypted_ip_address = vm.encrypted_ip_address
                    existing.ip_address = None
                existing.power_state = vm.power_state
                existing.cpu_count = vm.cpu_count
                existing.memory_mb = vm.memory_mb
                existing.os_version = vm.os_version
                existing.tags = vm.tags
                # vm_metadata merge: Mevcut değerleri koru (disk_total_gb gibi), sadece yeni alanları ekle/güncelle
                if vm.vm_metadata:
                    if existing.vm_metadata:
                        existing.vm_metadata = {**existing.vm_metadata, **vm.vm_metadata}
                    else:
                        existing.vm_metadata = vm.vm_metadata
                VMRepository._apply_denorm_to_vm(existing)
                # ISO mount bilgileri (PropertyCollector'dan geliyor) - her zaman güncelle
                existing.iso_mounted = vm.iso_mounted if hasattr(vm, 'iso_mounted') else False
                existing.iso_mounted_path = vm.iso_mounted_path if hasattr(vm, 'iso_mounted_path') else None
                if hasattr(vm, 'iso_mounted_last_check') and vm.iso_mounted_last_check:
                    existing.iso_mounted_last_check = vm.iso_mounted_last_check
                vms_to_update.append(existing)
            else:
                # Create new
                vms_to_create.append(vm)
        
        # Bulk insert yeni VM'ler
        if vms_to_create:
            insert_rows = []
            for vm in vms_to_create:
                row = {
                    'vcenter_id': vm.vcenter_id,
                    'vm_id': vm.vm_id,
                    'name': vm.name,
                    'encrypted_ip_address': vm.encrypted_ip_address,
                    'power_state': vm.power_state.value if hasattr(vm.power_state, 'value') else vm.power_state,
                    'cpu_count': vm.cpu_count,
                    'memory_mb': vm.memory_mb,
                    'os_version': vm.os_version,
                    'tags': vm.tags,
                    'vm_metadata': vm.vm_metadata,
                    'iso_mounted': getattr(vm, 'iso_mounted', False) if hasattr(vm, 'iso_mounted') and getattr(vm, 'iso_mounted', None) is not None else False,
                    'iso_mounted_path': getattr(vm, 'iso_mounted_path', None),
                    'iso_mounted_last_check': getattr(vm, 'iso_mounted_last_check', None),
                }
                t, d, v = compute_vm_denormalized(vm.tags, vm.vm_metadata)
                row['tags_search_text'] = t
                row['disk_total_gb_cached'] = d
                row['vm_tools_version_cached'] = v
                insert_rows.append(row)
            self.db.bulk_insert_mappings(VM, insert_rows)
        
        # Update'ler zaten session'da, sadece commit yeter
        try:
            self.db.commit()
            return len(vm_list)
        except Exception as e:
            self.db.rollback()
            raise
    
    def update(self, vm: VM) -> VM:
        # IP adresini şifrele (güncellenmişse)
        if vm.ip_address and not vm.encrypted_ip_address:
            vm.encrypted_ip_address = encrypt_secret(vm.ip_address)
            vm.ip_address = None
        VMRepository._apply_denorm_to_vm(vm)
        self.db.commit()
        self.db.refresh(vm)
        return vm
    
    def delete_by_vcenter_id(self, vcenter_id: int, exclude_vm_ids: List[str]) -> int:
        """vCenter'daki VM listesinde olmayan VM'leri sil (orphan cleanup)"""
        query = self.db.query(VM).filter(VM.vcenter_id == vcenter_id)
        
        if exclude_vm_ids:
            query = query.filter(~VM.vm_id.in_(exclude_vm_ids))
        
        deleted_count = query.count()
        query.delete(synchronize_session=False)
        self.db.commit()
        return deleted_count
    
    def get_all_by_vcenter_id(self, vcenter_id: int) -> List[VM]:
        """Belirli bir vCenter'daki tüm VM'leri getir"""
        return self.db.query(VM).filter(VM.vcenter_id == vcenter_id).all()

    def get_all_admin_including_untagged(self) -> List[VM]:
        """Admin kullanıcılar için tüm VM'leri (tagsiz olanlar dahil) döndür."""
        return self.db.query(VM).options(joinedload(VM.vcenter)).all()

    def get_all_for_rbac(
        self,
        host_target_names: Optional[List[str]],
        include_untagged_for_admin: bool = False,
    ) -> List[VM]:
        """RBAC için VM listesi.

        - host_target_names None veya boş ise: sadece tag'i olan/tagsiz ayrımına göre davranır.
        - include_untagged_for_admin True ise: tagsiz VM'ler de dahil edilir (admin senaryosu).
        - Customer / AD kullanıcıları için:
          - Tag'i olmayan VM'ler asla gösterilmez.
          - Tag JSON'unda host_target_names ile eşleşen değer olan VM'ler gösterilir.
        """
        query = self.db.query(VM).options(joinedload(VM.vcenter))

        # Tagsiz VM'ler sadece admin için (service katmanı bu parametreyi kontrol ediyor)
        if not include_untagged_for_admin:
            query = query.filter(VM.tags.isnot(None))

        # RBAC target filtreleri (DB tarafında) - Python tarafı full-scan yerine SQL filter
        if host_target_names:
            target_filters = [VM.tags_search_text.ilike(f"%{target}%") for target in host_target_names]
            query = query.filter(or_(*target_filters))

        return query.all()

    def get_paginated_for_rbac(
        self,
        host_target_names: Optional[List[str]],
        include_untagged_for_admin: bool,
        page: int,
        page_size: int,
        sort_field: str,
        sort_order: str,
        search_term: Optional[str],
        search_type: Optional[str],
        show_all: bool,
    ) -> Tuple[List[VM], int, Dict[str, int]]:
        """RBAC + filter + sort + pagination."""
        base_query = self.db.query(VM)

        if not include_untagged_for_admin:
            base_query = base_query.filter(VM.tags.isnot(None))

        if host_target_names:
            target_filters = [VM.tags_search_text.ilike(f"%{target}%") for target in host_target_names]
            base_query = base_query.filter(or_(*target_filters))

        if not show_all:
            # Indexlenebilir equality filter (idx_vm_vcenter_power_state)
            base_query = base_query.filter(VM.power_state == PowerState.POWERED_ON)

        joined_vcenter = False

        if search_term:
            term = f"%{search_term.lower()}%"
            if search_type == "name":
                base_query = base_query.filter(func.lower(VM.name).like(term))
            elif search_type == "tags":
                base_query = base_query.filter(
                    func.lower(func.coalesce(VM.tags_search_text, "")).like(term)
                )
            elif search_type == "vcenter":
                base_query = base_query.join(VCenter, VM.vcenter_id == VCenter.id).filter(
                    func.lower(func.coalesce(VCenter.environment_name, "")).like(term)
                )
                joined_vcenter = True
            elif search_type == "ip_address":
                base_query = base_query.filter(func.lower(func.coalesce(VM.ip_address, "")).like(term))
            elif search_type == "power_state":
                normalized = (search_term or "").strip().lower()
                if normalized in {"poweredon", "powered_on", "on"}:
                    base_query = base_query.filter(VM.power_state == PowerState.POWERED_ON)
                elif normalized in {"poweredoff", "powered_off", "off"}:
                    base_query = base_query.filter(VM.power_state == PowerState.POWERED_OFF)
                elif normalized in {"suspended", "suspend"}:
                    base_query = base_query.filter(VM.power_state == PowerState.SUSPENDED)
                elif normalized in {"unknown"}:
                    base_query = base_query.filter(VM.power_state == PowerState.UNKNOWN)
                else:
                    # Unknown search literal -> no match
                    base_query = base_query.filter(VM.id == -1)
            elif search_type == "os_version":
                base_query = base_query.filter(func.lower(func.coalesce(VM.os_version, "")).like(term))
            elif search_type == "vm_tools_version":
                base_query = base_query.filter(
                    func.lower(func.coalesce(VM.vm_tools_version_cached, "")).like(term)
                )
            else:
                base_query = base_query.filter(
                    or_(
                        func.lower(VM.name).like(term),
                        func.lower(func.coalesce(VM.ip_address, "")).like(term),
                    )
                )

        # Count/group için ayrı "lean" query: joinedload/order yok
        count_query = base_query.order_by(None)
        total = count_query.count()

        power_counts_raw = (
            count_query.with_entities(VM.power_state, func.count(VM.id))
            .group_by(VM.power_state)
            .all()
        )
        power_counts = {
            "powered_on": 0,
            "powered_off": 0,
            "suspended": 0,
            "unknown": 0,
        }
        for state, count in power_counts_raw:
            key = str(state).lower() if state is not None else "unknown"
            if "poweredon" in key:
                power_counts["powered_on"] = count
            elif "poweredoff" in key:
                power_counts["powered_off"] = count
            elif "suspended" in key:
                power_counts["suspended"] = count
            else:
                power_counts["unknown"] += count

        if sort_field == "vcenter_name":
            if not joined_vcenter:
                base_query = base_query.outerjoin(VCenter, VM.vcenter_id == VCenter.id)
                joined_vcenter = True
            sort_column = func.lower(func.coalesce(VCenter.environment_name, ""))
        elif sort_field == "disk_total_gb":
            sort_column = VM.disk_total_gb_cached
        elif sort_field == "vm_tools_version":
            sort_column = func.lower(func.coalesce(VM.vm_tools_version_cached, ""))
        elif sort_field == "tags":
            sort_column = func.lower(func.coalesce(VM.tags_search_text, ""))
        else:
            sort_map = {
                "name": func.lower(VM.name),
                "power_state": VM.power_state,
                "cpu_count": VM.cpu_count,
                "memory_mb": VM.memory_mb,
                "os_version": func.lower(func.coalesce(VM.os_version, "")),
            }
            sort_column = sort_map.get(sort_field, func.lower(VM.name))

        # IP sort: UI'da görünen gerçek IP'ye göre (decrypt edilmiş değer) global sort uygula.
        # Böylece "-" (boş/çözülemeyen IP) her zaman en altta kalır.
        if sort_field == "ip_address":
            all_items = base_query.options(joinedload(VM.vcenter)).all()

            def _ip_key(vm: VM) -> str:
                raw_ip = (vm.get_ip_address or "").strip() if hasattr(vm, "get_ip_address") else (vm.ip_address or "").strip()
                if not raw_ip:
                    return ""
                try:
                    parsed = ipaddress.ip_address(raw_ip)
                    # Stable sortable key across IPv4/IPv6
                    return f"{parsed.version}:{int(parsed):039d}"
                except ValueError:
                    return raw_ip.lower()

            with_ip = [vm for vm in all_items if _ip_key(vm)]
            without_ip = [vm for vm in all_items if not _ip_key(vm)]

            with_ip.sort(key=lambda vm: (_ip_key(vm), vm.id), reverse=(sort_order == "desc"))
            sorted_items = with_ip + without_ip

            offset = max(0, (page - 1) * page_size)
            items = sorted_items[offset : offset + page_size]
            return items, total, power_counts

        items_query = base_query.options(joinedload(VM.vcenter))
        if sort_order == "desc":
            items_query = items_query.order_by(sort_column.desc().nulls_last(), VM.id.desc())
        else:
            items_query = items_query.order_by(sort_column.asc().nulls_last(), VM.id.asc())

        offset = max(0, (page - 1) * page_size)
        items = items_query.offset(offset).limit(page_size).all()
        return items, total, power_counts

