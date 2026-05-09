import logging
import logging.handlers
import socket
import os
import re
from datetime import datetime
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session
from app.models.audit import AuditLog
from app.models.admin_audit import AdminAuditLog
from app.models.customer_audit import CustomerAuditLog
from app.models.user import User, UserRole
from app.models.iam_settings import IAMSettings
from app.repositories.ad_repository import ADUserRepository
from app.core.logging import get_logger
from app.core.config import settings

logger = get_logger(__name__)

# Syslog handler singleton
_syslog_handler = None

def _get_app_name_for_path() -> str:
    """APP_NAME'i path-friendly hale getir (lowercase, boşlukları tire ile değiştir)"""
    app_name = os.getenv('SYSLOG_APP_NAME', settings.APP_NAME)
    # Path-friendly: lowercase, boşlukları tire ile değiştir, özel karakterleri temizle
    app_name = app_name.lower()
    app_name = re.sub(r'[^a-z0-9]+', '-', app_name)  # Özel karakterleri tire ile değiştir
    app_name = re.sub(r'-+', '-', app_name)  # Çoklu tire'leri tek tire yap
    app_name = app_name.strip('-')  # Baş/son tire'leri temizle
    return app_name or 'datacop'  # Fallback

def _is_syslog_enabled(db: Session) -> bool:
    """IAMSettings'ten syslog enabled durumunu kontrol et"""
    try:
        setting = db.query(IAMSettings).filter(IAMSettings.key == "syslog_enabled").first()
        if setting:
            return setting.get_typed_value() if hasattr(setting, 'get_typed_value') else (setting.value.lower() in ("true", "1", "yes", "on") if setting.value else False)
        # Default: enabled
        return True
    except Exception as e:
        logger.debug(f"Failed to check syslog enabled status: {e}")
        # Default: enabled
        return True

def _get_syslog_handler(db: Session):
    """Syslog handler oluştur - environment variable'lardan veya default değerlerle"""
    global _syslog_handler
    
    # Syslog enabled kontrolü
    if not _is_syslog_enabled(db):
        return None
    
    if _syslog_handler is None:
        try:
            # Syslog adresi (environment variable veya default)
            syslog_address = os.getenv('SYSLOG_ADDRESS', '/dev/log')
            
            # Sadece Unix socket kullan (UDP yok)
            if not syslog_address.startswith('/'):
                logger.warning(f"Invalid syslog address: {syslog_address}. Only Unix socket paths are supported (e.g., /dev/log)")
                _syslog_handler = None
                return None
            
            # Unix domain socket
            try:
                # Socket'in var olup olmadığını kontrol et
                if os.path.exists(syslog_address):
                    _syslog_handler = logging.handlers.SysLogHandler(address=syslog_address)
                else:
                    raise FileNotFoundError(f"Unix socket {syslog_address} not found")
            except (OSError, socket.error, FileNotFoundError) as e:
                logger.warning(f"Failed to connect to Unix socket {syslog_address}: {e}")
                _syslog_handler = None
                return None
            
            if _syslog_handler is None:
                return None
            
            # Facility ayarla (local0-local7)
            facility = int(os.getenv('SYSLOG_FACILITY', '16'))  # local0 = 16
            _syslog_handler.setLevel(logging.INFO)
            _syslog_handler.facility = facility
            
            # Format
            formatter = logging.Formatter(
                fmt='%(name)s[%(process)d]: %(message)s',
                datefmt='%b %d %H:%M:%S'
            )
            _syslog_handler.setFormatter(formatter)
            
            app_name = _get_app_name_for_path()
            logger.info(f"Syslog handler initialized: {syslog_address}, facility={facility}, app_name={app_name}")
        except Exception as e:
            logger.warning(f"Failed to initialize syslog handler: {e}", exc_info=True)
            _syslog_handler = None
    return _syslog_handler

def _reset_syslog_handler():
    """Syslog handler'ı sıfırla (ayar değiştiğinde)"""
    global _syslog_handler
    if _syslog_handler:
        try:
            _syslog_handler.close()
        except:
            pass
    _syslog_handler = None

def _log_to_syslog(
    db: Session,
    user_id: Optional[int],
    username: Optional[str],
    action: str,
    resource_type: str,
    resource_id: Optional[str],
    ip_address: Optional[str],
    user_agent: Optional[str],
    user_role: Optional[str],
    details: Optional[Dict[str, Any]] = None
):
    """Audit log'u syslog'a yaz - hata durumunda sessizce devam et"""
    try:
        handler = _get_syslog_handler(db)
        if handler is None:
            return
        
        # Handler'ın bağlı olup olmadığını kontrol et
        if not hasattr(handler, 'socket') or handler.socket is None:
            # Handler bağlı değilse yeniden bağlanmayı dene
            try:
                if hasattr(handler, '_connect_unixsocket'):
                    handler._connect_unixsocket(handler.address)
                elif hasattr(handler, 'createSocket'):
                    handler.createSocket()
            except Exception as conn_error:
                logger.debug(f"Failed to reconnect syslog handler: {conn_error}")
                return
        
        # JSON formatında syslog mesajı
        import json
        syslog_data = {
            "type": "audit_log",
            "user_id": user_id,
            "username": username,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "ip_address": ip_address,
            "user_agent": user_agent,
            "user_role": user_role,
            "timestamp": datetime.utcnow().isoformat(),
            "details": details or {}
        }
        
        message = json.dumps(syslog_data, ensure_ascii=False)
        
        # Program name'i al (rsyslog'da $programname olarak kullanılacak)
        app_name = _get_app_name_for_path()
        
        # Syslog'a yaz (name parametresi rsyslog'da $programname olarak parse edilir)
        try:
            handler.emit(logging.LogRecord(
                name=app_name,  # Bu değer rsyslog'da $programname olacak
                level=logging.INFO,
                pathname='',
                lineno=0,
                msg=message,
                args=(),
                exc_info=None
            ))
        except (OSError, socket.error, FileNotFoundError) as emit_error:
            # Socket hatası - handler'ı sıfırla ve bir sonraki seferde yeniden oluşturulsun
            logger.debug(f"Failed to emit syslog message: {emit_error}")
            _reset_syslog_handler()
    except Exception as e:
        # Syslog hatası audit log işlemini engellemesin
        logger.debug(f"Failed to write to syslog: {e}")


class AuditService:
    """Audit log servisi - Admin ve Customer logları ayrı tablolara yazılır"""
    
    @staticmethod
    def _get_user_role(db: Session, user_id: Optional[int], username: Optional[str] = None) -> Optional[str]:
        """Kullanıcının rolünü belirle"""
        if user_id:
            # Normal kullanıcı
            user = db.query(User).filter(User.id == user_id).first()
            if user:
                return user.role.value.lower()
        elif username:
            # AD kullanıcısı
            ad_repo = ADUserRepository(db)
            ad_user = ad_repo.get_by_username(username)
            if ad_user:
                return ad_user.user_role.value.lower()
        return None
    
    @staticmethod
    def log_action(
        db,
        user_id: Optional[int],
        action: str,
        resource_type: str,
        resource_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Optional[AuditLog]:
        """İşlem loglama - Admin ve Customer logları ayrı tablolara yazılır (şifreli)"""
        try:
            from app.core.security import encrypt_json, encrypt_secret
            
            # Kullanıcının rolünü belirle
            username = details.get('username') if details else None
            user_role = AuditService._get_user_role(db, user_id, username)
            
            # Verileri şifrele
            encrypted_details = None
            encrypted_ip_address = None
            encrypted_user_agent = None
            
            if details is not None:
                encrypted_details = encrypt_json(details) or None
            if ip_address:
                encrypted_ip_address = encrypt_secret(ip_address)
            if user_agent:
                encrypted_user_agent = encrypt_secret(user_agent)
            
            # Audit log objesi oluştur (şifreli alanlar ile)
            audit_data = {
                'user_id': user_id,
                'action': action,
                'resource_type': resource_type,
                'resource_id': resource_id,
                'details': None,  # Artık kullanılmıyor, backward compatibility için None
                'encrypted_details': encrypted_details,
                'ip_address': None,  # Artık kullanılmıyor, backward compatibility için None
                'encrypted_ip_address': encrypted_ip_address,
                'user_agent': None,  # Artık kullanılmıyor, backward compatibility için None
                'encrypted_user_agent': encrypted_user_agent,
                'timestamp': datetime.utcnow(),
            }
            
            # Role göre uygun tabloya yaz
            if user_role == 'admin':
                admin_log = AdminAuditLog(**audit_data)
                db.add(admin_log)
                db.commit()
                db.refresh(admin_log)
                logger.info(
                    "admin_audit_log_created",
                    user_id=user_id,
                    action=action,
                    resource_type=resource_type,
                    resource_id=resource_id,
                )
                # Syslog'a yaz (şifrelenmemiş verilerle)
                _log_to_syslog(
                    db=db,
                    user_id=user_id,
                    username=username,
                    action=action,
                    resource_type=resource_type,
                    resource_id=resource_id,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    user_role=user_role,
                    details=details
                )
                # Backward compatibility için AuditLog objesi döndür (ama admin tablosuna yazıldı)
                return AuditLog(**audit_data)
            elif user_role == 'customer':
                customer_log = CustomerAuditLog(**audit_data)
                db.add(customer_log)
                db.commit()
                db.refresh(customer_log)
                logger.info(
                    "customer_audit_log_created",
                    user_id=user_id,
                    action=action,
                    resource_type=resource_type,
                    resource_id=resource_id,
                )
                # Syslog'a yaz (şifrelenmemiş verilerle)
                _log_to_syslog(
                    db=db,
                    user_id=user_id,
                    username=username,
                    action=action,
                    resource_type=resource_type,
                    resource_id=resource_id,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    user_role=user_role,
                    details=details
                )
                # Backward compatibility için AuditLog objesi döndür (ama customer tablosuna yazıldı)
                return AuditLog(**audit_data)
            else:
                # Role belirlenemezse admin tablosuna yaz (default)
                admin_log = AdminAuditLog(**audit_data)
                db.add(admin_log)
                db.commit()
                db.refresh(admin_log)
                logger.info(
                    "admin_audit_log_created",
                    user_id=user_id,
                    action=action,
                    resource_type=resource_type,
                    resource_id=resource_id,
                )
                # Syslog'a yaz (şifrelenmemiş verilerle)
                _log_to_syslog(
                    db=db,
                    user_id=user_id,
                    username=username,
                    action=action,
                    resource_type=resource_type,
                    resource_id=resource_id,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    user_role=user_role,
                    details=details
                )
                return AuditLog(**audit_data)
        except Exception as e:
            # Audit log hatası işlemi engellemesin
            logger.warning(f"Audit log failed: {e}", exc_info=True)
            db.rollback()
            return None
    
    @staticmethod
    def reset_syslog_handler():
        """Syslog handler'ı sıfırla (ayar değiştiğinde)"""
        _reset_syslog_handler()

