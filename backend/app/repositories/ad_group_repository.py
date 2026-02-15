from sqlalchemy.orm import Session, joinedload, selectinload
from typing import List, Optional
from app.models.ad_group import ADGroup, ADGroupRole
from app.models.ad_user import ADUser
from app.core.security import encrypt_secret


class ADGroupRepository:
    def __init__(self, db: Session):
        self.db = db
    
    def get_all(self) -> List[ADGroup]:
        return self.db.query(ADGroup).all()
    
    def get_by_id(self, group_id: int) -> Optional[ADGroup]:
        from sqlalchemy.orm import selectinload
        return self.db.query(ADGroup).options(
            joinedload(ADGroup.members).selectinload(ADUser.groups)
        ).filter(ADGroup.id == group_id).first()
    
    def get_by_group_name(self, group_name: str) -> Optional[ADGroup]:
        # Önce eski kolonda ara
        group = self.db.query(ADGroup).filter(ADGroup.group_name == group_name).first()
        if group:
            return group
        # Yeni kolonda ara (şifrelenmiş group name'leri kontrol et)
        from app.core.security import decrypt_secret
        all_groups = self.db.query(ADGroup).filter(ADGroup.encrypted_group_name.isnot(None)).all()
        for g in all_groups:
            if g.get_group_name == group_name:
                return g
        return None
    
    def get_by_distinguished_name(self, distinguished_name: str) -> Optional[ADGroup]:
        """Distinguished Name ile grup bul"""
        # Önce eski kolonda ara
        group = self.db.query(ADGroup).filter(ADGroup.distinguished_name == distinguished_name).first()
        if group:
            return group
        # Yeni kolonda ara (şifrelenmiş DN'leri kontrol et)
        from app.core.security import decrypt_secret
        all_groups = self.db.query(ADGroup).filter(ADGroup.encrypted_distinguished_name.isnot(None)).all()
        for g in all_groups:
            if g.get_distinguished_name == distinguished_name:
                return g
        return None
    
    def get_by_sam_account_name(self, sam_account_name: str) -> Optional[ADGroup]:
        """SAM Account Name ile grup bul"""
        # Önce eski kolonda ara
        group = self.db.query(ADGroup).filter(ADGroup.sam_account_name == sam_account_name).first()
        if group:
            return group
        # Yeni kolonda ara (şifrelenmiş SAM account name'leri kontrol et)
        from app.core.security import decrypt_secret
        all_groups = self.db.query(ADGroup).filter(ADGroup.encrypted_sam_account_name.isnot(None)).all()
        for g in all_groups:
            if g.get_sam_account_name == sam_account_name:
                return g
        return None
    
    def create(self, ad_group: ADGroup) -> ADGroup:
        # Hassas alanları şifrele
        if ad_group.group_name and not ad_group.encrypted_group_name:
            ad_group.encrypted_group_name = encrypt_secret(ad_group.group_name)
            ad_group.group_name = None
        if ad_group.distinguished_name and not ad_group.encrypted_distinguished_name:
            ad_group.encrypted_distinguished_name = encrypt_secret(ad_group.distinguished_name)
            ad_group.distinguished_name = None
        if ad_group.sam_account_name and not ad_group.encrypted_sam_account_name:
            ad_group.encrypted_sam_account_name = encrypt_secret(ad_group.sam_account_name)
            ad_group.sam_account_name = None
        self.db.add(ad_group)
        self.db.commit()
        self.db.refresh(ad_group)
        return ad_group
    
    def update(self, ad_group: ADGroup) -> ADGroup:
        # Hassas alanları şifrele (güncellenmişse)
        if ad_group.group_name and not ad_group.encrypted_group_name:
            ad_group.encrypted_group_name = encrypt_secret(ad_group.group_name)
            ad_group.group_name = None
        if ad_group.distinguished_name and not ad_group.encrypted_distinguished_name:
            ad_group.encrypted_distinguished_name = encrypt_secret(ad_group.distinguished_name)
            ad_group.distinguished_name = None
        if ad_group.sam_account_name and not ad_group.encrypted_sam_account_name:
            ad_group.encrypted_sam_account_name = encrypt_secret(ad_group.sam_account_name)
            ad_group.sam_account_name = None
        self.db.commit()
        self.db.refresh(ad_group)
        return ad_group
    
    def delete(self, group_id: int) -> bool:
        try:
            group = self.get_by_id(group_id)
            if group:
                self.db.delete(group)
                self.db.commit()
                return True
            return False
        except Exception as e:
            # Transaction abort veya başka bir hata oluşursa rollback yap
            try:
                self.db.rollback()
            except Exception:
                pass
            raise
    
    def update_role(self, group_id: int, role: ADGroupRole) -> Optional[ADGroup]:
        group = self.get_by_id(group_id)
        if group:
            group.group_role = role
            return self.update(group)
        return None
    
    def add_member(self, group_id: int, user_id: int) -> bool:
        """Gruba üye ekle"""
        group = self.get_by_id(group_id)
        user = self.db.query(ADUser).filter(ADUser.id == user_id).first()
        if group and user:
            if user not in group.members:
                group.members.append(user)
                self.db.commit()
                return True
        return False
    
    def remove_member(self, group_id: int, user_id: int) -> bool:
        """Gruptan üye çıkar"""
        group = self.get_by_id(group_id)
        user = self.db.query(ADUser).filter(ADUser.id == user_id).first()
        if group and user:
            if user in group.members:
                group.members.remove(user)
                self.db.commit()
                return True
        return False
    
    def get_members(self, group_id: int) -> List[ADUser]:
        """Grup üyelerini getir"""
        group = self.get_by_id(group_id)
        if group:
            return group.members
        return []
    
    def get_user_groups(self, user_id: int) -> List[ADGroup]:
        """Kullanıcının üye olduğu grupları getir"""
        user = self.db.query(ADUser).filter(ADUser.id == user_id).first()
        if user:
            return user.groups
        return []

