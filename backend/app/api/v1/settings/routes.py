from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.dependencies import get_current_user, get_current_admin, get_current_root_user
from app.models.user import User, UserRole
from app.core.security import get_password_hash, get_encryption_key
from app.core.audit import AuditService
from app.core.logging import get_logger
from app.core.secret_manager import get_master_key, encrypt_secret_with_master_key
from app.services.session_service import SessionService
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.models.iam_settings import IAMSettings
from app.core.config import settings as app_settings
from app.core.json_file_settings_defaults import DEFAULT_DASHBOARD_REFRESH_INTERVAL_MINUTES
from app.api.websocket.connection_manager import connection_manager
from app.models.ad_user import ADUser
from app.models.encryption_key import EncryptionKey
from app.services.key_management_service import KeyManagementService
from app.repositories.encryption_key_repository import EncryptionKeyRepository
from typing import Optional, List
from datetime import datetime
import os
import json
import subprocess
import shutil
import tempfile

logger = get_logger(__name__)

# Cryptography için optional import
try:
    from cryptography import x509
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives import serialization
    from cryptography.x509 import NameOID
    CRYPTOGRAPHY_AVAILABLE = True
except ImportError:
    CRYPTOGRAPHY_AVAILABLE = False
    logger.warning("cryptography kütüphanesi yüklü değil, sertifika detayları devre dışı")

router = APIRouter(tags=["settings"])


def verify_certificate_key_match(cert_path: str, key_path: str) -> bool:
    """
    Private key ile sertifika uyumunu kontrol et (modulus hash karşılaştırması)
    
    Args:
        cert_path: Sertifika dosyası yolu
        key_path: Private key dosyası yolu
    
    Returns:
        True if certificate and key match, False otherwise
    
    Raises:
        Exception: OpenSSL komutları başarısız olursa
    """
    try:
        # Sertifika modulus hash'ini al
        cert_cmd = [
            "openssl", "x509",
            "-noout", "-modulus",
            "-in", cert_path
        ]
        cert_result = subprocess.run(
            cert_cmd,
            capture_output=True,
            text=True,
            check=True
        )
        cert_modulus = cert_result.stdout.strip()
        
        # Private key modulus hash'ini al (RSA için)
        key_cmd_rsa = [
            "openssl", "rsa",
            "-noout", "-modulus",
            "-in", key_path
        ]
        key_result_rsa = subprocess.run(
            key_cmd_rsa,
            capture_output=True,
            text=True,
            check=False  # RSA değilse hata verebilir
        )
        
        if key_result_rsa.returncode == 0:
            # RSA key
            key_modulus = key_result_rsa.stdout.strip()
            return cert_modulus == key_modulus
        
        # EC key için kontrol (ECDSA)
        key_cmd_ec = [
            "openssl", "ec",
            "-noout", "-pubout",
            "-in", key_path
        ]
        key_result_ec = subprocess.run(
            key_cmd_ec,
            capture_output=True,
            text=True,
            check=False
        )
        
        if key_result_ec.returncode == 0:
            # EC key - public key'i çıkar ve sertifikadaki public key ile karşılaştır
            ec_pub_key = key_result_ec.stdout.strip()
            
            # Sertifikadan public key'i çıkar
            cert_pub_cmd = [
                "openssl", "x509",
                "-noout", "-pubkey",
                "-in", cert_path
            ]
            cert_pub_result = subprocess.run(
                cert_pub_cmd,
                capture_output=True,
                text=True,
                check=True
            )
            cert_pub_key = cert_pub_result.stdout.strip()
            
            return ec_pub_key == cert_pub_key
        
        # Ne RSA ne EC - hata
        logger.error(f"Private key formatı tanınamadı: {key_path}")
        return False
        
    except subprocess.CalledProcessError as e:
        logger.error(f"OpenSSL komutu başarısız: {e.stderr}")
        raise Exception(f"Private key-sertifika uyumu kontrolü başarısız: {e.stderr}")
    except Exception as e:
        logger.error(f"Private key-sertifika uyumu kontrolü hatası: {str(e)}")
        raise


class ChangePasswordRequest(BaseModel):
    new_password: str


class RefreshIntervalRequest(BaseModel):
    interval_minutes: int


class RefreshIntervalResponse(BaseModel):
    interval_minutes: int


# Settings file path - use resolved path from config
def get_settings_file():
    """Get or create settings file"""
    from app.core.config import settings
    settings_file = settings.resolved_settings_file
    if not os.path.exists(settings_file):
        os.makedirs(os.path.dirname(settings_file), exist_ok=True)
        default_settings = {
            "dashboard_refresh_interval_minutes": DEFAULT_DASHBOARD_REFRESH_INTERVAL_MINUTES,
            "vm_list_refresh_interval_minutes": 5,
        }
        with open(settings_file, 'w') as f:
            json.dump(default_settings, f)
    return settings_file


def load_settings():
    """Load settings from file"""
    settings_file = get_settings_file()
    try:
        with open(settings_file, 'r') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {
            "dashboard_refresh_interval_minutes": DEFAULT_DASHBOARD_REFRESH_INTERVAL_MINUTES,
            "vm_list_refresh_interval_minutes": 5,
        }


def save_settings(settings: dict):
    """Save settings to file"""
    settings_file = get_settings_file()
    with open(settings_file, 'w') as f:
        json.dump(settings, f, indent=2)


@router.post("/change-root-password")
async def change_root_password(
    request: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Change root user password"""
    # Only admin can change root password
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Only admin can change root password")
    
    # Find root user
    root_user = db.query(User).filter(User.username == "root").first()
    if not root_user:
        raise HTTPException(status_code=404, detail="Root user not found")
    
    # Hash new password
    password_hash = get_password_hash(request.new_password)
    
    # Update password
    root_user.hashed_password = password_hash
    db.commit()
    
    # Invalidate all sessions and refresh tokens for root user (password change invalidation)
    session_service = SessionService(db)
    refresh_token_repo = RefreshTokenRepository(db)
    
    # Invalidate all sessions
    session_service.invalidate_user_sessions(root_user.id)
    
    # Revoke all refresh tokens
    refresh_token_repo.revoke_user_tokens(root_user.id)
    
    # Update ENCRYPTED_ROOT_PASSWORD in .env file
    try:
        env_file_path = os.path.join(app_settings.APP_BASE_DIR, ".env")
        if os.path.exists(env_file_path):
            # Encrypt new password
            master_key = get_master_key()
            encrypted_password = encrypt_secret_with_master_key(request.new_password, master_key)
            
            # Read .env file
            with open(env_file_path, 'r') as f:
                lines = f.readlines()
            
            # Update ENCRYPTED_ROOT_PASSWORD and remove ROOT_PASSWORD if exists
            updated_lines = []
            found_encrypted = False
            for line in lines:
                stripped = line.strip()
                # Skip ROOT_PASSWORD line (plain password, we only want encrypted)
                if stripped.startswith("ROOT_PASSWORD=") and not stripped.startswith("ENCRYPTED_ROOT_PASSWORD="):
                    continue
                # Update ENCRYPTED_ROOT_PASSWORD
                if stripped.startswith("ENCRYPTED_ROOT_PASSWORD="):
                    updated_lines.append(f"ENCRYPTED_ROOT_PASSWORD={encrypted_password}\n")
                    found_encrypted = True
                else:
                    updated_lines.append(line)
            
            # If ENCRYPTED_ROOT_PASSWORD not found, add it after ROOT USER PASSWORD section
            if not found_encrypted:
                # Find the ROOT USER PASSWORD section and add after it
                insert_index = len(updated_lines)
                for i, line in enumerate(updated_lines):
                    if "# ========== ROOT USER PASSWORD" in line:
                        # Find the next empty line or next section
                        for j in range(i + 1, len(updated_lines)):
                            if updated_lines[j].strip() == "" or updated_lines[j].startswith("# =========="):
                                insert_index = j
                                break
                        break
                updated_lines.insert(insert_index, f"ENCRYPTED_ROOT_PASSWORD={encrypted_password}\n")
            
            # Write updated .env file
            with open(env_file_path, 'w') as f:
                f.writelines(updated_lines)
            
            logger.info("ENCRYPTED_ROOT_PASSWORD updated in .env file")
        else:
            logger.warning(f".env file not found at {env_file_path}, skipping .env update")
    except Exception as e:
        logger.error(f"Failed to update ENCRYPTED_ROOT_PASSWORD in .env file: {e}", exc_info=True)
        # Don't fail the request if .env update fails, password is already changed in DB
    
    logger.info(f"Password changed for root user - all sessions and refresh tokens invalidated")
    
    return {"message": "Password changed successfully. All active sessions have been terminated."}


@router.get("/dashboard-refresh-interval", response_model=RefreshIntervalResponse)
async def get_dashboard_refresh_interval(
    current_user: User = Depends(get_current_user)
):
    """Get dashboard refresh interval"""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Only admin can access settings")
    
    settings = load_settings()
    return RefreshIntervalResponse(
        interval_minutes=settings.get(
            "dashboard_refresh_interval_minutes",
            DEFAULT_DASHBOARD_REFRESH_INTERVAL_MINUTES,
        )
    )


@router.post("/dashboard-refresh-interval")
async def set_dashboard_refresh_interval(
    request: RefreshIntervalRequest,
    current_user: User = Depends(get_current_user)
):
    """Set dashboard refresh interval (minutes). Persists to deployment JSON; Celery Beat reads cadence at process start — restart Beat for new schedule."""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Only admin can access settings")
    
    if request.interval_minutes < 1:
        raise HTTPException(status_code=400, detail="Interval must be at least 1 minute")
    
    settings = load_settings()
    settings["dashboard_refresh_interval_minutes"] = request.interval_minutes
    save_settings(settings)
    
    return {
        "message": "Dashboard refresh interval updated",
        "interval_minutes": request.interval_minutes,
        "beat_restart_recommended": True,
    }


@router.get("/vm-list-refresh-interval", response_model=RefreshIntervalResponse)
async def get_vm_list_refresh_interval(
    current_user: User = Depends(get_current_user)
):
    """Get VM list refresh interval"""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Only admin can access settings")
    
    settings = load_settings()
    return RefreshIntervalResponse(
        interval_minutes=settings.get("vm_list_refresh_interval_minutes", 5)
    )


@router.post("/vm-list-refresh-interval")
async def set_vm_list_refresh_interval(
    request: RefreshIntervalRequest,
    current_user: User = Depends(get_current_user)
):
    """Set VM list refresh interval"""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Only admin can access settings")
    
    if request.interval_minutes < 1:
        raise HTTPException(status_code=400, detail="Interval must be at least 1 minute")
    
    settings = load_settings()
    settings["vm_list_refresh_interval_minutes"] = request.interval_minutes
    save_settings(settings)
    
    return {"message": "VM list refresh interval updated", "interval_minutes": request.interval_minutes}


# ==================== Nginx SSL Certificate Management ====================

# Nginx paths - use resolved paths from config
def get_nginx_ssl_dir():
    """Get Nginx SSL directory from config"""
    from app.core.config import settings
    return settings.resolved_nginx_ssl_dir

def get_nginx_conf_path():
    """Get Nginx config path from config"""
    from app.core.config import settings
    return settings.resolved_nginx_conf_path

def get_nginx_cert_path():
    """Get Nginx certificate path"""
    return f"{get_nginx_ssl_dir()}/cert.pem"

def get_nginx_key_path():
    """Get Nginx key path"""
    return f"{get_nginx_ssl_dir()}/key.pem"

def get_nginx_csr_path():
    """Get Nginx CSR path"""
    return f"{get_nginx_ssl_dir()}/cert.csr"

# Alternative paths to check (fallback for nginx.conf)
NGINX_CONF_ALTERNATIVE_PATHS = [
    "/app/docker/nginx/nginx.conf",
    "/etc/nginx/conf.d/default.conf",
    "/etc/nginx/nginx.conf"
]

# AD CA Certificate Path
AD_CA_CERT_PATH = "/app/certs/ad-ca.pem"


def check_ad_ca_parseable() -> dict:
    """
    AD CA sertifikasının parse edilebilirliğini kontrol eder.
    
    Returns:
        dict: {
            'parseable': bool,
            'country': Optional[str],
            'state': Optional[str],
            'locality': Optional[str],
            'error': Optional[str]
        }
    """
    result = {
        'parseable': False,
        'country': None,
        'state': None,
        'locality': None,
        'error': None
    }
    
    if not os.path.exists(AD_CA_CERT_PATH):
        result['error'] = "AD CA sertifikası bulunamadı"
        return result
    
    if not CRYPTOGRAPHY_AVAILABLE:
        result['error'] = "Cryptography library mevcut değil"
        return result
    
    try:
        with open(AD_CA_CERT_PATH, 'rb') as f:
            cert_data = f.read()
        
        # PEM formatında mı kontrol et
        if b'BEGIN CERTIFICATE' in cert_data:
            cert = x509.load_pem_x509_certificate(cert_data, default_backend())
        else:
            # DER formatında olabilir
            cert = x509.load_der_x509_certificate(cert_data, default_backend())
        
        # Subject'ten bilgileri al
        subject = cert.subject
        parsed_count = 0
        for attr in subject:
            if attr.oid == x509.NameOID.COUNTRY_NAME:
                result['country'] = attr.value
                parsed_count += 1
            elif attr.oid == x509.NameOID.STATE_OR_PROVINCE_NAME:
                result['state'] = attr.value
                parsed_count += 1
            elif attr.oid == x509.NameOID.LOCALITY_NAME:
                result['locality'] = attr.value
                parsed_count += 1
        
        # En az bir bilgi parse edildiyse parseable kabul et
        if parsed_count > 0:
            result['parseable'] = True
        else:
            result['error'] = "AD CA sertifikasından subject bilgileri alınamadı"
            
    except Exception as e:
        result['error'] = f"Parse hatası: {str(e)}"
    
    return result


def get_csr_subject_info(user_input: Optional[dict] = None) -> dict:
    """
    CSR Subject bilgilerini dinamik olarak alır.
    Öncelik sırası:
    1. Kullanıcı input'u (user_input) - En yüksek öncelik
    2. AD CA sertifikasından parse et (C, ST, L)
    3. Environment variables'dan oku (CSR_COUNTRY, CSR_STATE, CSR_LOCALITY, CSR_ORGANIZATION)
    4. Default değerler kullan (geriye dönük uyumluluk)
    
    Args:
        user_input: Optional dict with keys: country, state, locality, organization
    
    Returns:
        dict: {
            'country': str,
            'state': str,
            'locality': str,
            'organization': str,
            'source': str  # 'user_input', 'ad_ca', 'environment', or 'default'
        }
    """
    # Default değerler (geriye dönük uyumluluk)
    country = "TR"
    state = "Istanbul"
    locality = "Istanbul"
    organization = app_settings.APP_NAME  # APP_NAME'den al (dinamik)
    source = "default"  # Default source
    
    # Öncelik 1: Kullanıcı input'u (en yüksek öncelik)
    user_input_used = False
    if user_input:
        if user_input.get('country'):
            country = user_input['country']
            user_input_used = True
        if user_input.get('state'):
            state = user_input['state']
            user_input_used = True
        if user_input.get('locality'):
            locality = user_input['locality']
            user_input_used = True
        if user_input.get('organization'):
            organization = user_input['organization']
            user_input_used = True
        
        if user_input_used:
            source = "user_input"
    
    # Öncelik 2: AD CA sertifikasından parse et (sadece kullanıcı input yoksa)
    ad_ca_parsed = False
    if not user_input_used and os.path.exists(AD_CA_CERT_PATH) and CRYPTOGRAPHY_AVAILABLE:
        try:
            with open(AD_CA_CERT_PATH, 'rb') as f:
                cert_data = f.read()
            
            # PEM formatında mı kontrol et
            if b'BEGIN CERTIFICATE' in cert_data:
                cert = x509.load_pem_x509_certificate(cert_data, default_backend())
            else:
                # DER formatında olabilir
                cert = x509.load_der_x509_certificate(cert_data, default_backend())
            
            # Subject'ten bilgileri al
            subject = cert.subject
            for attr in subject:
                if attr.oid == x509.NameOID.COUNTRY_NAME:
                    country = attr.value
                    ad_ca_parsed = True
                elif attr.oid == x509.NameOID.STATE_OR_PROVINCE_NAME:
                    state = attr.value
                    ad_ca_parsed = True
                elif attr.oid == x509.NameOID.LOCALITY_NAME:
                    locality = attr.value
                    ad_ca_parsed = True
                elif attr.oid == x509.NameOID.ORGANIZATION_NAME:
                    # Organization'ı AD CA'dan almak yerine APP_NAME kullan
                    # Çünkü CSR'ın organization'ı uygulama adı olmalı
                    pass
            
            if ad_ca_parsed:
                source = "ad_ca"
                logger.info(f"CSR subject bilgileri AD CA sertifikasından alındı: C={country}, ST={state}, L={locality}")
        except Exception as e:
            logger.warning(f"AD CA sertifikası parse edilemedi, environment/default değerlere geçiliyor: {str(e)}")
    
    # Öncelik 3: Environment variables'dan oku (sadece kullanıcı input ve AD CA yoksa)
    env_country = os.getenv("CSR_COUNTRY")
    env_state = os.getenv("CSR_STATE")
    env_locality = os.getenv("CSR_LOCALITY")
    env_organization = os.getenv("CSR_ORGANIZATION")
    
    env_used = False
    if not user_input_used and not ad_ca_parsed:
        if env_country:
            country = env_country
            env_used = True
        if env_state:
            state = env_state
            env_used = True
        if env_locality:
            locality = env_locality
            env_used = True
        if env_organization:
            organization = env_organization
            env_used = True
        
        # Environment variable kullanıldıysa source'u güncelle
        if env_used:
            source = "environment"
    
    return {
        'country': country,
        'state': state,
        'locality': locality,
        'organization': organization,
        'source': source
    }


class GenerateSelfSignedRequest(BaseModel):
    domain: str
    days: int = 365
    restart_nginx: bool = False


class GenerateCSRRequest(BaseModel):
    domain: str
    ip_address: Optional[str] = None
    subject_alternative_names: Optional[List[str]] = None
    # CSR Subject bilgileri (opsiyonel - kullanıcıdan alınabilir)
    country: Optional[str] = None
    state: Optional[str] = None
    locality: Optional[str] = None
    organization: Optional[str] = None


@router.get("/nginx/certificates/status")
async def get_nginx_certificate_status(
    current_user: User = Depends(get_current_admin)
):
    """Nginx SSL sertifika durumunu getir"""
    # Check if certificate file exists and is a valid PEM certificate (not CSR or backup)
    cert_exists = False
    cert_path = get_nginx_cert_path()
    if os.path.exists(cert_path):
        # Ensure it's a valid PEM certificate, not a CSR or backup file
        try:
            with open(cert_path, 'rb') as f:
                cert_data = f.read()
                if b'BEGIN CERTIFICATE' in cert_data or b'BEGIN CERT' in cert_data:
                    cert_exists = True
        except Exception:
            pass
    
    key_exists = os.path.exists(get_nginx_key_path())
    
    cert_details = None
    key_details = None
    
    if cert_exists and CRYPTOGRAPHY_AVAILABLE:
        try:
            with open(get_nginx_cert_path(), 'rb') as f:
                cert_data = f.read()
                cert = x509.load_pem_x509_certificate(cert_data, default_backend())
                
                subject = cert.subject
                cn = None
                for attr in subject:
                    if attr.oid._name == 'commonName':
                        cn = attr.value
                        break
                
                issuer = cert.issuer
                issuer_cn = None
                for attr in issuer:
                    if attr.oid._name == 'commonName':
                        issuer_cn = attr.value
                        break
                
                not_after = cert.not_valid_after
                not_before = cert.not_valid_before
                
                # SAN (Subject Alternative Names)
                san_list = []
                try:
                    ext = cert.extensions.get_extension_for_oid(x509.oid.ExtensionOID.SUBJECT_ALTERNATIVE_NAME)
                    san_list = [name.value for name in ext.value]
                except:
                    pass
                
                cert_details = {
                    "subject": cn or str(subject),
                    "issuer": issuer_cn or str(issuer),
                    "valid_from": not_before.isoformat(),
                    "valid_until": not_after.isoformat(),
                    "is_expired": not_after < datetime.now().replace(tzinfo=not_after.tzinfo) if not_after.tzinfo else not_after < datetime.now(),
                    "days_until_expiry": (not_after - datetime.now()).days if not_after > datetime.now() else None,
                    "subject_alternative_names": san_list
                }
        except Exception as e:
            logger.warning(f"Nginx sertifika detayları okunamadı: {str(e)}")
    
    if key_exists:
        try:
            stat = os.stat(get_nginx_key_path())
            key_details = {
                "size": stat.st_size,
                "permissions": oct(stat.st_mode)[-3:]
            }
        except Exception as e:
            logger.warning(f"Nginx key detayları okunamadı: {str(e)}")
    
    return {
        "certificate": {
            "exists": cert_exists,
            "path": get_nginx_cert_path() if cert_exists else None,
            "details": cert_details
        },
        "private_key": {
            "exists": key_exists,
            "path": get_nginx_key_path() if key_exists else None,
            "details": key_details
        }
    }


@router.get("/nginx/config")
async def get_nginx_config(
    current_user: User = Depends(get_current_admin)
):
    """Nginx konfigürasyonunu getir (read-only)"""
    # Try to find nginx config file in multiple locations
    nginx_conf_path = None
    for path in [get_nginx_conf_path()] + NGINX_CONF_ALTERNATIVE_PATHS:
        if os.path.exists(path):
            nginx_conf_path = path
            break
    
    if not nginx_conf_path:
        # Nginx config file not found - this is OK if nginx is not mounted in backend container
        logger.warning(f"Nginx konfigürasyon dosyası bulunamadı. Kontrol edilen path'ler: {[get_nginx_conf_path()] + NGINX_CONF_ALTERNATIVE_PATHS}")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nginx konfigürasyon dosyası bulunamadı. Nginx config dosyası backend container'ına mount edilmemiş olabilir.",
            headers={"error_code": "NOT_FOUND"}
        )
    
    try:
        with open(nginx_conf_path, 'r', encoding='utf-8') as f:
            config_content = f.read()
        
        return {
            "path": nginx_conf_path,
            "content": config_content
        }
    except PermissionError as e:
        logger.error(f"Nginx konfigürasyonu okuma izni yok: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Nginx konfigürasyonu okuma izni yok: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Nginx konfigürasyonu okunamadı: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Nginx konfigürasyonu okunamadı: {str(e)}"
        )


@router.post("/nginx/certificates/generate-self-signed")
async def generate_self_signed_certificate(
    request: GenerateSelfSignedRequest,
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Self-signed SSL sertifikası oluştur"""
    if not request.domain:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Domain adı gereklidir"
        )
    
    if request.days < 1 or request.days > 3650:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Geçerlilik süresi 1-3650 gün arasında olmalıdır"
        )
    
    # SSL dizinini oluştur
    os.makedirs(get_nginx_ssl_dir(), exist_ok=True)
    
    try:
        # Self-signed sertifika oluştur
        # SAN (Subject Alternative Names) ekle
        san_ext = f"subjectAltName=DNS:{request.domain},DNS:*.{request.domain.split('.', 1)[-1] if '.' in request.domain else request.domain}"
        
        # CSR Subject bilgilerini dinamik olarak al
        subject_info = get_csr_subject_info()
        
        cmd = [
            "openssl", "req", "-x509", "-nodes",
            "-days", str(request.days),
            "-newkey", "rsa:2048",
            "-keyout", get_nginx_key_path(),
            "-out", get_nginx_cert_path(),
            "-subj", f"/C={subject_info['country']}/ST={subject_info['state']}/L={subject_info['locality']}/O={subject_info['organization']}/CN={request.domain}",
            "-addext", san_ext
        ]
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True
        )
        
        # Dosya izinlerini ayarla
        os.chmod(get_nginx_cert_path(), 0o644)
        os.chmod(get_nginx_key_path(), 0o600)
        
        logger.info(f"Self-signed sertifika oluşturuldu: {request.domain}")
        
        # Nginx'i restart et (eğer istenirse)
        if request.restart_nginx:
            try:
                subprocess.run(
                    ["docker", "restart", "nginx"],
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=30
                )
                logger.info("Nginx başarıyla yeniden başlatıldı")
            except subprocess.TimeoutExpired:
                logger.warning("Nginx restart timeout")
            except Exception as e:
                logger.error(f"Nginx restart hatası: {str(e)}")
                # Sertifika oluşturuldu ama restart başarısız, kullanıcıya bilgi ver
                return {
                    "success": True,
                    "message": f"Self-signed sertifika oluşturuldu: {request.domain}",
                    "warning": f"Nginx yeniden başlatılamadı: {str(e)}. Lütfen manuel restart yapın.",
                    "restart_nginx": False
                }
        
        # Audit log
        AuditService.log_action(
            db=db,
            user_id=current_user.id,
            action="nginx_self_signed_certificate_generated",
            resource_type="nginx_certificate",
            resource_id=None,
            details={
                "domain": request.domain,
                "days": request.days,
                "restart_nginx": request.restart_nginx
            }
        )
        
        return {
            "success": True,
            "message": f"Self-signed sertifika başarıyla oluşturuldu: {request.domain}",
            "domain": request.domain,
            "days": request.days,
            "restart_nginx": request.restart_nginx
        }
        
    except subprocess.CalledProcessError as e:
        logger.error(f"Self-signed sertifika oluşturma hatası: {str(e)}")
        logger.error(f"stderr: {e.stderr}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Sertifika oluşturulamadı: {e.stderr}"
        )
    except Exception as e:
        logger.error(f"Sertifika oluşturma hatası: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Sertifika oluşturulurken hata oluştu: {str(e)}"
        )


@router.post("/nginx/certificates/upload")
async def upload_nginx_certificate(
    certificate: UploadFile = File(..., description="SSL Certificate file (.pem, .crt)"),
    private_key: UploadFile = File(..., description="Private Key file (.key, .pem)"),
    restart_nginx: bool = Form(False, description="Restart Nginx after upload"),
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Nginx SSL sertifikası ve private key yükle"""
    
    # Dosya uzantılarını kontrol et
    cert_ext = os.path.splitext(certificate.filename or "")[1].lower()
    key_ext = os.path.splitext(private_key.filename or "")[1].lower()
    
    if cert_ext not in ['.pem', '.crt', '.cer']:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Sertifika dosyası .pem, .crt veya .cer uzantılı olmalıdır"
        )
    
    if key_ext not in ['.key', '.pem']:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Private key dosyası .key veya .pem uzantılı olmalıdır"
        )
    
    # SSL dizinini oluştur
    os.makedirs(get_nginx_ssl_dir(), exist_ok=True)
    
    # Geçici dosyalar için temp directory
    temp_dir = None
    temp_cert_path = None
    temp_key_path = None
    
    try:
        # Sertifikayı oku
        cert_content = await certificate.read()
        
        # PEM formatı kontrolü
        cert_str = cert_content.decode('utf-8', errors='ignore')
        if 'BEGIN CERTIFICATE' not in cert_str and 'BEGIN CERT' not in cert_str:
            # DER formatında olabilir, PEM'e dönüştür
            if CRYPTOGRAPHY_AVAILABLE:
                try:
                    cert_obj = x509.load_der_x509_certificate(cert_content, default_backend())
                    cert_content = cert_obj.public_bytes(serialization.Encoding.PEM)
                    logger.info("Sertifika DER formatından PEM'e dönüştürüldü")
                except:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Geçersiz sertifika formatı. PEM veya DER formatında olmalıdır."
                    )
            else:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Geçersiz sertifika formatı. PEM formatında olmalıdır."
                )
        
        # Private key'i oku
        key_content = await private_key.read()
        key_str = key_content.decode('utf-8', errors='ignore')
        
        if 'BEGIN PRIVATE KEY' not in key_str and 'BEGIN RSA PRIVATE KEY' not in key_str and 'BEGIN EC PRIVATE KEY' not in key_str:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Geçersiz private key formatı. PEM formatında olmalıdır."
            )
        
        # Geçici dosyalara yaz (uyum kontrolü için)
        temp_dir = tempfile.mkdtemp(prefix="nginx_cert_upload_")
        temp_cert_path = os.path.join(temp_dir, "cert.pem")
        temp_key_path = os.path.join(temp_dir, "key.pem")
        
        with open(temp_cert_path, 'wb') as f:
            f.write(cert_content)
        os.chmod(temp_cert_path, 0o644)
        
        with open(temp_key_path, 'wb') as f:
            f.write(key_content)
        os.chmod(temp_key_path, 0o600)
        
        # Private key-sertifika uyumu kontrolü
        try:
            if not verify_certificate_key_match(temp_cert_path, temp_key_path):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Private key ile sertifika uyumsuz. Lütfen doğru private key ve sertifika çiftini yükleyin."
                )
            logger.info("Private key-sertifika uyumu kontrolü başarılı")
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Private key-sertifika uyumu kontrolü hatası: {str(e)}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Private key-sertifika uyumu kontrol edilemedi: {str(e)}"
            )
        
        # Uyum kontrolü başarılı, dosyaları kalıcı olarak kaydet
        with open(get_nginx_cert_path(), 'wb') as f:
            f.write(cert_content)
        os.chmod(get_nginx_cert_path(), 0o644)
        
        with open(get_nginx_key_path(), 'wb') as f:
            f.write(key_content)
        os.chmod(get_nginx_key_path(), 0o600)
        
        logger.info("Nginx SSL sertifikası ve private key yüklendi (uyum kontrolü başarılı)")
        
        # Nginx'i restart et (eğer istenirse)
        if restart_nginx:
            try:
                subprocess.run(
                    ["docker", "restart", "nginx"],
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=30
                )
                logger.info("Nginx başarıyla yeniden başlatıldı")
            except subprocess.TimeoutExpired:
                logger.warning("Nginx restart timeout")
            except Exception as e:
                logger.error(f"Nginx restart hatası: {str(e)}")
                return {
                    "success": True,
                    "message": "Sertifika ve private key başarıyla yüklendi",
                    "warning": f"Nginx yeniden başlatılamadı: {str(e)}. Lütfen manuel restart yapın.",
                    "restart_nginx": False
                }
        
        # Audit log
        AuditService.log_action(
            db=db,
            user_id=current_user.id,
            action="nginx_certificate_uploaded",
            resource_type="nginx_certificate",
            resource_id=None,
            details={
                "certificate_filename": certificate.filename,
                "key_filename": private_key.filename,
                "restart_nginx": restart_nginx
            }
        )
        
        return {
            "success": True,
            "message": "Sertifika ve private key başarıyla yüklendi",
            "restart_nginx": restart_nginx
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Sertifika yükleme hatası: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Sertifika yüklenirken hata oluştu: {str(e)}"
        )
    finally:
        # Geçici dosyaları temizle
        if temp_dir and os.path.exists(temp_dir):
            try:
                shutil.rmtree(temp_dir)
                logger.debug(f"Geçici dizin temizlendi: {temp_dir}")
            except Exception as e:
                logger.warning(f"Geçici dizin temizlenemedi: {temp_dir}, {str(e)}")


@router.delete("/nginx/certificates")
async def delete_nginx_certificate(
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Nginx SSL sertifikası ve private key'i sil"""
    cert_exists = os.path.exists(get_nginx_cert_path())
    key_exists = os.path.exists(get_nginx_key_path())
    
    if not cert_exists and not key_exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nginx SSL sertifikası veya private key bulunamadı"
        )
    
    try:
        deleted_files = []
        
        if cert_exists:
            os.remove(get_nginx_cert_path())
            deleted_files.append("certificate")
            logger.info(f"Nginx sertifikası silindi: {get_nginx_cert_path()}")
        
        if key_exists:
            os.remove(get_nginx_key_path())
            deleted_files.append("private key")
            logger.info(f"Nginx private key silindi: {get_nginx_key_path()}")
        
        # Audit log
        AuditService.log_action(
            db=db,
            user_id=current_user.id,
            action="nginx_certificate_deleted",
            resource_type="nginx_certificate",
            resource_id=None,
            details={
                "deleted_files": deleted_files
            }
        )
        
        return {
            "success": True,
            "message": f"Nginx SSL sertifikası başarıyla silindi: {', '.join(deleted_files)}",
            "deleted_files": deleted_files
        }
        
    except Exception as e:
        logger.error(f"Sertifika silme hatası: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Sertifika silinirken hata oluştu: {str(e)}"
        )


@router.post("/nginx/certificates/generate-csr")
async def generate_csr_for_ad_ca(
    request: GenerateCSRRequest,
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """AD CA ile imzalanmak üzere CSR (Certificate Signing Request) oluştur"""
    
    # AD CA sertifikasının varlığını kontrol et (sadece warning için, hata verme)
    ad_ca_exists = os.path.exists(AD_CA_CERT_PATH)
    if not ad_ca_exists:
        logger.warning("AD CA sertifikası bulunamadı, kullanıcı input veya default değerler kullanılacak")
    
    if not request.domain:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Domain adı gereklidir"
        )
    
    # SSL dizinini oluştur
    os.makedirs(get_nginx_ssl_dir(), exist_ok=True)
    
    try:
        # Private key oluştur (eğer yoksa)
        if not os.path.exists(get_nginx_key_path()):
            key_cmd = [
                "openssl", "genrsa",
                "-out", get_nginx_key_path(),
                "2048"
            ]
            subprocess.run(key_cmd, capture_output=True, text=True, check=True)
            os.chmod(get_nginx_key_path(), 0o600)
            logger.info("Nginx private key oluşturuldu")
        
        # SAN (Subject Alternative Names) listesi oluştur
        san_list = [f"DNS:{request.domain}"]
        
        # IP adresi varsa ekle
        if request.ip_address:
            san_list.append(f"IP:{request.ip_address}")
        
        # Ek SAN'lar varsa ekle
        if request.subject_alternative_names:
            for san in request.subject_alternative_names:
                if san.startswith("DNS:") or san.startswith("IP:"):
                    san_list.append(san)
                elif "." in san and all(c.isdigit() or c == "." for c in san.replace(".", "")):
                    # IP adresi gibi görünüyor
                    san_list.append(f"IP:{san}")
                else:
                    # DNS name gibi görünüyor
                    san_list.append(f"DNS:{san}")
        
        # SAN extension string'i oluştur
        san_ext = ",".join(san_list)
        
        # Kullanıcı input'unu hazırla
        user_input = {}
        if request.country:
            user_input['country'] = request.country
        if request.state:
            user_input['state'] = request.state
        if request.locality:
            user_input['locality'] = request.locality
        if request.organization:
            user_input['organization'] = request.organization
        
        # CSR Subject bilgilerini dinamik olarak al
        subject_info = get_csr_subject_info(user_input=user_input if user_input else None)
        
        # Kullanıcıyı bilgilendir
        warning = None
        if subject_info['source'] == 'default':
            warning = (
                "AD CA sertifikasından bilgi alınamadı, kullanıcı input'u sağlanmadı ve environment variable'lar set edilmemiş. "
                f"Default değerler kullanıldı: Country={subject_info['country']}, "
                f"State={subject_info['state']}, Locality={subject_info['locality']}. "
                "Lütfen bu değerlerin doğru olduğundan emin olun."
            )
            logger.warning(f"CSR oluşturulurken default değerler kullanıldı: {warning}")
        elif not ad_ca_exists and subject_info['source'] == 'user_input':
            logger.info("CSR oluşturulurken kullanıcı input'u kullanıldı (AD CA yok)")
        
        # CSR oluştur
        csr_cmd = [
            "openssl", "req", "-new",
            "-key", get_nginx_key_path(),
            "-out", get_nginx_csr_path(),
            "-subj", f"/C={subject_info['country']}/ST={subject_info['state']}/L={subject_info['locality']}/O={subject_info['organization']}/CN={request.domain}",
            "-addext", f"subjectAltName={san_ext}"
        ]
        
        result = subprocess.run(
            csr_cmd,
            capture_output=True,
            text=True,
            check=True
        )
        
        logger.info(f"CSR oluşturuldu: {request.domain}")
        
        # CSR içeriğini oku
        with open(get_nginx_csr_path(), 'r') as f:
            csr_content = f.read()
        
        # Audit log
        AuditService.log_action(
            db=db,
            user_id=current_user.id,
            action="nginx_csr_generated",
            resource_type="nginx_certificate",
            resource_id=None,
            details={
                "domain": request.domain,
                "ip_address": request.ip_address,
                "subject_alternative_names": request.subject_alternative_names,
                "subject_source": subject_info['source']
            }
        )
        
        response = {
            "success": True,
            "message": "CSR başarıyla oluşturuldu",
            "domain": request.domain,
            "csr_path": get_nginx_csr_path(),
            "csr_content": csr_content
        }
        
        # Warning varsa response'a ekle
        if warning:
            response["warning"] = warning
        
        return response
        
    except subprocess.CalledProcessError as e:
        logger.error(f"CSR oluşturma hatası: {str(e)}")
        logger.error(f"stderr: {e.stderr}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"CSR oluşturulamadı: {e.stderr}"
        )
    except Exception as e:
        logger.error(f"CSR oluşturma hatası: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"CSR oluşturulurken hata oluştu: {str(e)}"
        )


@router.get("/nginx/certificates/download-csr")
async def download_csr(
    current_user: User = Depends(get_current_admin)
):
    """Oluşturulmuş CSR dosyasını indir"""
    
    if not os.path.exists(get_nginx_csr_path()):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="CSR dosyası bulunamadı. Lütfen önce CSR oluşturun."
        )
    
    try:
        with open(get_nginx_csr_path(), 'r') as f:
            csr_content = f.read()
        
        return Response(
            content=csr_content,
            media_type="application/x-pem-file",
            headers={
                "Content-Disposition": "attachment; filename=nginx-cert.csr"
            }
        )
    except Exception as e:
        logger.error(f"CSR indirme hatası: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"CSR indirilemedi: {str(e)}"
        )


# Token Management Endpoints

class TokenSettingsResponse(BaseModel):
    access_token_expire_minutes: int
    refresh_token_expire_days: int
    session_timeout_minutes: int
    max_concurrent_sessions: int


class TokenSettingsUpdateRequest(BaseModel):
    access_token_expire_minutes: Optional[int] = None
    refresh_token_expire_days: Optional[int] = None
    session_timeout_minutes: Optional[int] = None
    max_concurrent_sessions: Optional[int] = None


@router.get("/token-settings", response_model=TokenSettingsResponse)
async def get_token_settings(
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Get token and session settings"""
    # Get from IAMSettings, fallback to config defaults
    def get_setting(key: str, default_value: int) -> int:
        setting = db.query(IAMSettings).filter(IAMSettings.key == key).first()
        if setting and setting.value:
            try:
                return int(setting.value)
            except (ValueError, TypeError):
                pass
        return default_value
    
    return TokenSettingsResponse(
        access_token_expire_minutes=get_setting("access_token_expire_minutes", app_settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        refresh_token_expire_days=get_setting("refresh_token_expire_days", app_settings.REFRESH_TOKEN_EXPIRE_DAYS),
        session_timeout_minutes=get_setting("session_timeout_minutes", app_settings.SESSION_TIMEOUT_MINUTES),
        max_concurrent_sessions=get_setting("max_concurrent_sessions", app_settings.MAX_CONCURRENT_SESSIONS)
    )


@router.post("/token-settings")
async def update_token_settings(
    request: TokenSettingsUpdateRequest,
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Update token and session settings"""
    settings_to_update = {
        "access_token_expire_minutes": request.access_token_expire_minutes,
        "refresh_token_expire_days": request.refresh_token_expire_days,
        "session_timeout_minutes": request.session_timeout_minutes,
        "max_concurrent_sessions": request.max_concurrent_sessions,
    }
    
    updated_settings = []
    for key, value in settings_to_update.items():
        if value is not None:
            # Validate ranges
            if key == "access_token_expire_minutes" and (value < 1 or value > 10080):  # 1 min to 7 days
                raise HTTPException(status_code=400, detail=f"{key} must be between 1 and 10080 minutes")
            elif key == "refresh_token_expire_days" and (value < 1 or value > 365):  # 1 day to 1 year
                raise HTTPException(status_code=400, detail=f"{key} must be between 1 and 365 days")
            elif key == "session_timeout_minutes" and (value < 1 or value > 1440):  # 1 min to 24 hours
                raise HTTPException(status_code=400, detail=f"{key} must be between 1 and 1440 minutes")
            elif key == "max_concurrent_sessions" and (value < 1 or value > 20):  # 1 to 20 sessions
                raise HTTPException(status_code=400, detail=f"{key} must be between 1 and 20")
            
            # Get or create setting
            setting = db.query(IAMSettings).filter(IAMSettings.key == key).first()
            if not setting:
                setting = IAMSettings(
                    key=key,
                    value_type="integer",
                    description=f"Token/session setting: {key}"
                )
                db.add(setting)
            
            setting.set_typed_value(value)
            updated_settings.append(key)
    
    db.commit()
    
    # Audit log
    AuditService.log_action(
        db=db,
        user_id=current_user.id,
        action="token_settings_updated",
        resource_type="token_settings",
        resource_id=None,
        details={
            "updated_settings": updated_settings,
            "values": {k: v for k, v in settings_to_update.items() if v is not None}
        }
    )
    
    logger.info(f"Token settings updated by user {current_user.username}: {updated_settings}")
    
    return {"message": "Token settings updated successfully"}


# Local user purge grace (days after access expiry before account deletion)

class LocalUserPurgeGraceResponse(BaseModel):
    grace_days: int


class LocalUserPurgeGraceRequest(BaseModel):
    grace_days: int = Field(..., ge=1, le=3650, description="Days after access expiry before locked local user is deleted")


@router.get("/local-user-expire-purge-grace-days", response_model=LocalUserPurgeGraceResponse)
async def get_local_user_purge_grace_days(
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Days to wait after access expiry before permanently deleting a local user."""
    from app.services.user_service import UserService

    return LocalUserPurgeGraceResponse(grace_days=UserService.get_purge_grace_days(db))


@router.post("/local-user-expire-purge-grace-days")
async def set_local_user_purge_grace_days(
    request: LocalUserPurgeGraceRequest,
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Set purge grace days (days after access lock before permanent deletion)."""
    setting = db.query(IAMSettings).filter(IAMSettings.key == "local_user_expire_purge_grace_days").first()
    if not setting:
        setting = IAMSettings(
            key="local_user_expire_purge_grace_days",
            value_type="integer",
            description="Days after access expiry before a locked local user is permanently deleted",
        )
        db.add(setting)
    setting.set_typed_value(request.grace_days)
    db.commit()
    logger.info(
        "local_user_expire_purge_grace_days updated by %s to %s",
        current_user.username,
        request.grace_days,
    )
    return {"message": "Purge grace days updated", "grace_days": request.grace_days}


# ISO Upload Settings Endpoints

class ISOUploadMaxSizeResponse(BaseModel):
    max_size_bytes: int
    max_size_gb: float


class ISOUploadMaxSizeRequest(BaseModel):
    max_size_gb: float = Field(..., ge=0.1, le=20.0, description="Maximum ISO upload size in GB (0.1-20 GB)")


@router.get("/iso-upload-max-size", response_model=ISOUploadMaxSizeResponse)
async def get_iso_upload_max_size(
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Get ISO upload maximum size setting"""
    # Default: 5GB
    default_bytes = 5 * 1024 * 1024 * 1024
    
    setting = db.query(IAMSettings).filter(IAMSettings.key == "iso_upload_max_size_bytes").first()
    if setting and setting.value:
        try:
            max_size_bytes = int(setting.value)
            max_size_gb = max_size_bytes / (1024 ** 3)
            return ISOUploadMaxSizeResponse(
                max_size_bytes=max_size_bytes,
                max_size_gb=round(max_size_gb, 2)
            )
        except (ValueError, TypeError):
            pass
    
    return ISOUploadMaxSizeResponse(
        max_size_bytes=default_bytes,
        max_size_gb=5.0
    )


@router.post("/iso-upload-max-size")
async def set_iso_upload_max_size(
    request: ISOUploadMaxSizeRequest,
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Set ISO upload maximum size (in GB, converted to bytes)"""
    # Validate: 0.1GB - 20GB
    if request.max_size_gb < 0.1 or request.max_size_gb > 20.0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="ISO upload max size must be between 0.1 and 20 GB"
        )
    
    max_size_bytes = int(request.max_size_gb * 1024 * 1024 * 1024)
    
    # Get or create setting
    setting = db.query(IAMSettings).filter(IAMSettings.key == "iso_upload_max_size_bytes").first()
    if not setting:
        setting = IAMSettings(
            key="iso_upload_max_size_bytes",
            value_type="integer",
            description="Maximum ISO file upload size in bytes"
        )
        db.add(setting)
    
    setting.set_typed_value(max_size_bytes)
    db.commit()
    
    # Audit log
    AuditService.log_action(
        db=db,
        user_id=current_user.id,
        action="iso_upload_max_size_updated",
        resource_type="iso_upload_settings",
        resource_id=None,
        details={
            "max_size_gb": request.max_size_gb,
            "max_size_bytes": max_size_bytes
        }
    )
    
    logger.info(f"ISO upload max size updated by user {current_user.username}: {request.max_size_gb} GB ({max_size_bytes} bytes)")
    
    return {
        "message": "ISO upload max size updated successfully",
        "max_size_bytes": max_size_bytes,
        "max_size_gb": round(request.max_size_gb, 2)
    }


@router.get("/active-sessions")
async def get_active_sessions(
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Get all active sessions"""
    session_service = SessionService(db)
    sessions = session_service.get_all_active_sessions()
    
    return {
        "success": True,
        "sessions": sessions,
        "total": len(sessions)
    }


@router.post("/active-sessions/{session_id}/invalidate")
async def invalidate_session(
    session_id: str,
    current_user: User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Invalidate a specific session"""
    session_service = SessionService(db)
    
    # Get session to check if it exists
    session = session_service.get_session(session_id)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found or already expired"
        )
    
    # Get username before invalidating session (for WebSocket notification)
    target_username = None
    target_user = db.query(User).filter(User.id == session.user_id).first()
    if target_user:
        target_username = target_user.username
    else:
        # Try AD user
        target_ad_user = db.query(ADUser).filter(ADUser.id == session.user_id).first()
        if target_ad_user:
            target_username = target_ad_user.username
    
    # Invalidate session
    success = session_service.invalidate_session(session_id)
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to invalidate session"
        )
    
    # Revoke refresh token for this session (only the refresh token associated with this session)
    refresh_token_repo = RefreshTokenRepository(db)
    revoked = refresh_token_repo.revoke_token_by_session_id(session_id)
    if revoked:
        logger.info(f"Revoked refresh token for session {session_id[:16]}...")
    
    # CRITICAL: Blacklist all active JWT tokens for this user
    # Since JWT tokens don't contain session_id, we need to blacklist tokens on next request
    # We'll do this by checking session in get_current_user
    # For now, we'll blacklist tokens by invalidating the session (get_current_user will check session)
    # Note: We can't blacklist specific tokens without session_id, so we rely on session check in get_current_user
    
    # Send WebSocket notification to the user whose session was invalidated
    # Frontend will check session_id and only logout if it matches their current session
    if target_username:
        try:
            await connection_manager.broadcast_to_user(
                target_username,
                "session_invalidated",
                {
                    "session_id": session_id,
                    "message": "Your session has been invalidated by an administrator. Please log in again."
                }
            )
            logger.info(f"WebSocket notification sent to {target_username} about session invalidation")
        except Exception as e:
            logger.warning(f"Failed to send WebSocket notification to {target_username}: {e}")
    
    # Audit log
    AuditService.log_action(
        db=db,
        user_id=current_user.id,
        action="session_invalidated",
        resource_type="session",
        resource_id=session.id,
        details={
            "session_id": session_id,
            "target_user_id": session.user_id,
            "target_username": target_username
        }
    )
    
    logger.info(f"Session {session_id[:16]}... invalidated by user {current_user.username} for user {target_username}")
    
    return {
        "success": True,
        "message": "Session invalidated successfully"
    }


# ==================== Key Management Endpoints ====================

class KeyRotationToggleRequest(BaseModel):
    enabled: bool


class KeyRotationIntervalRequest(BaseModel):
    interval_days: int = Field(ge=1, le=3650, description="Rotation interval in days (1-3650)")


class CreateKeyRequest(BaseModel):
    description: Optional[str] = None


@router.get("/encryption-keys", response_model=List[dict])
async def list_encryption_keys(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin)
):
    """List all encryption keys (admin only)"""
    keys = KeyManagementService.get_all_keys(db)
    
    return [
        {
            "id": key.id,
            "key_id": key.key_id,
            "key_version": key.key_version,
            "is_active": key.is_active,
            "is_deprecated": key.is_deprecated,
            "created_at": key.created_at.isoformat() if key.created_at else None,
            "deprecated_at": key.deprecated_at.isoformat() if key.deprecated_at else None,
            "created_by": key.created_by,
            "description": key.description,
            "usage_count": key.usage_count,
            "last_used_at": key.last_used_at.isoformat() if key.last_used_at else None,
        }
        for key in keys
    ]


@router.get("/encryption-keys/active")
async def get_active_key(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin)
):
    """Get active encryption key info (admin only)"""
    master_key = get_encryption_key()  # Get properly formatted Fernet key
    key = KeyManagementService.get_active_key(db, master_key)
    
    if not key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active encryption key found"
        )
    
    return {
        "id": key.id,
        "key_id": key.key_id,
        "key_version": key.key_version,
        "is_active": key.is_active,
        "created_at": key.created_at.isoformat() if key.created_at else None,
        "description": key.description,
        "usage_count": key.usage_count,
        "last_used_at": key.last_used_at.isoformat() if key.last_used_at else None,
    }


@router.post("/encryption-keys", status_code=status.HTTP_201_CREATED)
async def create_encryption_key(
    request: CreateKeyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_root_user)
):
    """Create a new encryption key (root only)"""
    master_key = get_encryption_key()  # Get properly formatted Fernet key
    
    try:
        new_key = KeyManagementService.create_key(
            db=db,
            master_key=master_key,
            created_by=current_user.id,
            description=request.description
        )
        
        # Audit log
        AuditService.log_action(
            db=db,
            user_id=current_user.id,
            action="encryption_key_created",
            resource_type="encryption_key",
            resource_id=new_key.id,
            details={
                "key_id": new_key.key_id,
                "key_version": new_key.key_version,
                "description": new_key.description
            }
        )
        
        return {
            "success": True,
            "key_id": new_key.key_id,
            "key_version": new_key.key_version,
            "message": "Encryption key created successfully"
        }
    except Exception as e:
        logger.error(f"Failed to create encryption key: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create encryption key: {str(e)}"
        )


@router.post("/encryption-keys/rotate")
async def rotate_encryption_key(
    request: CreateKeyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_root_user)
):
    """Rotate encryption key (create new active key, deprecate old ones) (root only)"""
    master_key = get_encryption_key()  # Get properly formatted Fernet key
    
    try:
        new_key = KeyManagementService.rotate_key(
            db=db,
            master_key=master_key,
            created_by=current_user.id,
            description=request.description or "Key rotation"
        )
        
        # Audit log
        AuditService.log_action(
            db=db,
            user_id=current_user.id,
            action="encryption_key_rotated",
            resource_type="encryption_key",
            resource_id=new_key.id,
            details={
                "key_id": new_key.key_id,
                "key_version": new_key.key_version,
                "description": new_key.description
            }
        )
        
        return {
            "success": True,
            "key_id": new_key.key_id,
            "key_version": new_key.key_version,
            "message": "Encryption key rotated successfully"
        }
    except Exception as e:
        logger.error(f"Failed to rotate encryption key: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to rotate encryption key: {str(e)}"
        )


@router.get("/encryption-keys/rotation-status")
async def get_rotation_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin)
):
    """Get key rotation status (admin only)"""
    # Get rotation interval from IAMSettings
    rotation_setting = db.query(IAMSettings).filter(IAMSettings.key == "key_rotation_interval_days").first()
    rotation_interval_days = int(rotation_setting.value) if rotation_setting else 90
    
    status_info = KeyManagementService.get_rotation_status(db, rotation_interval_days)
    
    # Get rotation enabled setting
    rotation_enabled_setting = db.query(IAMSettings).filter(IAMSettings.key == "key_rotation_enabled").first()
    rotation_enabled = rotation_enabled_setting.get_typed_value() if rotation_enabled_setting else True
    
    status_info["rotation_enabled"] = rotation_enabled
    status_info["rotation_interval_days"] = rotation_interval_days
    
    return status_info


@router.put("/encryption-keys/rotation-toggle")
async def toggle_key_rotation(
    request: KeyRotationToggleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_root_user)
):
    """Toggle automatic key rotation (root only)"""
    try:
        setting = db.query(IAMSettings).filter(IAMSettings.key == "key_rotation_enabled").first()
        
        if not setting:
            setting = IAMSettings(
                key="key_rotation_enabled",
                value_type="boolean"
            )
            db.add(setting)
        
        setting.set_typed_value(request.enabled)
        db.commit()
        
        # Audit log
        AuditService.log_action(
            db=db,
            user_id=current_user.id,
            action="key_rotation_toggle",
            resource_type="settings",
            resource_id=None,
            details={
                "enabled": request.enabled
            }
        )
        
        return {
            "success": True,
            "rotation_enabled": request.enabled,
            "message": f"Key rotation {'enabled' if request.enabled else 'disabled'}"
        }
    except Exception as e:
        logger.error(f"Failed to toggle key rotation: {e}", exc_info=True)
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to toggle key rotation: {str(e)}"
        )


@router.put("/encryption-keys/rotation-interval")
async def set_rotation_interval(
    request: KeyRotationIntervalRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_root_user)
):
    """Set key rotation interval (root only)"""
    try:
        # Validate interval
        if request.interval_days < 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Rotation interval must be at least 1 day"
            )
        
        setting = db.query(IAMSettings).filter(IAMSettings.key == "key_rotation_interval_days").first()
        
        if not setting:
            setting = IAMSettings(
                key="key_rotation_interval_days",
                value_type="integer"
            )
            db.add(setting)
        
        setting.set_typed_value(request.interval_days)
        db.commit()
        
        # Audit log
        AuditService.log_action(
            db=db,
            user_id=current_user.id,
            action="key_rotation_interval_set",
            resource_type="settings",
            resource_id=None,
            details={
                "interval_days": request.interval_days
            }
        )
        
        return {
            "success": True,
            "interval_days": request.interval_days,
            "message": f"Key rotation interval set to {request.interval_days} days"
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to set rotation interval: {e}", exc_info=True)
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to set rotation interval: {str(e)}"
        )

