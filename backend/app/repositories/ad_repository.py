from sqlalchemy.orm import Session
from typing import List, Optional
from app.models.ad_user import ADUser, ADUserRole
from app.models.ad_config import ADConfig
from app.core.security import encrypt_secret


class ADUserRepository:
    def __init__(self, db: Session):
        self.db = db
    
    def get_all(self) -> List[ADUser]:
        return self.db.query(ADUser).all()
    
    def get_by_id(self, user_id: int) -> Optional[ADUser]:
        return self.db.query(ADUser).filter(ADUser.id == user_id).first()
    
    def get_by_username(self, username: str) -> Optional[ADUser]:
        return self.db.query(ADUser).filter(ADUser.username == username).first()
    
    def get_by_distinguished_name(self, distinguished_name: str) -> Optional[ADUser]:
        """Distinguished Name ile kullanıcı bul (primary property)"""
        # Önce eski kolonda ara
        user = self.db.query(ADUser).filter(ADUser.distinguished_name == distinguished_name).first()
        if user:
            return user
        # Yeni kolonda ara (şifrelenmiş DN'leri kontrol et)
        from app.core.security import decrypt_secret
        all_users = self.db.query(ADUser).filter(ADUser.encrypted_distinguished_name.isnot(None)).all()
        for u in all_users:
            if u.get_distinguished_name == distinguished_name:
                return u
        return None
    
    def get_by_user_principal_name(self, user_principal_name: str) -> Optional[ADUser]:
        """User Principal Name ile kullanıcı bul (fallback)"""
        # Boş string veya None ile arama yapma - yanlış sonuç dönebilir
        if not user_principal_name or not user_principal_name.strip():
            return None
        
        # Önce eski kolonda ara
        user = self.db.query(ADUser).filter(ADUser.user_principal_name == user_principal_name).first()
        if user:
            return user
        # Yeni kolonda ara (şifrelenmiş UPN'leri kontrol et)
        all_users = self.db.query(ADUser).filter(ADUser.encrypted_user_principal_name.isnot(None)).all()
        for u in all_users:
            try:
                # get_user_principal_name property'si decrypt yapabilir, exception fırlatabilir
                user_upn = u.get_user_principal_name
                if user_upn and user_upn == user_principal_name:
                    return u
            except Exception as e:
                # Decrypt hatası olabilir, bu kullanıcıyı atla
                from app.core.logging import get_logger
                logger = get_logger(__name__)
                logger.debug(f"get_by_user_principal_name: Kullanıcı {u.id} için UPN decrypt hatası: {e}")
                continue
        return None
    
    def create(self, ad_user: ADUser) -> ADUser:
        # Hassas alanları şifrele
        if ad_user.email and not ad_user.encrypted_email:
            ad_user.encrypted_email = encrypt_secret(ad_user.email)
            ad_user.email = None
        if ad_user.display_name and not ad_user.encrypted_display_name:
            ad_user.encrypted_display_name = encrypt_secret(ad_user.display_name)
            ad_user.display_name = None
        if ad_user.distinguished_name and not ad_user.encrypted_distinguished_name:
            ad_user.encrypted_distinguished_name = encrypt_secret(ad_user.distinguished_name)
            ad_user.distinguished_name = None
        if ad_user.sam_account_name and not ad_user.encrypted_sam_account_name:
            ad_user.encrypted_sam_account_name = encrypt_secret(ad_user.sam_account_name)
            ad_user.sam_account_name = None
        if ad_user.user_principal_name and not ad_user.encrypted_user_principal_name:
            ad_user.encrypted_user_principal_name = encrypt_secret(ad_user.user_principal_name)
            ad_user.user_principal_name = None
        self.db.add(ad_user)
        self.db.commit()
        self.db.refresh(ad_user)
        return ad_user
    
    def update(self, ad_user: ADUser) -> ADUser:
        # Hassas alanları şifrele (güncellenmişse)
        if ad_user.email and not ad_user.encrypted_email:
            ad_user.encrypted_email = encrypt_secret(ad_user.email)
            ad_user.email = None
        if ad_user.display_name and not ad_user.encrypted_display_name:
            ad_user.encrypted_display_name = encrypt_secret(ad_user.display_name)
            ad_user.display_name = None
        if ad_user.distinguished_name and not ad_user.encrypted_distinguished_name:
            ad_user.encrypted_distinguished_name = encrypt_secret(ad_user.distinguished_name)
            ad_user.distinguished_name = None
        if ad_user.sam_account_name and not ad_user.encrypted_sam_account_name:
            ad_user.encrypted_sam_account_name = encrypt_secret(ad_user.sam_account_name)
            ad_user.sam_account_name = None
        if ad_user.user_principal_name and not ad_user.encrypted_user_principal_name:
            ad_user.encrypted_user_principal_name = encrypt_secret(ad_user.user_principal_name)
            ad_user.user_principal_name = None
        self.db.commit()
        self.db.refresh(ad_user)
        return ad_user
    
    def delete(self, user_id: int) -> bool:
        try:
            user = self.get_by_id(user_id)
            if user:
                self.db.delete(user)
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
    
    def update_role(self, user_id: int, role: ADUserRole) -> Optional[ADUser]:
        user = self.get_by_id(user_id)
        if user:
            old_role = user.user_role
            user.user_role = role
            
            # If role changed to NONE, clear host targets and permissions
            if role == ADUserRole.NONE and old_role != ADUserRole.NONE:
                from app.repositories.host_target_repository import ADUserHostTargetRepository
                from app.models.host_permissions import ADUserHostPermissions
                
                # Clear host targets
                host_target_repo = ADUserHostTargetRepository(self.db)
                existing_targets = host_target_repo.get_for_user(user_id)
                for rel in existing_targets:
                    self.db.delete(rel)
                
                # Clear host permissions
                permissions = self.db.query(ADUserHostPermissions).filter(
                    ADUserHostPermissions.ad_user_id == user_id
                ).first()
                if permissions:
                    self.db.delete(permissions)
                
                self.db.commit()
            
            return self.update(user)
        return None


class ADConfigRepository:
    def __init__(self, db: Session):
        self.db = db
    
    def get_active(self) -> Optional[ADConfig]:
        return self.db.query(ADConfig).filter(ADConfig.is_active == True).first()
    
    def get_all(self) -> List[ADConfig]:
        return self.db.query(ADConfig).all()
    
    def get_by_id(self, config_id: int) -> Optional[ADConfig]:
        return self.db.query(ADConfig).filter(ADConfig.id == config_id).first()
    
    def create(self, config: ADConfig) -> ADConfig:
        # Deactivate other configs
        self.db.query(ADConfig).update({ADConfig.is_active: False})
        self.db.add(config)
        self.db.commit()
        self.db.refresh(config)
        return config
    
    def update(self, config: ADConfig) -> ADConfig:
        self.db.commit()
        self.db.refresh(config)
        return config
    
    def delete(self, config_id: int) -> bool:
        try:
            config = self.get_by_id(config_id)
            if config:
                self.db.delete(config)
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



