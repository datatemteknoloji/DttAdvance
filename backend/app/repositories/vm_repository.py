from sqlalchemy.orm import Session, joinedload
from sqlalchemy import String
from typing import List, Optional, Dict
from app.models.vm import VM
from app.models.user import User, UserRole
from app.core.security import encrypt_secret


class VMRepository:
    def __init__(self, db: Session):
        self.db = db
    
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
            self.db.commit()
            self.db.refresh(existing)
            return existing
        else:
            # Create new
            self.db.add(vm)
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
            self.db.bulk_insert_mappings(VM, [
                {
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
                    # ISO mount bilgileri (PropertyCollector'dan geliyor)
                    'iso_mounted': getattr(vm, 'iso_mounted', False) if hasattr(vm, 'iso_mounted') and getattr(vm, 'iso_mounted', None) is not None else False,
                    'iso_mounted_path': getattr(vm, 'iso_mounted_path', None),
                    'iso_mounted_last_check': getattr(vm, 'iso_mounted_last_check', None),
                }
                for vm in vms_to_create
            ])
        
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

        # Eğer belirli host target isimleri verildiyse, JSON alanında bunları ararız.
        # Tag'ler JSON formatında: [{"key": "...", "value": "..."}]
        # HostTarget isimlerini tag'lerden çıkarıp eşleştirme yapıyoruz.
        if host_target_names:
            # Tüm tag'li VM'leri çekip Python tarafında filtreleme yapıyoruz
            # Bu yaklaşım daha güvenilir ve HostTargetService'in _extract_target_names_from_tags
            # mantığını kullanıyor
            from app.services.host_target_service import HostTargetService
            
            all_vms = query.all()
            host_target_set = set(host_target_names)
            filtered_vms = []
            
            # HostTargetService instance'ı oluştur (sadece extract metodu için)
            ht_service = HostTargetService(self.db)
            
            for vm in all_vms:
                if not vm.tags:
                    continue
                
                # HostTargetService'in extract metodunu kullanarak tag'lerden target isimlerini çıkar
                extracted_targets = ht_service._extract_target_names_from_tags(vm.tags)
                
                # Eğer VM'in tag'lerinden çıkarılan target'lar ile kullanıcının target'ları
                # arasında kesişim varsa, bu VM'i dahil et
                if extracted_targets.intersection(host_target_set):
                    filtered_vms.append(vm)
            
            return filtered_vms

        return query.all()

