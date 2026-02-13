from sqlalchemy.orm import Session
from typing import List, Optional, Tuple
from app.models.vcenter import VCenter


class VCenterRepository:
    def __init__(self, db: Session):
        self.db = db
    
    def get_all(self, include_inactive: bool = False) -> List[VCenter]:
        """Tüm vCenter'ları getir
        
        Args:
            include_inactive: True ise aktif olmayan vCenter'lar da dahil edilir
        """
        if include_inactive:
            return self.db.query(VCenter).all()
        return self.db.query(VCenter).filter(VCenter.is_active == True).all()
    
    def get_by_id(self, vcenter_id: int) -> Optional[VCenter]:
        return self.db.query(VCenter).filter(VCenter.id == vcenter_id).first()
    
    def get_by_hostname(self, hostname: str) -> Optional[VCenter]:
        """Hostname'e göre vCenter bul"""
        return self.db.query(VCenter).filter(VCenter.hostname == hostname).first()
    
    def get_by_connection_ip(self, ip: str) -> Optional[VCenter]:
        """Connection IP'ye göre vCenter bul"""
        return self.db.query(VCenter).filter(VCenter.connection_ip == ip).first()
    
    def create(self, vcenter: VCenter) -> VCenter:
        self.db.add(vcenter)
        self.db.commit()
        self.db.refresh(vcenter)
        return vcenter
    
    def update(self, vcenter: VCenter) -> VCenter:
        self.db.commit()
        self.db.refresh(vcenter)
        return vcenter
    
    def delete(self, vcenter_id: int) -> bool:
        """Hard delete - VM'ler CASCADE ile otomatik silinir"""
        vcenter = self.get_by_id(vcenter_id)
        if vcenter:
            self.db.delete(vcenter)
            self.db.commit()
            return True
        return False

    def find_duplicate_vcenters(self) -> List[Tuple[VCenter, VCenter]]:
        """Duplicate vCenter'ları bul (aynı hostname/IP farklı kayıtlar)"""
        from sqlalchemy import or_
        duplicates = []
        all_vcenters = self.db.query(VCenter).all()
        seen_hostnames = {}
        seen_ips = {}
        
        for vc in all_vcenters:
            # Hostname duplicate kontrolü
            if vc.hostname in seen_hostnames:
                duplicates.append((seen_hostnames[vc.hostname], vc))
            else:
                seen_hostnames[vc.hostname] = vc
            
            # IP duplicate kontrolü (aynı IP farklı hostname'ler)
            if vc.connection_ip:
                if vc.connection_ip in seen_ips:
                    other_vc = seen_ips[vc.connection_ip]
                    if other_vc.hostname != vc.hostname:
                        duplicates.append((other_vc, vc))
                else:
                    seen_ips[vc.connection_ip] = vc
        
        return duplicates










