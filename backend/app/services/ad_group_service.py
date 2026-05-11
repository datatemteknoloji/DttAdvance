from sqlalchemy.orm import Session
from typing import List, Dict, Any, Optional
from datetime import datetime
import os
import ssl
from app.models.ad_group import ADGroup, ADGroupRole
from app.models.ad_user import ADUser, ADUserRole
from app.models.ad_config import ADConfig
from app.repositories.ad_group_repository import ADGroupRepository
from app.repositories.ad_repository import ADUserRepository
from app.core.logging import get_logger
try:
    import ldap3
except ImportError:
    ldap3 = None

logger = get_logger(__name__)

# CA sertifikası yolu (production'da otomatik mount edilir)
AD_CA_CERT_PATH = "/app/certs/ad-ca.pem"


class ADGroupService:
    def __init__(self, db: Session):
        self.db = db
        self.group_repo = ADGroupRepository(db)
        self.user_repo = ADUserRepository(db)
    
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
    
    def sync_groups(self, config: ADConfig) -> Dict[str, Any]:
        """AD'den grupları çek ve veritabanına yaz"""
        if ldap3 is None:
            return {
                "success": False,
                "message": "ldap3 kütüphanesi yüklü değil. Lütfen 'pip install ldap3' komutunu çalıştırın."
            }
        try:
            from app.core.security import decrypt_secret
            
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
                logger.error(f"AD group sync failed (LDAPBindError): {error_msg}")
                if "invalidCredentials" in error_msg.lower():
                    return {
                        "success": False,
                        "message": "AD grup senkronizasyonu başarısız: Geçersiz kullanıcı adı veya şifre. Lütfen bind username ve password'u kontrol edin."
                    }
                elif "automatic bind not successful" in error_msg.lower():
                    return {
                        "success": False,
                        "message": "AD grup senkronizasyonu başarısız: Otomatik bağlantı kurulamadı. Kullanıcı adı ve şifreyi kontrol edin."
                    }
                return {
                    "success": False,
                    "message": f"AD grup senkronizasyonu başarısız: {error_msg}"
                }
            
            # AD'den grupları çek
            search_filter = "(&(objectClass=group)(objectCategory=group))"
            search_base = config.base_dn
            
            conn.search(
                search_base=search_base,
                search_filter=search_filter,
                search_scope=ldap3.SUBTREE,
                attributes=[
                    'sAMAccountName',
                    'distinguishedName',
                    'member'  # Group members (DN list)
                ]
            )
            
            synced_count = 0
            updated_count = 0
            
            # AD'deki tüm grup DN'lerini topla (discovery için)
            ad_group_dns = set()
            
            for entry in conn.entries:
                try:
                    group_name = str(entry.sAMAccountName) if hasattr(entry, 'sAMAccountName') else None
                    if not group_name:
                        continue
                    
                    distinguished_name = str(entry.distinguishedName) if hasattr(entry, 'distinguishedName') else None
                    sam_account_name = group_name
                    
                    if distinguished_name:
                        ad_group_dns.add(distinguished_name)
                    
                    # Mevcut grubu bul
                    existing_group = None
                    if distinguished_name:
                        existing_group = self.group_repo.get_by_distinguished_name(distinguished_name)
                    
                    if not existing_group:
                        existing_group = self.group_repo.get_by_group_name(group_name)
                    
                    if existing_group:
                        # MEVCUT GRUP - Rolü koru, diğer bilgileri güncelle
                        existing_group.sam_account_name = sam_account_name
                        existing_group.distinguished_name = distinguished_name
                        existing_group.last_sync_at = datetime.utcnow()
                        self.group_repo.update(existing_group)
                        updated_count += 1
                    else:
                        # YENİ GRUP - NONE olarak başlat
                        new_group = ADGroup(
                            group_name=group_name,
                            distinguished_name=distinguished_name,
                            sam_account_name=sam_account_name,
                            group_role=ADGroupRole.NONE,
                            is_active=True,
                            last_sync_at=datetime.utcnow()
                        )
                        self.group_repo.create(new_group)
                        synced_count += 1
                    
                    # Grup üyelerini senkronize et
                    if distinguished_name:
                        self._sync_group_members(conn, existing_group or new_group, distinguished_name)
                        
                except Exception as e:
                    logger.warning(f"Failed to process AD group entry: {e}")
                    continue
            
            # Discovery: AD'de olmayan ama DB'de olan grupları bul ve sil
            deleted_count = self._remove_missing_groups(ad_group_dns)
            
            conn.unbind()
            
            return {
                "success": True,
                "message": f"AD grupları senkronize edildi. {synced_count} yeni, {updated_count} güncellendi, {deleted_count} silindi.",
                "synced_count": synced_count,
                "updated_count": updated_count,
                "deleted_count": deleted_count
            }
        except Exception as e:
            logger.error(f"AD group sync failed: {e}")
            return {
                "success": False,
                "message": f"AD grup senkronizasyonu başarısız: {str(e)}"
            }
    
    def _sync_group_members(self, conn: Any, group: ADGroup, group_dn: str):
        """Grup üyelerini senkronize et"""
        try:
            logger.debug(f"Syncing members for group: {group.group_name} (DN: {group_dn})")
            
            # Grup üyelerini çek
            conn.search(
                search_base=group_dn,
                search_filter="(objectClass=group)",
                search_scope=ldap3.BASE,
                attributes=['member']
            )
            
            if not conn.entries:
                logger.warning(f"No entries found for group {group.group_name} with DN {group_dn}")
                return
            
            entry = conn.entries[0]
            member_dns = []
            if hasattr(entry, 'member'):
                member_values = entry.member
                # LDAP3 Attribute objesi - values property'sini kullan
                if hasattr(member_values, 'values'):
                    # Attribute objesi - values listesini al
                    member_dns = [str(m) for m in member_values.values]
                elif isinstance(member_values, list):
                    # Direkt liste
                    member_dns = [str(m) for m in member_values]
                elif isinstance(member_values, str):
                    # Tek bir string
                    member_dns = [member_values]
                else:
                    # Diğer durumlarda string'e çevir
                    member_dns = [str(member_values)]
            
            logger.debug(f"Found {len(member_dns)} member DNs for group {group.group_name}: {member_dns}")
            
            # Mevcut üyeleri temizle
            group.members.clear()
            self.db.commit()
            
            # Yeni üyeleri ekle
            added_count = 0
            for member_dn in member_dns:
                # DN'den kullanıcıyı bul
                user = self.user_repo.get_by_distinguished_name(member_dn)
                if user:
                    group.members.append(user)
                    added_count += 1
                    logger.debug(f"Added user {user.username} to group {group.group_name}")
                else:
                    logger.warning(f"User not found in DB for DN: {member_dn}")
            
            self.db.commit()
            self.db.refresh(group)
            logger.info(f"Successfully synced {added_count} members for group {group.group_name}")
            
        except Exception as e:
            logger.error(f"Failed to sync group members for {group.group_name}: {e}", exc_info=True)
    
    def update_group_role(self, group_id: int, role: ADGroupRole) -> Optional[ADGroup]:
        """Grup rolünü güncelle ve içindeki tüm kullanıcıların rollerini de güncelle
        
        Kullanıcıların rolleri, tüm gruplarına bakarak belirlenir (ADMIN > CUSTOMER > NONE önceliği ile)
        """
        from app.models.ad_user import ADUserRole
        
        group = self.group_repo.update_role(group_id, role)
        
        if not group:
            return None

        if role == ADGroupRole.NONE:
            from app.services.host_target_service import HostTargetService

            HostTargetService(self.db).clear_ad_group_host_rbac(group_id)
        
        # Grubun tüm üyelerinin rollerini güncelle
        # Her kullanıcının rolü, tüm gruplarına bakarak belirlenir
        for member in group.members:
            # Kullanıcının tüm gruplarına bakarak en yüksek öncelikli rolü belirle
            highest_role = None
            
            # Tüm grupları kontrol et
            if member.groups:
                for user_group in member.groups:
                    if user_group.group_role == ADGroupRole.ADMIN:
                        highest_role = ADUserRole.ADMIN
                        break  # ADMIN en yüksek öncelikli, daha fazla kontrol etmeye gerek yok
                    elif user_group.group_role == ADGroupRole.CUSTOMER:
                        if highest_role != ADUserRole.ADMIN:  # ADMIN değilse CUSTOMER'ı kaydet
                            highest_role = ADUserRole.CUSTOMER
            
            if highest_role:
                new_role = highest_role
            elif highest_role is None and all(
                g.group_role == ADGroupRole.NONE for g in (member.groups or [])
            ):
                new_role = ADUserRole.NONE
            else:
                continue

            self.user_repo.update_role(member.id, new_role)
        
        self.db.commit()
        self.db.refresh(group)
        
        return group
    
    def get_all_groups(self) -> List[ADGroup]:
        """Tüm AD gruplarını getir"""
        return self.group_repo.get_all()
    
    def get_group_members(self, group_id: int) -> List[ADUser]:
        """Grup üyelerini getir"""
        return self.group_repo.get_members(group_id)
    
    def get_user_groups(self, user_id: int) -> List[ADGroup]:
        """Kullanıcının üye olduğu grupları getir"""
        return self.group_repo.get_user_groups(user_id)
    
    def resync_all_group_members(self, config: ADConfig):
        """Tüm grupların üyelerini yeniden senkronize et (kullanıcılar eklendikten sonra)"""
        if ldap3 is None:
            return
        
        try:
            from app.core.security import decrypt_secret
            
            # CA sertifikası kontrolü
            ca_cert_path = self._get_ad_ca_cert_path()
            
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
            
            bind_password = decrypt_secret(config.bind_password)
            
            try:
                conn = ldap3.Connection(
                    server,
                    user=config.bind_username,
                    password=bind_password,
                    auto_bind=True
                )
            except Exception as bind_error:
                logger.error(f"Failed to connect for group members resync: {bind_error}")
                return
            
            # Tüm grupları al
            all_groups = self.group_repo.get_all()
            logger.info(f"Resyncing members for {len(all_groups)} groups")
            
            for group in all_groups:
                if group.distinguished_name:
                    try:
                        self._sync_group_members(conn, group, group.distinguished_name)
                    except Exception as e:
                        logger.error(f"Failed to resync members for group {group.group_name}: {e}", exc_info=True)
                        continue
                else:
                    logger.warning(f"Group {group.group_name} has no distinguished_name, skipping member sync")
            
            conn.unbind()
        except Exception as e:
            logger.error(f"Failed to resync group members: {e}")
    
    def _remove_missing_groups(self, ad_group_dns: set) -> int:
        """AD'de olmayan ama DB'de olan grupları bul ve sil"""
        try:
            from app.core.audit import AuditService
            
            # DB'deki tüm grupları al
            all_db_groups = self.group_repo.get_all()
            
            deleted_count = 0
            audit_service = AuditService()
            
            for db_group in all_db_groups:
                # Eğer grubun DN'si AD'de yoksa ve DN'si varsa, sil
                if db_group.distinguished_name and db_group.distinguished_name not in ad_group_dns:
                    # Grubu sil
                    group_name = db_group.group_name
                    self.group_repo.delete(db_group.id)
                    
                    # Audit log
                    audit_service.log_action(
                        db=self.db,
                        user_id=None,  # Sistem tarafından
                        action="ad_group_deleted_by_sync",
                        resource_type="ad_group",
                        resource_id=str(db_group.id),
                        details={
                            "group_name": group_name,
                            "message": f"Sistem tarafından {group_name} grubu silindi",
                        },
                    )
                    
                    deleted_count += 1
                    logger.info(f"AD'de bulunamayan grup silindi: {group_name}")
            
            return deleted_count
        except Exception as e:
            logger.error(f"Failed to remove missing groups: {e}")
            return 0

