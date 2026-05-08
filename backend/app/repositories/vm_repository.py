from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, or_, and_, literal, Float, case
from typing import List, Optional, Dict, Tuple, Any
from app.models.vm import VM, PowerState
from app.models.user import User, UserRole
from app.models.vcenter import VCenter
from app.models.dashboard import VCenterSummary
from app.core.security import encrypt_secret
from app.utils.vm_denorm import compute_vm_denormalized, compute_ip_denormalized
from app.utils.vm_list_cursor import cursor_from_last_row


class VMRepository:
    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def _apply_denorm_to_vm(vm: VM) -> None:
        t, d, v = compute_vm_denormalized(vm.tags, vm.vm_metadata)
        vm.tags_search_text = t
        vm.disk_total_gb_cached = d
        vm.vm_tools_version_cached = v

    @staticmethod
    def _apply_ip_denorm_from_plain(vm: VM, plain_ip: Optional[str]) -> None:
        s, k = compute_ip_denormalized(plain_ip)
        vm.ip_search_text = s
        vm.ip_sort_key = k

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
        ip_s: Optional[str] = None
        ip_k: Optional[str] = None
        had_plain_encrypt = False
        if vm.ip_address and not vm.encrypted_ip_address:
            ip_s, ip_k = compute_ip_denormalized(vm.ip_address)
            vm.encrypted_ip_address = encrypt_secret(vm.ip_address)
            vm.ip_address = None
            had_plain_encrypt = True

        # vcenter_id ile birlikte kontrol et (composite unique için)
        existing = self.get_by_vmware_id(vm.vm_id, vm.vcenter_id)
        if existing:
            # Update existing
            existing.name = vm.name
            if vm.encrypted_ip_address:
                existing.encrypted_ip_address = vm.encrypted_ip_address
                existing.ip_address = None
                if had_plain_encrypt:
                    existing.ip_search_text = ip_s
                    existing.ip_sort_key = ip_k
            elif vm.ip_address:
                ip_s2, ip_k2 = compute_ip_denormalized(vm.ip_address)
                existing.encrypted_ip_address = encrypt_secret(vm.ip_address)
                existing.ip_address = None
                existing.ip_search_text = ip_s2
                existing.ip_sort_key = ip_k2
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
            vm.ip_search_text = ip_s
            vm.ip_sort_key = ip_k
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
            encrypt_happened = bool(vm.ip_address and not vm.encrypted_ip_address)
            ip_s: Optional[str] = None
            ip_k: Optional[str] = None
            if encrypt_happened:
                ip_s, ip_k = compute_ip_denormalized(vm.ip_address)
                vm.encrypted_ip_address = encrypt_secret(vm.ip_address)
                vm.ip_address = None

            if vm.vm_id in existing_vms:
                # Update existing
                existing = existing_vms[vm.vm_id]
                existing.name = vm.name
                if vm.encrypted_ip_address:
                    existing.encrypted_ip_address = vm.encrypted_ip_address
                    existing.ip_address = None
                    if encrypt_happened:
                        existing.ip_search_text = ip_s
                        existing.ip_sort_key = ip_k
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
                # Create new (ip denorm from this sync iteration)
                vm.ip_search_text = ip_s
                vm.ip_sort_key = ip_k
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
                row['ip_search_text'] = vm.ip_search_text
                row['ip_sort_key'] = vm.ip_sort_key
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
            VMRepository._apply_ip_denorm_from_plain(vm, vm.ip_address)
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

        - host_target_names None ise: host target filtresi uygulanmaz (admin senaryosu).
        - host_target_names boş liste ([]) ise: kullanıcının hiç host target ataması yok,
          hiçbir VM döndürülmez.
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
        # None: filtre yok (admin). [] ise kullanıcının ataması yok → hiç VM yok.
        if host_target_names is not None:
            if host_target_names:
                target_filters = [VM.tags_search_text.ilike(f"%{target}%") for target in host_target_names]
                query = query.filter(or_(*target_filters))
            else:
                query = query.filter(literal(False))

        return query.all()

    def _rbac_vm_list_base_query(
        self,
        host_target_names: Optional[List[str]],
        include_untagged_for_admin: bool,
        show_all: bool,
        search_term: Optional[str],
        search_type: Optional[str],
    ) -> Tuple[Any, bool]:
        """RBAC + show_all + search filters (VM list / export ortak)."""
        base_query = self.db.query(VM)

        if not include_untagged_for_admin:
            base_query = base_query.filter(VM.tags.isnot(None))

        # None: filtre yok (admin). [] ise kullanıcının ataması yok → hiç VM yok.
        if host_target_names is not None:
            if host_target_names:
                target_filters = [VM.tags_search_text.ilike(f"%{target}%") for target in host_target_names]
                base_query = base_query.filter(or_(*target_filters))
            else:
                base_query = base_query.filter(literal(False))

        if not show_all:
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
                denorm = func.lower(func.coalesce(VM.ip_search_text, "")).like(term)
                legacy = func.lower(func.coalesce(VM.ip_address, "")).like(term)
                base_query = base_query.filter(or_(denorm, legacy))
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
                    base_query = base_query.filter(VM.id == -1)
            elif search_type == "os_version":
                base_query = base_query.filter(func.lower(func.coalesce(VM.os_version, "")).like(term))
            elif search_type == "vm_tools_version":
                base_query = base_query.filter(
                    func.lower(func.coalesce(VM.vm_tools_version_cached, "")).like(term)
                )
            else:
                # name_or_ip (default) and unknown search_type
                base_query = base_query.filter(
                    or_(
                        func.lower(VM.name).like(term),
                        func.lower(func.coalesce(VM.ip_search_text, "")).like(term),
                        func.lower(func.coalesce(VM.ip_address, "")).like(term),
                    )
                )

        return base_query, joined_vcenter

    def _rbac_vm_list_ordered_slice(
        self,
        base_query: Any,
        joined_vcenter: bool,
        sort_field: str,
        sort_order: str,
        page: Optional[int],
        page_size: Optional[int],
    ) -> List[VM]:
        """Aynı sıralama kuralları; page/page_size None ise tüm eşleşen satırlar (export)."""
        sf = sort_field or "name"
        so = sort_order or "asc"

        if sf == "vcenter_name":
            if not joined_vcenter:
                base_query = base_query.outerjoin(VCenter, VM.vcenter_id == VCenter.id)
            sort_column = func.lower(func.coalesce(VCenter.environment_name, ""))
        elif sf == "disk_total_gb":
            sort_column = VM.disk_total_gb_cached
        elif sf == "vm_tools_version":
            sort_column = func.lower(func.coalesce(VM.vm_tools_version_cached, ""))
        elif sf == "tags":
            sort_column = func.lower(func.coalesce(VM.tags_search_text, ""))
        else:
            sort_map = {
                "name": func.lower(VM.name),
                "power_state": VM.power_state,
                "cpu_count": VM.cpu_count,
                "memory_mb": VM.memory_mb,
                "os_version": func.lower(func.coalesce(VM.os_version, "")),
            }
            sort_column = sort_map.get(sf, func.lower(VM.name))

        if sf == "ip_address":
            # Match legacy ordering: rows with a sort key first, empty/unknown last (both asc/desc).
            empty_partition = case(
                (
                    or_(
                        VM.ip_sort_key.is_(None),
                        VM.ip_sort_key == "",
                    ),
                    1,
                ),
                else_=0,
            )
            items_query = base_query.options(joinedload(VM.vcenter))
            if so == "desc":
                items_query = items_query.order_by(
                    empty_partition.asc(),
                    VM.ip_sort_key.desc().nulls_last(),
                    VM.id.desc(),
                )
            else:
                items_query = items_query.order_by(
                    empty_partition.asc(),
                    VM.ip_sort_key.asc().nulls_last(),
                    VM.id.asc(),
                )
            if page is not None and page_size is not None:
                offset = max(0, (page - 1) * page_size)
                return items_query.offset(offset).limit(page_size).all()
            return items_query.all()

        items_query = base_query.options(joinedload(VM.vcenter))
        if so == "desc":
            items_query = items_query.order_by(sort_column.desc().nulls_last(), VM.id.desc())
        else:
            items_query = items_query.order_by(sort_column.asc().nulls_last(), VM.id.asc())

        if page is not None and page_size is not None:
            offset = max(0, (page - 1) * page_size)
            return items_query.offset(offset).limit(page_size).all()
        return items_query.all()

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
        base_query, joined_vcenter = self._rbac_vm_list_base_query(
            host_target_names,
            include_untagged_for_admin,
            show_all,
            search_term,
            search_type,
        )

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

        items = self._rbac_vm_list_ordered_slice(
            base_query,
            joined_vcenter,
            sort_field,
            sort_order,
            page,
            page_size,
        )
        return items, total, power_counts

    KEYSET_SORT_FIELDS = frozenset(
        {
            "name",
            "vcenter_name",
            "power_state",
            "cpu_count",
            "memory_mb",
            "tags",
            "os_version",
            "vm_tools_version",
        }
    )

    @classmethod
    def supports_keyset_pagination(cls, sort_field: str) -> bool:
        return (sort_field or "name") in cls.KEYSET_SORT_FIELDS

    def _resolve_sort_column_vm_list(
        self, base_query: Any, joined_vcenter: bool, sf: str
    ) -> Tuple[Any, bool, Any]:
        """ip_address hariç sıralama ifadesi (keyset + SQL order için ortak)."""
        if sf == "vcenter_name":
            if not joined_vcenter:
                base_query = base_query.outerjoin(VCenter, VM.vcenter_id == VCenter.id)
                joined_vcenter = True
            sort_column = func.lower(func.coalesce(VCenter.environment_name, ""))
        elif sf == "disk_total_gb":
            sort_column = VM.disk_total_gb_cached
        elif sf == "vm_tools_version":
            sort_column = func.lower(func.coalesce(VM.vm_tools_version_cached, ""))
        elif sf == "tags":
            sort_column = func.lower(func.coalesce(VM.tags_search_text, ""))
        else:
            sort_map = {
                "name": func.lower(VM.name),
                "power_state": VM.power_state,
                "cpu_count": VM.cpu_count,
                "memory_mb": VM.memory_mb,
                "os_version": func.lower(func.coalesce(VM.os_version, "")),
            }
            sort_column = sort_map.get(sf, func.lower(VM.name))
        return base_query, joined_vcenter, sort_column

    @staticmethod
    def _sort_key_from_vm_for_cursor(vm: VM, sf: str) -> Any:
        if sf == "name":
            return (vm.name or "").lower()
        if sf == "vcenter_name":
            if vm.vcenter:
                return (vm.vcenter.environment_name or vm.vcenter.hostname or "").lower()
            return ""
        if sf == "power_state":
            return vm.power_state.value if vm.power_state else "unknown"
        if sf == "cpu_count":
            return int(vm.cpu_count or 0)
        if sf == "memory_mb":
            return int(vm.memory_mb or 0)
        if sf == "tags":
            return (vm.tags_search_text or "").lower()
        if sf == "os_version":
            return (vm.os_version or "").lower()
        if sf == "vm_tools_version":
            return (getattr(vm, "vm_tools_version_cached", None) or "").lower()
        return (vm.name or "").lower()

    def _apply_keyset_after(
        self,
        q: Any,
        sort_column: Any,
        sort_order: str,
        last_k: Any,
        last_id: int,
    ) -> Any:
        """Son satırdan sonraki sayfa (ASC: büyük; DESC: küçük)."""
        lk = literal(last_k)
        lid = literal(last_id)
        if sort_order == "desc":
            return q.filter(
                or_(
                    sort_column < lk,
                    and_(sort_column == lk, VM.id < lid),
                )
            )
        return q.filter(
            or_(
                sort_column > lk,
                and_(sort_column == lk, VM.id > lid),
            )
        )

    def get_paginated_keyset_for_rbac(
        self,
        host_target_names: Optional[List[str]],
        include_untagged_for_admin: bool,
        page_size: int,
        sort_field: str,
        sort_order: str,
        search_term: Optional[str],
        search_type: Optional[str],
        show_all: bool,
        cursor_payload: Optional[dict],
    ) -> Tuple[List[VM], int, Dict[str, int], Optional[str], bool]:
        """Keyset sayfalama (PostgreSQL). ip_address / disk_total_gb için kullanmayın."""
        sf = sort_field or "name"
        so = sort_order or "asc"
        if not self.supports_keyset_pagination(sf):
            raise ValueError("sort_field_not_keyset_capable")

        base_query, joined_vcenter = self._rbac_vm_list_base_query(
            host_target_names,
            include_untagged_for_admin,
            show_all,
            search_term,
            search_type,
        )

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

        bq, jc, sort_column = self._resolve_sort_column_vm_list(base_query, joined_vcenter, sf)
        if cursor_payload:
            last_id = int(cursor_payload["id"])
            last_k = cursor_payload.get("k")
            if sf == "power_state" and isinstance(last_k, str):
                try:
                    last_k = PowerState(last_k)
                except ValueError:
                    last_k = PowerState.UNKNOWN
            bq = self._apply_keyset_after(bq, sort_column, so, last_k, last_id)

        items_query = bq.options(joinedload(VM.vcenter))
        if so == "desc":
            items_query = items_query.order_by(sort_column.desc().nulls_last(), VM.id.desc())
        else:
            items_query = items_query.order_by(sort_column.asc().nulls_last(), VM.id.asc())

        over = page_size + 1
        rows = items_query.limit(over).all()
        has_more = len(rows) > page_size
        items = rows[:page_size]

        next_cursor_token: Optional[str] = None
        if has_more and items:
            last_vm = items[-1]
            sk = self._sort_key_from_vm_for_cursor(last_vm, sf)
            next_cursor_token = cursor_from_last_row(
                sort_field=sf,
                sort_order=so,
                search_term=search_term,
                search_type=search_type or "name_or_ip",
                show_all=show_all,
                vm_id=last_vm.id,
                sort_value=sk,
            )

        return items, total, power_counts, next_cursor_token, has_more

    def get_all_for_rbac_export(
        self,
        host_target_names: Optional[List[str]],
        include_untagged_for_admin: bool,
        show_all: bool,
        search_term: Optional[str],
        search_type: Optional[str],
        sort_field: str,
        sort_order: str,
    ) -> List[VM]:
        """RBAC + liste filtreleri ile tüm VM'ler (sayfalama yok; export)."""
        base_query, joined_vcenter = self._rbac_vm_list_base_query(
            host_target_names,
            include_untagged_for_admin,
            show_all,
            search_term,
            search_type,
        )
        return self._rbac_vm_list_ordered_slice(
            base_query,
            joined_vcenter,
            sort_field,
            sort_order,
            None,
            None,
        )

    def get_monitoring_vcenters_for_rbac(
        self,
        host_target_names: Optional[List[str]],
        include_untagged_for_admin: bool,
    ) -> List[Dict[str, Any]]:
        """Monitoring için RBAC kapsamındaki vCenter listesini getir."""
        base_query, _ = self._rbac_vm_list_base_query(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
            show_all=True,
            search_term=None,
            search_type=None,
        )
        rows = (
            base_query.join(VCenter, VM.vcenter_id == VCenter.id)
            .with_entities(
                VCenter.id.label("id"),
                VCenter.vcenter_name.label("vcenter_name"),
                VCenter.environment_name.label("environment_name"),
            )
            .distinct()
            .order_by(VCenter.id.asc())
            .all()
        )
        return [
            {
                "id": row.id,
                "name": row.vcenter_name or row.environment_name,
                "environment_name": row.environment_name,
            }
            for row in rows
        ]

    def get_monitoring_vms_paginated_for_rbac(
        self,
        host_target_names: Optional[List[str]],
        include_untagged_for_admin: bool,
        page: int,
        page_size: int,
        vcenter_ids: Optional[List[int]] = None,
        power_state: Optional[PowerState] = None,
        vm_names: Optional[List[str]] = None,
        query_text: Optional[str] = None,
    ) -> Tuple[List[VM], int]:
        """Monitoring listesi için hedefli ve sayfalı RBAC VM sorgusu."""
        base_query, _ = self._rbac_vm_list_base_query(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
            show_all=True,
            search_term=None,
            search_type=None,
        )

        if vcenter_ids:
            base_query = base_query.filter(VM.vcenter_id.in_(vcenter_ids))
        if power_state is not None:
            base_query = base_query.filter(VM.power_state == power_state)
        if vm_names is not None:
            lowered = [n.strip().lower() for n in vm_names if n and n.strip()]
            if not lowered:
                return [], 0
            base_query = base_query.filter(func.lower(VM.name).in_(lowered))
        if query_text and query_text.strip():
            term = f"%{query_text.strip().lower()}%"
            base_query = base_query.filter(func.lower(VM.name).like(term))

        total = base_query.order_by(None).count()
        offset = max(0, (page - 1) * page_size)
        items = (
            base_query.options(joinedload(VM.vcenter))
            .order_by(func.lower(VM.name).asc(), VM.id.asc())
            .offset(offset)
            .limit(page_size)
            .all()
        )
        return items, total

    def get_authorized_vm_by_name_for_monitoring(
        self,
        host_target_names: Optional[List[str]],
        include_untagged_for_admin: bool,
        vm_name: str,
        vcenter_id: Optional[int] = None,
    ) -> Optional[VM]:
        """Tek bir VM adına göre RBAC kontrolüyle VM getir."""
        base_query, _ = self._rbac_vm_list_base_query(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
            show_all=True,
            search_term=None,
            search_type=None,
        )
        base_query = base_query.filter(func.lower(VM.name) == vm_name.strip().lower())
        if vcenter_id is not None:
            base_query = base_query.filter(VM.vcenter_id == vcenter_id)
        return base_query.options(joinedload(VM.vcenter)).first()

    def get_authorized_vms_by_names_for_monitoring(
        self,
        host_target_names: Optional[List[str]],
        include_untagged_for_admin: bool,
        vm_names: List[str],
    ) -> List[VM]:
        """Birden fazla VM adına göre RBAC kontrollü hedefli VM listesi."""
        lowered = [n.strip().lower() for n in vm_names if n and n.strip()]
        if not lowered:
            return []
        base_query, _ = self._rbac_vm_list_base_query(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
            show_all=True,
            search_term=None,
            search_type=None,
        )
        return (
            base_query.filter(func.lower(VM.name).in_(lowered))
            .options(joinedload(VM.vcenter))
            .all()
        )

    def get_monitoring_vcenter_label_candidates_for_rbac(
        self,
        host_target_names: Optional[List[str]],
        include_untagged_for_admin: bool,
        vcenter_ids: List[int],
    ) -> List[str]:
        """Seçili vCenter'lar için label adayı olabilecek isimleri döndür."""
        if not vcenter_ids:
            return []
        base_query, _ = self._rbac_vm_list_base_query(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
            show_all=True,
            search_term=None,
            search_type=None,
        )
        rows = (
            base_query.join(VCenter, VM.vcenter_id == VCenter.id)
            .filter(VCenter.id.in_(vcenter_ids))
            .with_entities(
                VCenter.vcenter_name,
                VCenter.environment_name,
                VCenter.hostname,
            )
            .distinct()
            .all()
        )
        out: set[str] = set()
        for row in rows:
            for candidate in row:
                if candidate and str(candidate).strip():
                    out.add(str(candidate).strip())
        return sorted(out)

    def get_monitoring_host_names_for_vcenters_for_rbac(
        self,
        host_target_names: Optional[List[str]],
        include_untagged_for_admin: bool,
        vcenter_ids: List[int],
        cap: int,
    ) -> List[str]:
        """Seçili vCenter'lar için host adları: VM summary_data + vCenter özet hosts_inventory."""
        if not vcenter_ids:
            return []
        base_query, _ = self._rbac_vm_list_base_query(
            host_target_names=host_target_names,
            include_untagged_for_admin=include_untagged_for_admin,
            show_all=True,
            search_term=None,
            search_type=None,
        )
        rows = (
            base_query.filter(VM.vcenter_id.in_(vcenter_ids))
            .with_entities(VM.summary_data["host_name"].as_string().label("host_name"))
            .filter(VM.summary_data["host_name"].as_string().isnot(None))
            .distinct()
            .order_by(VM.summary_data["host_name"].as_string().asc())
            .limit(cap)
            .all()
        )
        names: set[str] = {
            str(row.host_name).strip()
            for row in rows
            if row.host_name and str(row.host_name).strip()
        }
        # Sync sırasında summary_data doldurulmamış ortamlarda dashboard cache'teki ESXi listesi
        for summ in (
            self.db.query(VCenterSummary)
            .filter(VCenterSummary.vcenter_id.in_(vcenter_ids))
            .all()
        ):
            inv = summ.hosts_inventory or {}
            for it in inv.get("items") or []:
                if isinstance(it, dict):
                    n = it.get("name")
                    if n and str(n).strip():
                        names.add(str(n).strip())
        # Sync path (PropertyCollector) — vm_metadata.esxi_host_name
        for row in (
            base_query.filter(VM.vcenter_id.in_(vcenter_ids))
            .with_entities(VM.vm_metadata["esxi_host_name"].as_string().label("esxi"))
            .filter(VM.vm_metadata["esxi_host_name"].as_string().isnot(None))
            .distinct()
            .order_by(VM.vm_metadata["esxi_host_name"].as_string().asc())
            .limit(cap)
            .all()
        ):
            if row.esxi and str(row.esxi).strip():
                names.add(str(row.esxi).strip())
        out = sorted(names)
        return out[:cap] if cap else out

