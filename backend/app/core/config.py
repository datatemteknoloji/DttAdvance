from pydantic_settings import BaseSettings
from pydantic import Field
from typing import Optional
import os
from app.core.secret_manager import (
    get_master_key,
    decrypt_secret_with_master_key,
    get_master_key as _get_master_key_safe
)
from app.core.network_utils import (
    get_app_hostname,
    get_app_ip,
    get_app_domain,
    normalize_app_name_for_path
)
from app.core.logging import get_logger

logger = get_logger(__name__)


class Settings(BaseSettings):
    # ========== APPLICATION CONFIG ==========
    APP_NAME: str = Field(default="DttAdvance Enterprise Platform", description="Application name")
    APP_VERSION: str = Field(default="1.0.0", description="Application version")
    APP_BASE_DIR: str = Field(default="/datacop", description="Application base directory")
    APP_HOSTNAME: Optional[str] = Field(default=None, description="Application hostname (auto-detect if None)")
    APP_IP: Optional[str] = Field(default=None, description="Application IP address (auto-detect if None)")
    APP_DOMAIN: Optional[str] = Field(default=None, description="Application domain (auto-detect if None)")
    DEBUG: bool = False
    
    # ========== NETWORK CONFIG ==========
    BACKEND_PORT: int = Field(default=8000, description="Backend API port")
    FRONTEND_PORT: int = Field(default=3000, description="Frontend port")
    GRAFANA_PORT: int = Field(default=3001, description="Grafana port")
    NGINX_HTTP_PORT: int = Field(default=80, description="Nginx HTTP port")
    NGINX_HTTPS_PORT: int = Field(default=443, description="Nginx HTTPS port")
    POSTGRES_AUTH_PORT: int = Field(default=5432, description="PostgreSQL Auth port")
    POSTGRES_GRAFANA_PORT: int = Field(default=5433, description="PostgreSQL Grafana port")
    POSTGRES_GRAFANA_VMWARE_PORT: int = Field(default=5434, description="PostgreSQL Grafana VMware port")
    REDIS_PORT: int = Field(default=6379, description="Redis port")
    
    # ========== PATH CONFIG ==========
    # Note: These are resolved during installation, but can be overridden via environment variables
    NGINX_SSL_DIR: Optional[str] = Field(default=None, description="Nginx SSL directory")
    NGINX_CONF_PATH: Optional[str] = Field(default=None, description="Nginx config file path")
    BACKEND_CERTS_DIR: Optional[str] = Field(default=None, description="Backend certificates directory")
    KEYTABS_DIR: Optional[str] = Field(default=None, description="Kerberos keytabs directory")
    BACKUP_DIR: Optional[str] = Field(default=None, description="Backup directory")
    SETTINGS_FILE: Optional[str] = Field(default=None, description="Settings file path")
    LOG_DIR: Optional[str] = Field(default=None, description="Log directory")
    
    # ========== DATABASE CONFIG ==========
    POSTGRES_USER: str = "postgres"
    # Backward compatibility: POSTGRES_PASSWORD (plain) or ENCRYPTED_POSTGRES_PASSWORD
    POSTGRES_PASSWORD: str = "postgres123"
    ENCRYPTED_POSTGRES_PASSWORD: Optional[str] = Field(default=None, description="Encrypted PostgreSQL password")
    POSTGRES_DB: str = Field(default="datacop_db", description="PostgreSQL Auth database name")
    POSTGRES_HOST: str = "postgres-auth-db"
    POSTGRES_PORT: int = 5432
    
    # Grafana DB
    GRAFANA_DB_USER: str = "grafana"
    # Backward compatibility: GRAFANA_DB_PASSWORD (plain) or ENCRYPTED_GRAFANA_DB_PASSWORD
    GRAFANA_DB_PASSWORD: str = "grafana123"
    ENCRYPTED_GRAFANA_DB_PASSWORD: Optional[str] = Field(default=None, description="Encrypted Grafana DB password")
    GRAFANA_DB_NAME: str = Field(default="grafana_db", description="Grafana database name")
    GRAFANA_DB_HOST: str = "postgres-grafana-db"
    GRAFANA_DB_PORT: int = 5432
    
    # PostgreSQL Grafana VMware DB
    GRAFANA_VMWARE_DB_USER: str = Field(default="grafana_vmware", description="Grafana VMware DB username")
    GRAFANA_VMWARE_DB_PASSWORD: str = Field(default="grafana_vmware123", description="Grafana VMware DB password")
    GRAFANA_VMWARE_DB_HOST: str = Field(default="postgres-grafana-vmware-db", description="Grafana VMware DB host")
    GRAFANA_VMWARE_DB_PORT: int = Field(default=5432, description="Grafana VMware DB port")
    POSTGRES_GRAFANA_VMWARE_DB_NAME: str = Field(default="grafana_vmware_db", description="Grafana VMware database name")
    ENCRYPTED_GRAFANA_VMWARE_DB_PASSWORD: Optional[str] = Field(default=None, description="Encrypted Grafana VMware DB password")
    
    # Root User Password
    # Backward compatibility: ROOT_PASSWORD (plain) or ENCRYPTED_ROOT_PASSWORD
    ROOT_PASSWORD: str = Field(default="root123", description="Root user password")
    ENCRYPTED_ROOT_PASSWORD: Optional[str] = Field(default=None, description="Encrypted root user password")
    
    # Container names (optional, defaults based on service names)
    POSTGRES_AUTH_CONTAINER: str = Field(default="postgres-auth-db", description="PostgreSQL Auth container name")
    POSTGRES_GRAFANA_CONTAINER: str = Field(default="postgres-grafana-db", description="PostgreSQL Grafana container name")
    POSTGRES_GRAFANA_VMWARE_CONTAINER: str = Field(default="postgres-grafana-vmware-db", description="PostgreSQL Grafana VMware container name")
    
    # Redis
    REDIS_HOST: str = "redis"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    # Backward compatibility: REDIS_PASSWORD (plain) or ENCRYPTED_REDIS_PASSWORD
    REDIS_PASSWORD: Optional[str] = Field(default=None, description="Redis password (optional)")
    ENCRYPTED_REDIS_PASSWORD: Optional[str] = Field(default=None, description="Encrypted Redis password")
    
    # ========== MASTER KEY MANAGEMENT ==========
    # Master encryption key for decrypting other secrets
    # Priority: Environment variable → Key file (/etc/datacop/master.key) → Error
    MASTER_ENCRYPTION_KEY: Optional[str] = Field(default=None, description="Master encryption key (environment variable)")
    MASTER_KEY_FILE: str = Field(default="/etc/datacop/master.key", description="Master key file path (fallback)")
    
    # ========== JWT CONFIG ==========
    # Backward compatibility: SECRET_KEY (plain) or ENCRYPTED_SECRET_KEY
    SECRET_KEY: str = "your-secret-key-change-in-production"
    ENCRYPTED_SECRET_KEY: Optional[str] = Field(default=None, description="Encrypted JWT secret key")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30  # 30 days
    
    # ========== LICENSE CONFIG ==========
    LICENSE_PUBLIC_KEY: Optional[str] = Field(default=None, description="RSA public key (base64 encoded PEM) for license signature verification")
    
    # ========== ENCRYPTION CONFIG ==========
    # Backward compatibility: ENCRYPTION_KEY (plain) or ENCRYPTED_ENCRYPTION_KEY
    # Default Fernet key for development (CHANGE IN PRODUCTION!)
    # In production, set ENCRYPTION_KEY environment variable
    # This is a valid Fernet key (base64url encoded 32 bytes)
    ENCRYPTION_KEY: str = Field(
        default="AewZcO6NnqGAFz41lpuNpSJdioyb7kVE25hziDeuP2Y=",
        description="Fernet encryption key for vCenter credentials"
    )
    ENCRYPTED_ENCRYPTION_KEY: Optional[str] = Field(default=None, description="Encrypted Fernet encryption key")
    
    # vCenter Scheduler
    VCENTER_SYNC_INTERVAL_MINUTES: int = 5
    
    # Frontend Base URL (HTML5 Console için WMKS SDK absolute URL)
    # Priority: Request headers (X-Forwarded-Host) > Config > Environment variable > Hardcoded fallback
    # Auto-detect from request headers if None (recommended)
    FRONTEND_BASE_URL: Optional[str] = Field(default=None, description="Frontend base URL for HTML5 console (auto-detect from request if None)")
    
    # Grafana
    # Internal URL (container içi erişim için)
    GRAFANA_URL: str = "http://grafana:3000"
    # External URL (tarayıcıdan erişim için)
    # NOT: Bu değer artık kullanılmıyor - Grafana URL'leri request'ten dinamik olarak alınıyor
    # Backend'de request headers'dan (X-Forwarded-Host veya host) hostname alınıyor
    # Bu sayede IP veya hostname ile erişim otomatik olarak çalışır
    # GRAFANA_EXTERNAL_URL: str = "http://datacop.datatem.local:3001"  # Kullanılmıyor, kaldırıldı
    GRAFANA_ADMIN_USER: str = "admin"
    # Backward compatibility: GRAFANA_ADMIN_PASSWORD (plain) or ENCRYPTED_GRAFANA_ADMIN_PASSWORD
    GRAFANA_ADMIN_PASSWORD: str = "admin123"
    ENCRYPTED_GRAFANA_ADMIN_PASSWORD: Optional[str] = Field(default=None, description="Encrypted Grafana admin password")
    
    # ========== INTERNAL API SECURITY ==========
    # Backward compatibility: INTERNAL_API_TOKEN (plain) or ENCRYPTED_INTERNAL_API_TOKEN
    INTERNAL_API_TOKEN: str = "datacop-internal-token"
    ENCRYPTED_INTERNAL_API_TOKEN: Optional[str] = Field(default=None, description="Encrypted internal API token")
    
    # CORS - Phase 3.5: CORS Hardening - Whitelist-based CORS
    # Note: Wildcard (*) cannot be used with allow_credentials=True
    # Explicit whitelist of allowed origins (no regex)
    # Subdomain validation: *.datatem.local will be allowed if datatem.local is in list
    CORS_ORIGINS: list = [
        "http://localhost:3000",
        "http://frontend:3000",
        "http://127.0.0.1:3000",
        # Production domains (subdomain validation will allow *.datatem.local)
        "https://datacop.datatem.local",
        "https://datatem.local",
        # IP address access (for direct IP access)
        "https://192.168.1.64",
        "http://192.168.1.64",
    ]
    
    # SSL
    SSL_CERT_PATH: Optional[str] = None
    SSL_KEY_PATH: Optional[str] = None
    
    # OWASP ZAP Configuration
    OWASP_ZAP_URL: str = "http://owasp-zap:8090"
    OWASP_ZAP_API_KEY: str = Field(
        default="",
        description="OWASP ZAP API key for authentication (empty if API key disabled)"
    )
    OWASP_ZAP_SCAN_MODE: str = "passive"  # "passive" or "active"
    OWASP_ZAP_TIMEOUT: int = 600  # 10 minutes timeout for scans
    
    # SQLMap Configuration (DEPRECATED - removed in favor of OWASP ZAP)
    SQLMAP_TIMEOUT: int = 300  # 5 minutes timeout for SQL injection scans
    SQLMAP_WHITELIST_ENDPOINTS: str = Field(
        default='["/api/v1/auth/login", "/api/v1/vms"]',
        description="JSON list of endpoints to test (whitelist) - DEPRECATED"
    )
    
    # Trivy Configuration
    TRIVY_BINARY: str = Field(
        default="trivy",
        description="Trivy binary path (should be in PATH)"
    )
    TRIVY_TIMEOUT: int = Field(
        default=600,
        description="Trivy scan timeout in seconds (default: 10 minutes)"
    )
    TRIVY_SCAN_CONTAINERS: bool = Field(
        default=True,
        description="Enable Trivy container scanning"
    )
    TRIVY_SCAN_HOST: bool = Field(
        default=False,
        description="Enable Trivy host OS filesystem scanning (disabled by default - only scan Docker containers/images)"
    )
    TRIVY_SCAN_IMAGES: bool = Field(
        default=True,
        description="Enable Trivy Docker image scanning"
    )
    
    # Nuclei Configuration
    NUCLEI_BINARY: str = Field(
        default="nuclei",
        description="Nuclei binary path (should be in PATH)"
    )
    NUCLEI_TIMEOUT: int = Field(
        default=600,
        description="Nuclei scan timeout in seconds (default: 10 minutes)"
    )
    NUCLEI_TARGET: Optional[str] = Field(
        default=None,
        description="Nuclei target IP/hostname for OS/network scanning (auto-detect if not set)"
    )
    NUCLEI_TEMPLATES_PATH: str = Field(
        default="",
        description="Nuclei templates path (empty = use default templates)"
    )
    NUCLEI_RATE_LIMIT: int = Field(
        default=150,
        description="Nuclei rate limit (requests per second)"
    )
    NUCLEI_SEVERITY: str = Field(
        default="critical,high,medium",
        description="Nuclei severity filter (comma-separated: critical,high,medium,low,info)"
    )
    
    # Session Management
    SESSION_TIMEOUT_MINUTES: int = 30  # Idle timeout (30 minutes)
    MAX_CONCURRENT_SESSIONS: int = 5  # Maximum concurrent sessions per user
    
    class Config:
        env_file = ".env"
        case_sensitive = True
        # If environment variable is empty, use default value
        env_ignore_empty = True
    
    # ========== PROPERTIES FOR BACKWARD COMPATIBILITY AND AUTO-RESOLUTION ==========
    
    def _get_decrypted_value(self, encrypted_key: str, plain_key: str, default_value: str) -> str:
        """
        Get decrypted value with backward compatibility.
        Priority: Encrypted value → Plain value → Default value
        
        Args:
            encrypted_key: Name of encrypted field
            plain_key: Name of plain field
            default_value: Default value if neither exists
        
        Returns:
            str: Decrypted or plain value
        """
        encrypted_value = getattr(self, encrypted_key, None)
        if encrypted_value:
            try:
                # Try to decrypt
                master_key = None
                try:
                    master_key = get_master_key()
                except ValueError:
                    # Master key not available, fall back to plain value
                    logger.debug(f"Master key not available, using plain value for {plain_key}")
                    return getattr(self, plain_key, default_value)
                
                decrypted = decrypt_secret_with_master_key(encrypted_value, master_key)
                logger.debug(f"Using decrypted value for {plain_key}")
                return decrypted
            except Exception as e:
                logger.warning(f"Failed to decrypt {encrypted_key}: {e}, falling back to plain value")
                return getattr(self, plain_key, default_value)
        
        # Use plain value
        plain_value = getattr(self, plain_key, None)
        if plain_value:
            logger.debug(f"Using plain value for {plain_key} (backward compatibility)")
            return plain_value
        
        return default_value
    
    @property
    def resolved_postgres_password(self) -> str:
        """Get PostgreSQL password (decrypted if encrypted, plain if not)"""
        return self._get_decrypted_value("ENCRYPTED_POSTGRES_PASSWORD", "POSTGRES_PASSWORD", "postgres123")
    
    @property
    def resolved_grafana_db_password(self) -> str:
        """Get Grafana DB password (decrypted if encrypted, plain if not)"""
        return self._get_decrypted_value("ENCRYPTED_GRAFANA_DB_PASSWORD", "GRAFANA_DB_PASSWORD", "grafana123")
    
    @property
    def resolved_grafana_vmware_db_password(self) -> str:
        """Get Grafana VMware DB password (decrypted if encrypted, plain if not)"""
        return self._get_decrypted_value("ENCRYPTED_GRAFANA_VMWARE_DB_PASSWORD", "GRAFANA_VMWARE_DB_PASSWORD", "grafana_vmware123")
    
    @property
    def resolved_root_password(self) -> str:
        """Get root user password (decrypted if encrypted, plain if not)"""
        return self._get_decrypted_value("ENCRYPTED_ROOT_PASSWORD", "ROOT_PASSWORD", "root123")
    
    @property
    def resolved_secret_key(self) -> str:
        """Get JWT secret key (decrypted if encrypted, plain if not)"""
        return self._get_decrypted_value("ENCRYPTED_SECRET_KEY", "SECRET_KEY", "your-secret-key-change-in-production")
    
    @property
    def resolved_encryption_key(self) -> str:
        """Get Fernet encryption key (decrypted if encrypted, plain if not)"""
        return self._get_decrypted_value("ENCRYPTED_ENCRYPTION_KEY", "ENCRYPTION_KEY", "AewZcO6NnqGAFz41lpuNpSJdioyb7kVE25hziDeuP2Y=")
    
    @property
    def resolved_grafana_admin_password(self) -> str:
        """Get Grafana admin password (decrypted if encrypted, plain if not)"""
        return self._get_decrypted_value("ENCRYPTED_GRAFANA_ADMIN_PASSWORD", "GRAFANA_ADMIN_PASSWORD", "admin123")
    
    @property
    def resolved_internal_api_token(self) -> str:
        """Get internal API token (decrypted if encrypted, plain if not)"""
        return self._get_decrypted_value("ENCRYPTED_INTERNAL_API_TOKEN", "INTERNAL_API_TOKEN", "datacop-internal-token")
    
    @property
    def resolved_redis_password(self) -> Optional[str]:
        """Get Redis password (decrypted if encrypted, plain if not, None if not set)"""
        encrypted_value = getattr(self, "ENCRYPTED_REDIS_PASSWORD", None)
        if encrypted_value:
            try:
                master_key = get_master_key()
                return decrypt_secret_with_master_key(encrypted_value, master_key)
            except Exception as e:
                logger.warning(f"Failed to decrypt ENCRYPTED_REDIS_PASSWORD: {e}, falling back to plain value")
                return getattr(self, "REDIS_PASSWORD", None)
        return getattr(self, "REDIS_PASSWORD", None)
    
    @property
    def resolved_hostname(self) -> str:
        """Get application hostname (auto-detect if not set)"""
        if self.APP_HOSTNAME:
            return self.APP_HOSTNAME
        return get_app_hostname()
    
    @property
    def resolved_ip(self) -> str:
        """Get application IP (auto-detect if not set)"""
        if self.APP_IP:
            return self.APP_IP
        return get_app_ip()
    
    @property
    def resolved_domain(self) -> Optional[str]:
        """Get application domain (auto-detect if not set)"""
        if self.APP_DOMAIN:
            return self.APP_DOMAIN
        return get_app_domain()
    
    @property
    def resolved_nginx_ssl_dir(self) -> str:
        """Get resolved Nginx SSL directory path"""
        if self.NGINX_SSL_DIR:
            return self.NGINX_SSL_DIR
        from app.core.path_utils import resolve_path_template
        return resolve_path_template(f"{self.APP_BASE_DIR}/docker/nginx/ssl")
    
    @property
    def resolved_nginx_conf_path(self) -> str:
        """Get resolved Nginx config file path"""
        if self.NGINX_CONF_PATH:
            return self.NGINX_CONF_PATH
        from app.core.path_utils import resolve_path_template
        return resolve_path_template(f"{self.APP_BASE_DIR}/docker/nginx/nginx.conf")
    
    @property
    def resolved_backend_certs_dir(self) -> str:
        """Get resolved backend certificates directory path"""
        if self.BACKEND_CERTS_DIR:
            return self.BACKEND_CERTS_DIR
        from app.core.path_utils import resolve_path_template
        return resolve_path_template(f"{self.APP_BASE_DIR}/backend/certs")
    
    @property
    def resolved_keytabs_dir(self) -> str:
        """Get resolved keytabs directory path"""
        if self.KEYTABS_DIR:
            return self.KEYTABS_DIR
        from app.core.path_utils import resolve_path_template
        return resolve_path_template(f"{self.APP_BASE_DIR}/keytabs")
    
    @property
    def resolved_backup_dir(self) -> str:
        """Get resolved backup directory path"""
        if self.BACKUP_DIR:
            return self.BACKUP_DIR
        from app.core.path_utils import resolve_path_template
        return resolve_path_template(f"{self.APP_BASE_DIR}/backup")
    
    @property
    def resolved_settings_file(self) -> str:
        """Get resolved settings file path"""
        if self.SETTINGS_FILE:
            return self.SETTINGS_FILE
        from app.core.path_utils import resolve_path_template
        return resolve_path_template(f"{self.APP_BASE_DIR}/settings.json")
    
    @property
    def resolved_log_dir(self) -> str:
        """Get resolved log directory path"""
        if self.LOG_DIR:
            return self.LOG_DIR
        from app.core.path_utils import resolve_path_template
        app_name_normalized = normalize_app_name_for_path(self.APP_NAME)
        return resolve_path_template(f"/var/log/{app_name_normalized}")


settings = Settings()

