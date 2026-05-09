from sqlalchemy.orm import Session
from typing import List, Dict, Any, Optional
from datetime import datetime
import os
import ssl
from app.models.ad_user import ADUser, ADUserRole
from app.models.ad_config import ADConfig
from app.models.ad_group import ADGroupRole
from app.repositories.ad_repository import ADUserRepository, ADConfigRepository
from app.services.ad_group_service import ADGroupService
from app.core.security import decrypt_secret, encrypt_secret
from app.core.logging import get_logger
try:
    import ldap3
except ImportError:
    ldap3 = None

logger = get_logger(__name__)

# CA sertifikası yolu (production'da otomatik mount edilir)
AD_CA_CERT_PATH = "/app/certs/ad-ca.pem"


class ADService:
    def __init__(self, db: Session):
        self.db = db
        self.user_repo = ADUserRepository(db)
        self.config_repo = ADConfigRepository(db)
        self.group_service = ADGroupService(db)
    
    def get_active_config(self) -> Optional[ADConfig]:
        """Aktif AD konfigürasyonunu getir"""
        return self.config_repo.get_active()
    
    def _get_ad_ca_cert_path(self) -> Optional[str]:
        """AD CA sertifikası yolunu kontrol et ve döndür
        
        Production'da /datacop/backend/certs/ad-ca.pem dosyası varsa,
        container içinde /app/certs/ad-ca.pem olarak mount edilir.
        """
        if os.path.exists(AD_CA_CERT_PATH):
            logger.info(f"AD CA sertifikası bulundu: {AD_CA_CERT_PATH}")
            return AD_CA_CERT_PATH
        logger.debug(f"AD CA sertifikası bulunamadı: {AD_CA_CERT_PATH} (SSL doğrulama devre dışı)")
        return None
    
    def test_connection(self, config: ADConfig) -> Dict[str, Any]:
        """AD bağlantısını test et"""
        if ldap3 is None:
            return {
                "success": False,
                "message": "ldap3 kütüphanesi yüklü değil. Lütfen 'pip install ldap3' komutunu çalıştırın."
            }
        try:
            # CA sertifikası kontrolü
            ca_cert_path = self._get_ad_ca_cert_path()
            
            # TLS yapılandırması
            tls_config = None
            if config.use_ssl:
                if ca_cert_path:
                    # Sertifika dosyasını parse etmeyi dene (yanlış sertifika kontrolü)
                    try:
                        try:
                            from cryptography import x509
                            from cryptography.hazmat.backends import default_backend
                            with open(ca_cert_path, 'rb') as f:
                                cert_data = f.read()
                            try:
                                # PEM formatında parse et
                                cert_str = cert_data.decode('utf-8', errors='ignore')
                                if 'BEGIN CERTIFICATE' in cert_str or 'BEGIN CERT' in cert_str:
                                    x509.load_pem_x509_certificate(cert_data, default_backend())
                                else:
                                    # DER formatında parse et
                                    x509.load_der_x509_certificate(cert_data, default_backend())
                            except Exception as cert_parse_error:
                                logger.error(f"AD CA sertifikası parse edilemedi (yanlış format veya geçersiz sertifika): {cert_parse_error}")
                                return {
                                    "success": False,
                                    "message": f"AD CA sertifikası geçersiz veya yanlış format. Lütfen geçerli bir sertifika yükleyin. Hata: {str(cert_parse_error)[:200]}"
                                }
                        except ImportError:
                            # cryptography kütüphanesi yok, sertifika parse kontrolü yapılamaz
                            logger.debug("cryptography kütüphanesi yüklü değil, sertifika parse kontrolü atlanıyor")
                    except Exception as cert_check_error:
                        logger.warning(f"AD CA sertifikası kontrolü başarısız: {cert_check_error}")
                        # Sertifika kontrolü başarısız olsa bile devam et (eski sertifika olabilir)
                    
                    # valid_names parametresine server adresini ekle
                    # DNS lookup başarısız olsa bile server adresi ile çalışır
                    valid_names = [config.server]
                    
                    # DNS lookup yapmayı dene (başarısız olursa sadece server adresini kullan)
                    try:
                        import socket
                        # IP adresi mi kontrol et
                        try:
                            socket.inet_aton(config.server)
                            # IP adresi, hostname'i bulmayı dene
                            try:
                                hostname = socket.gethostbyaddr(config.server)[0]
                                if hostname not in valid_names:
                                    valid_names.append(hostname)
                                logger.debug(f"DNS lookup başarılı: {config.server} -> {hostname}")
                            except (socket.herror, socket.gaierror) as e:
                                # DNS lookup başarısız, sadece IP kullan
                                logger.debug(f"DNS lookup başarısız (IP için hostname bulunamadı): {e}")
                        except (socket.error, ValueError):
                            # Hostname, IP'yi bulmayı dene
                            try:
                                ip = socket.gethostbyname(config.server)
                                if ip not in valid_names:
                                    valid_names.append(ip)
                                logger.debug(f"DNS lookup başarılı: {config.server} -> {ip}")
                            except (socket.gaierror, socket.herror) as e:
                                # DNS lookup başarısız, sadece hostname kullan
                                logger.debug(f"DNS lookup başarısız (hostname için IP bulunamadı): {e}")
                    except Exception as e:
                        # DNS lookup tamamen başarısız, sadece server adresini kullan
                        logger.debug(f"DNS lookup hatası: {e}")
                    
                    logger.info(f"TLS valid_names: {valid_names}")
                    tls_config = ldap3.Tls(
                        validate=ssl.CERT_REQUIRED,
                        ca_certs_file=ca_cert_path,
                        valid_names=valid_names  # Server adresi ve DNS'ten bulunan alternatifler
                    )
                else:
                    # Sertifika yoksa doğrulama yapma
                    tls_config = ldap3.Tls(validate=ssl.CERT_NONE)
            
            server = ldap3.Server(
                f"{config.server}:{config.port}",
                use_ssl=config.use_ssl,
                get_info=ldap3.ALL,
                tls=tls_config
            )
            
            # Bind password'u decrypt et
            bind_password = decrypt_secret(config.bind_password)
            
            conn = ldap3.Connection(
                server,
                user=config.bind_username,
                password=bind_password,
                auto_bind=True
            )
            
            conn.unbind()
            
            return {
                "success": True,
                "message": "AD bağlantısı başarılı"
            }
        except ldap3.core.exceptions.LDAPBindError as e:
            error_msg = str(e)
            logger.error(f"AD connection test failed (LDAPBindError): {error_msg}")
            logger.error(f"AD connection test: Config ID: {config.id}, Server: {config.server}, Port: {config.port}, Username: {config.bind_username}")
            
            # Sertifika CN eşleşme hatası kontrolü
            if "doesn't match any name" in error_msg.lower() or "certificate" in error_msg.lower():
                # Hata mesajından sertifika CN'sini çıkar
                import re
                cn_match = re.search(r"'commonName',\s*'([^']+)'", error_msg)
                if cn_match:
                    cert_cn = cn_match.group(1)
                    logger.warning(f"Sertifika CN'si bulundu: {cert_cn}, ancak valid_names'de yok. DNS lookup başarısız olmuş olabilir.")
                    return {
                        "success": False,
                        "message": f"AD bağlantısı başarısız: Sertifika CN'si ({cert_cn}) ile bağlantı adresi ({config.server}) eşleşmiyor. DNS lookup başarısız olmuş olabilir. Lütfen server adresini hostname (örn: {cert_cn}) olarak girin veya DNS ayarlarını kontrol edin."
                    }
            
            # Daha kullanıcı dostu hata mesajları
            if "invalidCredentials" in error_msg.lower() or "automatic bind not successful" in error_msg.lower():
                return {
                    "success": False,
                    "message": "AD bağlantısı başarısız: Geçersiz kullanıcı adı veya şifre. Şifre çözülemiyor olabilir. Lütfen AD konfigürasyonunu tekrar oluşturun ve şifreyi yeniden girin."
                }
            return {
                "success": False,
                "message": f"AD bağlantısı başarısız: {error_msg}"
            }
        except Exception as e:
            error_msg = str(e)
            logger.error(f"AD connection test failed: {error_msg}")
            return {
                "success": False,
                "message": f"AD bağlantısı başarısız: {error_msg}"
            }
    
    def sync_users(self, config: ADConfig) -> Dict[str, Any]:
        """AD'den kullanıcıları çek ve veritabanına yaz
        
        ÖNEMLİ: Bu fonksiyon grup senkronizasyonundan SONRA çağrılmalıdır!
        Rol önceliği: Önce grup rolleri uygulanır, sonra manuel kullanıcı rolleri korunur.
        """
        if ldap3 is None:
            return {
                "success": False,
                "message": "ldap3 kütüphanesi yüklü değil. Lütfen 'pip install ldap3' komutunu çalıştırın."
            }
        try:
            from app.repositories.ad_group_repository import ADGroupRepository
            
            group_repo = ADGroupRepository(self.db)
            
            # CA sertifikası kontrolü
            ca_cert_path = self._get_ad_ca_cert_path()
            
            # TLS yapılandırması
            tls_config = None
            if config.use_ssl:
                if ca_cert_path:
                    # Sertifika dosyasını parse etmeyi dene (yanlış sertifika kontrolü)
                    try:
                        try:
                            from cryptography import x509
                            from cryptography.hazmat.backends import default_backend
                            with open(ca_cert_path, 'rb') as f:
                                cert_data = f.read()
                            try:
                                # PEM formatında parse et
                                cert_str = cert_data.decode('utf-8', errors='ignore')
                                if 'BEGIN CERTIFICATE' in cert_str or 'BEGIN CERT' in cert_str:
                                    x509.load_pem_x509_certificate(cert_data, default_backend())
                                else:
                                    # DER formatında parse et
                                    x509.load_der_x509_certificate(cert_data, default_backend())
                            except Exception as cert_parse_error:
                                logger.error(f"AD CA sertifikası parse edilemedi (yanlış format veya geçersiz sertifika): {cert_parse_error}")
                                return {
                                    "success": False,
                                    "message": f"AD CA sertifikası geçersiz veya yanlış format. Lütfen geçerli bir sertifika yükleyin. Hata: {str(cert_parse_error)[:200]}"
                                }
                        except ImportError:
                            # cryptography kütüphanesi yok, sertifika parse kontrolü yapılamaz
                            logger.debug("cryptography kütüphanesi yüklü değil, sertifika parse kontrolü atlanıyor")
                    except Exception as cert_check_error:
                        logger.warning(f"AD CA sertifikası kontrolü başarısız: {cert_check_error}")
                        # Sertifika kontrolü başarısız olsa bile devam et (eski sertifika olabilir)
                    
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
            
            bind_password = decrypt_secret(config.bind_password)
            
            try:
                conn = ldap3.Connection(
                    server,
                    user=config.bind_username,
                    password=bind_password,
                    auto_bind=True
                )
            except ldap3.core.exceptions.LDAPBindError as bind_error:
                error_msg = str(bind_error)
                logger.error(f"AD user sync failed (LDAPBindError): {error_msg}")
                if "invalidCredentials" in error_msg.lower():
                    return {
                        "success": False,
                        "message": "AD kullanıcı senkronizasyonu başarısız: Geçersiz kullanıcı adı veya şifre. Lütfen bind username ve password'u kontrol edin."
                    }
                elif "automatic bind not successful" in error_msg.lower():
                    return {
                        "success": False,
                        "message": "AD kullanıcı senkronizasyonu başarısız: Otomatik bağlantı kurulamadı. Kullanıcı adı ve şifreyi kontrol edin."
                    }
                return {
                    "success": False,
                    "message": f"AD kullanıcı senkronizasyonu başarısız: {error_msg}"
                }
            
            # AD'den kullanıcıları çek
            search_filter = "(&(objectClass=user)(objectCategory=person))"
            search_base = config.base_dn
            
            conn.search(
                search_base=search_base,
                search_filter=search_filter,
                search_scope=ldap3.SUBTREE,
                attributes=[
                    'sAMAccountName',
                    'mail',
                    'displayName',
                    'distinguishedName',
                    'userPrincipalName',
                    'memberOf'  # User's group memberships
                ]
            )
            
            synced_count = 0
            updated_count = 0
            
            # AD'deki tüm kullanıcı DN'lerini topla (discovery için)
            ad_user_dns = set()
            
            for entry in conn.entries:
                try:
                    username = str(entry.sAMAccountName) if hasattr(entry, 'sAMAccountName') else None
                    if not username:
                        continue
                    
                    email = str(entry.mail) if hasattr(entry, 'mail') else None
                    display_name = str(entry.displayName) if hasattr(entry, 'displayName') else None
                    distinguished_name = str(entry.distinguishedName) if hasattr(entry, 'distinguishedName') else None
                    # UPN alınırken boş string kontrolü yap - boş string yerine None kullan
                    user_principal_name_raw = str(entry.userPrincipalName) if hasattr(entry, 'userPrincipalName') and entry.userPrincipalName else None
                    user_principal_name = user_principal_name_raw.strip() if user_principal_name_raw and user_principal_name_raw.strip() else None
                    
                    if distinguished_name:
                        ad_user_dns.add(distinguished_name)
                    
                    # Get user's group memberships
                    member_of = []
                    if hasattr(entry, 'memberOf'):
                        if isinstance(entry.memberOf, list):
                            member_of = [str(m) for m in entry.memberOf]
                        else:
                            member_of = [str(entry.memberOf)]
                    
                    # Mevcut kullanıcıyı bul
                    existing_user = None
                    if distinguished_name:
                        existing_user = self.user_repo.get_by_distinguished_name(distinguished_name)
                    
                    # UPN ile arama sadece UPN gerçekten varsa ve boş değilse yapılmalı
                    # Boş string veya None ile arama yapılırsa yanlış kullanıcı bulunabilir
                    if not existing_user and user_principal_name and user_principal_name.strip():
                        existing_user = self.user_repo.get_by_user_principal_name(user_principal_name)
                    
                    if not existing_user:
                        existing_user = self.user_repo.get_by_username(username)
                    
                    # Rol belirleme mantığı: Önce grup rolleri, sonra manuel kullanıcı rolleri
                    if existing_user:
                        # MEVCUT KULLANICI - Hassas alanları şifrele
                        if email:
                            existing_user.encrypted_email = encrypt_secret(email)
                            existing_user.email = None
                        if display_name:
                            existing_user.encrypted_display_name = encrypt_secret(display_name)
                            existing_user.display_name = None
                        if distinguished_name:
                            existing_user.encrypted_distinguished_name = encrypt_secret(distinguished_name)
                            existing_user.distinguished_name = None
                        if username:
                            existing_user.encrypted_sam_account_name = encrypt_secret(username)
                            existing_user.sam_account_name = None
                        if user_principal_name:
                            existing_user.encrypted_user_principal_name = encrypt_secret(user_principal_name)
                            existing_user.user_principal_name = None
                        existing_user.last_sync_at = datetime.utcnow()
                        
                        # Önce grup üyeliklerini güncelle (rolleri belirlemek için gerekli)
                        self._sync_user_groups(existing_user, member_of)
                        self.db.refresh(existing_user)  # Grup üyeliklerini yüklemek için refresh
                        
                        # 1. ÖNCE GRUP ROLLERİNİ UYGULA
                        # Kullanıcının üye olduğu grupların rollerini kontrol et
                        group_role = self._determine_role_from_groups(existing_user, group_repo)
                        
                        # Rol önceliği mantığı:
                        # - Önce grup rollerine göre rol belirlenir
                        # - Eğer kullanıcının mevcut rolü NONE ise, grup rolü uygulanır
                        # - Eğer kullanıcının mevcut rolü grup rolünden farklıysa:
                        #   * Grup ADMIN ise -> Kullanıcı ADMIN olur (grup öncelikli)
                        #   * Grup CUSTOMER ve kullanıcı ADMIN ise -> Kullanıcı ADMIN kalır (manuel override korunur)
                        #   * Grup CUSTOMER ve kullanıcı CUSTOMER ise -> CUSTOMER kalır
                        if group_role:
                            if existing_user.user_role == ADUserRole.NONE:
                                # Kullanıcı rolü NONE ise, grup rolünü uygula
                                existing_user.user_role = ADUserRole.ADMIN if group_role == ADGroupRole.ADMIN else ADUserRole.CUSTOMER
                            elif group_role == ADGroupRole.ADMIN:
                                # Grup ADMIN ise, kullanıcı mutlaka ADMIN olmalı (grup öncelikli)
                                existing_user.user_role = ADUserRole.ADMIN
                            # Grup CUSTOMER ve kullanıcı ADMIN ise -> Kullanıcı ADMIN kalır (manuel override)
                            # Grup CUSTOMER ve kullanıcı CUSTOMER ise -> Zaten CUSTOMER, değişiklik yok
                        # Eğer grup rolü yoksa (NONE), mevcut kullanıcı rolü korunur
                        
                        self.user_repo.update(existing_user)
                        updated_count += 1
                    else:
                        # YENİ KULLANICI - Önce NONE, sonra grup rolleri uygulanır
                        new_user = ADUser(
                            username=username,
                            email=email,
                            display_name=display_name,
                            distinguished_name=distinguished_name,
                            sam_account_name=username,
                            user_principal_name=user_principal_name,
                            user_role=ADUserRole.NONE,  # Başlangıçta NONE
                            is_active=True,
                            last_sync_at=datetime.utcnow()
                        )
                        self.user_repo.create(new_user)
                        self.db.refresh(new_user)
                        
                        # Grup üyeliklerini güncelle
                        self._sync_user_groups(new_user, member_of)
                        self.db.refresh(new_user)  # Grup üyeliklerini yüklemek için refresh
                        
                        # Grup rollerine göre rol belirle
                        group_role = self._determine_role_from_groups(new_user, group_repo)
                        if group_role:
                            if group_role == ADGroupRole.ADMIN:
                                new_user.user_role = ADUserRole.ADMIN
                            elif group_role == ADGroupRole.CUSTOMER:
                                new_user.user_role = ADUserRole.CUSTOMER
                            self.user_repo.update(new_user)
                        
                        # Yeni kullanıcı için grup host permissions'larını al
                        self._apply_group_host_permissions_to_new_user(new_user)
                        
                        synced_count += 1
                except Exception as e:
                    logger.warning(f"Failed to process AD user entry: {e}")
                    continue
            
            # Discovery: AD'de olmayan ama DB'de olan kullanıcıları bul ve sil
            deleted_count = self._remove_missing_users(ad_user_dns)
            
            conn.unbind()
            
            return {
                "success": True,
                "message": f"AD kullanıcıları senkronize edildi. {synced_count} yeni, {updated_count} güncellendi, {deleted_count} silindi.",
                "synced_count": synced_count,
                "updated_count": updated_count,
                "deleted_count": deleted_count
            }
        except Exception as e:
            logger.error(f"AD user sync failed: {e}")
            return {
                "success": False,
                "message": f"AD kullanıcı senkronizasyonu başarısız: {str(e)}"
            }
    
    def get_all_users(self) -> List[ADUser]:
        """Tüm AD kullanıcılarını getir"""
        return self.user_repo.get_all()
    
    def update_user_role(self, user_id: int, role: ADUserRole) -> Optional[ADUser]:
        """Kullanıcı rolünü güncelle"""
        return self.user_repo.update_role(user_id, role)
    
    def _sync_user_groups(self, user: ADUser, member_of_dns: List[str]):
        """Kullanıcının grup üyeliklerini senkronize et"""
        try:
            from app.repositories.ad_group_repository import ADGroupRepository
            group_repo = ADGroupRepository(self.db)
            
            # Mevcut grup üyeliklerini temizle
            user.groups.clear()
            self.db.commit()
            
            # Yeni grup üyeliklerini ekle
            for group_dn in member_of_dns:
                group = group_repo.get_by_distinguished_name(group_dn)
                if group:
                    user.groups.append(group)
            
            self.db.commit()
            self.db.refresh(user)
        except Exception as e:
            logger.warning(f"Failed to sync user groups for {user.username}: {e}")
    
    def _determine_role_from_groups(self, user: ADUser, group_repo) -> Optional[ADGroupRole]:
        """Kullanıcının üye olduğu gruplardan rol belirle
        
        Öncelik sırası: ADMIN > CUSTOMER > NONE
        Eğer kullanıcı hem ADMIN hem CUSTOMER grubuna üyeyse, ADMIN önceliklidir.
        """
        if not user.groups:
            return None
        
        has_admin_group = False
        has_customer_group = False
        
        for group in user.groups:
            if group.group_role == ADGroupRole.ADMIN:
                has_admin_group = True
            elif group.group_role == ADGroupRole.CUSTOMER:
                has_customer_group = True
        
        if has_admin_group:
            return ADGroupRole.ADMIN
        elif has_customer_group:
            return ADGroupRole.CUSTOMER
        
        return None
    
    def _apply_group_host_permissions_to_new_user(self, user: ADUser):
        """Yeni kullanıcı için grup host permissions'larını uygula"""
        try:
            from app.models.host_permissions import ADUserHostPermissions, ADGroupHostPermissions
            
            # Kullanıcının zaten host permissions'ı varsa, işlem yapma
            existing_permissions = self.db.query(ADUserHostPermissions).filter(
                ADUserHostPermissions.ad_user_id == user.id
            ).first()
            
            if existing_permissions:
                return
            
            # Grup host permissions'larını topla
            console_permission = False
            power_permission = False
            iso_permission = False
            snapshot_permission = False
            
            if user.groups:
                for group in user.groups:
                    group_perm = self.db.query(ADGroupHostPermissions).filter(
                        ADGroupHostPermissions.ad_group_id == group.id
                    ).first()
                    if group_perm:
                        console_permission = console_permission or group_perm.console_permission
                        power_permission = power_permission or group_perm.power_permission
                        iso_permission = iso_permission or group_perm.iso_permission
                        snapshot_permission = snapshot_permission or group_perm.snapshot_permission
            
            # Eğer grup yetkileri varsa, kullanıcıya uygula
            if console_permission or power_permission or iso_permission or snapshot_permission:
                user_permissions = ADUserHostPermissions(
                    ad_user_id=user.id,
                    console_permission=console_permission,
                    power_permission=power_permission,
                    iso_permission=iso_permission,
                    snapshot_permission=snapshot_permission,
                )
                self.db.add(user_permissions)
                self.db.commit()
                
                logger.info(
                    f"Applied group host permissions to new user {user.username}",
                    user_id=user.id,
                    username=user.username,
                    console_permission=console_permission,
                    power_permission=power_permission,
                    iso_permission=iso_permission,
                    snapshot_permission=snapshot_permission,
                )
        except Exception as e:
            logger.warning(f"Failed to apply group host permissions to new user {user.username}: {e}")
            # Hata olsa bile devam et
    
    def _remove_missing_users(self, ad_user_dns: set) -> int:
        """AD'de olmayan ama DB'de olan kullanıcıları bul ve sil"""
        try:
            from app.core.audit import AuditService
            
            # DB'deki tüm kullanıcıları al (aktif olanlar)
            all_db_users = self.user_repo.get_all()
            
            deleted_count = 0
            audit_service = AuditService()
            
            for db_user in all_db_users:
                # Eğer kullanıcının DN'si AD'de yoksa ve DN'si varsa, sil
                if db_user.distinguished_name and db_user.distinguished_name not in ad_user_dns:
                    # Kullanıcıyı sil
                    username = db_user.username
                    self.user_repo.delete(db_user.id)
                    
                    # Audit log
                    audit_service.log_action(
                        db=self.db,
                        user_id=None,  # Sistem tarafından
                        action="ad_user_deleted_by_sync",
                        resource_type="ad_user",
                        resource_id=str(db_user.id),
                        details={
                            "username": username,
                            "message": f"Sistem tarafından {username} kullanıcısı silindi",
                        },
                    )
                    
                    deleted_count += 1
                    logger.info(f"AD'de bulunamayan kullanıcı silindi: {username}")
            
            return deleted_count
        except Exception as e:
            logger.error(f"Failed to remove missing users: {e}")
            return 0
    
    def sync_groups(self, config: ADConfig) -> Dict[str, Any]:
        """AD'den grupları senkronize et"""
        return self.group_service.sync_groups(config)
    
    def sync_all(self, config: ADConfig) -> Dict[str, Any]:
        """Önce grupları, sonra kullanıcıları senkronize et
        
        ÖNEMLİ: Bu fonksiyon hem grupları hem kullanıcıları senkronize eder.
        Önce gruplar senkronize edilir, sonra kullanıcılar (grup rolleri uygulanır).
        """
        result = {
            "success": True,
            "message": "",
            "groups": {},
            "users": {}
        }
        
        # 1. ÖNCE GRUPLARI SENKRONİZE ET
        groups_result = self.sync_groups(config)
        result["groups"] = groups_result
        
        if not groups_result.get("success"):
            result["success"] = False
            result["message"] = f"Grup senkronizasyonu başarısız: {groups_result.get('message')}"
            return result
        
        # 2. SONRA KULLANICILARI SENKRONİZE ET (grup rolleri uygulanır)
        users_result = self.sync_users(config)
        result["users"] = users_result
        
        if not users_result.get("success"):
            result["success"] = False
            result["message"] = f"Kullanıcı senkronizasyonu başarısız: {users_result.get('message')}"
            return result
        
        # 3. KULLANICILAR EKLENDİKTEN SONRA GRUP ÜYELERİNİ YENİDEN SENKRONİZE ET
        # (Çünkü grup senkronizasyonu sırasında kullanıcılar henüz DB'de olmayabilir)
        try:
            self.group_service.resync_all_group_members(config)
            logger.info("Grup üyeleri yeniden senkronize edildi")
        except Exception as e:
            logger.warning(f"Grup üyeleri yeniden senkronize edilirken hata oluştu: {e}")
            # Bu hata kritik değil, devam et
        
        result["message"] = f"Senkronizasyon tamamlandı. Gruplar: {groups_result.get('synced_count', 0)} yeni, {groups_result.get('updated_count', 0)} güncellendi, {groups_result.get('deleted_count', 0)} silindi. Kullanıcılar: {users_result.get('synced_count', 0)} yeni, {users_result.get('updated_count', 0)} güncellendi, {users_result.get('deleted_count', 0)} silindi."
        
        return result

