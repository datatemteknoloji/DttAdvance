from sqlalchemy.orm import Session
from datetime import timedelta, datetime, timezone
from typing import Optional
import ssl
from app.models.user import User, UserRole, UserType
from app.repositories.user_repository import UserRepository
from app.repositories.ad_repository import ADUserRepository
from app.services.ad_service import ADService
from app.core.security import verify_password, get_password_hash, create_access_token
from app.core.config import settings
from app.core.logging import get_logger
from app.core.settings_helper import get_access_token_expire_minutes
import ldap3

logger = get_logger(__name__)


class AuthService:
    def __init__(self, db: Session):
        self.db = db
        self.user_repo = UserRepository(db)
        self.ad_user_repo = ADUserRepository(db)
    
    def authenticate_user(self, username: str, password: str) -> Optional[User]:
        """Kullanıcı doğrulama - Önce normal kullanıcı, sonra AD kullanıcı kontrolü"""
        # Username'i temizle (başında/sonunda boşluk varsa)
        username = username.strip()
        
        # Root user özel durumu: Her zaman önce kontrol et (AD config olsa bile)
        if username.lower() == "root":
            user = self.user_repo.get_by_username("root")
            if user:
                if not verify_password(password, user.hashed_password):
                    logger.warning(f"login_failed: invalid_password for root user (password length: {len(password)})")
                    return None
                
                if not user.is_active:
                    logger.warning("login_failed: user_inactive for root user")
                    return None
                
                logger.info(f"login_success: root user authenticated successfully")
                return user
            else:
                # Root user yoksa, normal akışa devam et
                logger.warning("login_failed: root_user_not_found")
                return None
        
        # Local user kontrolü (root hariç)
        user = self.user_repo.get_by_username(username)
        if user:
            # Check if it's a local user (not root, which was already checked)
            if user.user_type == UserType.LOCAL:
                if not verify_password(password, user.hashed_password):
                    logger.warning("login_failed", reason="invalid_password", username=username, type="local")
                    return None
                
                if not user.is_active:
                    logger.warning("login_failed", reason="user_inactive", username=username, type="local")
                    return None

                if not user.is_unlimited_access and user.access_expires_at:
                    expires_at = user.access_expires_at
                    if expires_at.tzinfo is None:
                        expires_at = expires_at.replace(tzinfo=timezone.utc)
                    if expires_at <= datetime.now(timezone.utc):
                        logger.warning("login_failed", reason="local_user_access_expired", username=username, type="local")
                        return None
                
                # Eğer role "none" ise giriş yapamaz
                if user.role == UserRole.NONE:
                    logger.warning("login_failed", reason="local_user_no_role", username=username, type="local")
                    return None
                
                logger.info("login_success", username=username, role=user.role.value, type="local")
                return user
        
        # AD kullanıcı kontrolü
        # Username'den domain'i çıkar (kursad@datatem.local -> kursad)
        username_without_domain = username.split('@')[0] if '@' in username else username
        ad_user = self.ad_user_repo.get_by_username(username_without_domain)
        if ad_user and ad_user.is_active:
            # AD'ye bağlan ve şifreyi doğrula
            ad_service = ADService(self.db)
            config = ad_service.get_active_config()
            
            if not config:
                logger.warning("login_failed", reason="ad_config_not_found", username=username)
                return None
            
            # AD'de kullanıcı doğrulama
            if self._authenticate_ad_user(config, username, password):
                # AD kullanıcısı için geçici User objesi oluştur
                # Role'ü ad_users tablosundan al
                role = UserRole.ADMIN if ad_user.user_role.value == "admin" else UserRole.CUSTOMER
                
                # Eğer role "none" ise giriş yapamaz
                if ad_user.user_role.value == "none":
                    logger.warning("login_failed", reason="ad_user_no_role", username=username)
                    return None
                
                # Geçici User objesi oluştur (AD kullanıcıları için)
                # Bu kullanıcı veritabanında olmayabilir, sadece token için
                temp_user = User(
                    id=ad_user.id + 1000000,  # AD kullanıcıları için unique ID
                    username=ad_user.username,
                    email=ad_user.get_email or "",
                    hashed_password="",  # AD kullanıcıları için password gerekmez
                    role=role,
                    user_type=UserType.AD,  # AD user type
                    is_active=True,
                )
                
                logger.info("login_success", username=username, role=role.value, type="ad")
                return temp_user
        
        logger.warning("login_failed", reason="user_not_found", username=username)
        return None
    
    def _authenticate_ad_user(self, config, username: str, password: str) -> bool:
        """AD'de kullanıcı doğrulama"""
        try:
            import ldap3
            import os
        except ImportError:
            logger.error("ldap3 not installed, cannot authenticate AD user")
            return False
        try:
            # CA sertifikası kontrolü
            ad_ca_cert_path = "/app/certs/ad-ca.pem"
            ca_cert_path = ad_ca_cert_path if os.path.exists(ad_ca_cert_path) else None
            if ca_cert_path:
                logger.info(f"AD CA sertifikası bulundu: {ca_cert_path}")
            else:
                logger.debug(f"AD CA sertifikası bulunamadı: {ad_ca_cert_path} (SSL doğrulama devre dışı)")
            
            # TLS yapılandırması
            tls_config = None
            if config.use_ssl:
                if ca_cert_path:
                    # valid_names parametresine server adresini ekle
                    valid_names = [config.server]
                    
                    # DNS lookup yapmayı dene
                    try:
                        import socket
                        try:
                            socket.inet_aton(config.server)
                            try:
                                hostname = socket.gethostbyaddr(config.server)[0]
                                if hostname not in valid_names:
                                    valid_names.append(hostname)
                            except (socket.herror, socket.gaierror):
                                pass
                        except (socket.error, ValueError):
                            try:
                                ip = socket.gethostbyname(config.server)
                                if ip not in valid_names:
                                    valid_names.append(ip)
                            except (socket.gaierror, socket.herror):
                                pass
                    except Exception:
                        pass
                    
                    tls_config = ldap3.Tls(
                        validate=ssl.CERT_REQUIRED,
                        ca_certs_file=ca_cert_path,
                        valid_names=valid_names
                    )
                else:
                    tls_config = ldap3.Tls(validate=ssl.CERT_NONE)
            
            server = ldap3.Server(
                f"{config.server}:{config.port}",
                use_ssl=config.use_ssl,
                get_info=ldap3.ALL,
                tls=tls_config
            )
            
            # Kullanıcı DN'ini oluştur
            # Önce bind_username ile bağlan
            from app.core.security import decrypt_secret
            bind_password = decrypt_secret(config.bind_password)
            
            conn = ldap3.Connection(
                server,
                user=config.bind_username,
                password=bind_password,
                auto_bind=True
            )
            
            # Kullanıcıyı bul
            # Username'den domain'i çıkar (kursad@datatem.local -> kursad)
            username_without_domain = username.split('@')[0] if '@' in username else username
            search_filter = f"(&(objectClass=user)(sAMAccountName={username_without_domain}))"
            search_base = config.base_dn
            
            conn.search(
                search_base=search_base,
                search_filter=search_filter,
                search_scope=ldap3.SUBTREE,
                attributes=['distinguishedName']
            )
            
            if not conn.entries:
                conn.unbind()
                return False
            
            user_dn = str(conn.entries[0].distinguishedName)
            conn.unbind()
            
            # Kullanıcı şifresi ile bağlan (doğrulama)
            user_conn = ldap3.Connection(
                server,
                user=user_dn,
                password=password,
                auto_bind=True
            )
            user_conn.unbind()
            
            return True
        except Exception as e:
            logger.error(f"AD authentication failed: {e}")
            return False
    
    def create_token(self, user: User) -> str:
        """JWT token oluştur"""
        access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
        token_data = {"sub": user.username, "role": user.role.value}
        return create_access_token(data=token_data, expires_delta=access_token_expires)
    
    def create_token_with_expiry(self, user: User, expires_delta: timedelta) -> str:
        """JWT token oluştur (özel expiry time ile)"""
        token_data = {"sub": user.username, "role": user.role.value}
        return create_access_token(data=token_data, expires_delta=expires_delta)
    
    def get_user_role(self, user: User) -> str:
        """Kullanıcı rolü"""
        return user.role.value








