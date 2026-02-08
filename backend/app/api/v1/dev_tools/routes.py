from fastapi import APIRouter, Depends, Query, HTTPException, status, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime, timedelta
import subprocess
import os
import json
from pathlib import Path
import docker
from functools import lru_cache
import redis
import hashlib

from app.core.database import get_db
from app.core.dependencies import get_current_root_user
from app.models.user import User
from app.models.vulnerability_scan import VulnerabilityScan, ScanStatus
from app.repositories.vulnerability_scan_repository import VulnerabilityScanRepository
from app.core.logging import get_logger
from app.core.config import settings

router = APIRouter()
logger = get_logger(__name__)

# Docker client singleton (performance optimization)
_docker_client = None
_docker_compatibility_checked = False

# Redis client for caching
_redis_client = None

# TTL configuration (in seconds) - adaptive based on log type
TTL_CONFIG = {
    "backend": 60,      # 1 minute (frequently changing)
    "frontend": 60,     # 1 minute
    "nginx": 120,       # 2 minutes
    "celery": 120,      # 2 minutes
    "postgresql": 300,  # 5 minutes
    "redis": 300,       # 5 minutes
    "audit": 600,       # 10 minutes (less frequently changing)
    "security": 600,    # 10 minutes
    "docker": 180,      # 3 minutes
    "monitoring": 300,  # 5 minutes
}

DEFAULT_TTL = 300  # 5 minutes default


def parse_timestamp(timestamp_str: str) -> Optional[datetime]:
    """Parse timestamp string to datetime object"""
    if not timestamp_str:
        return None
    
    # Common timestamp formats
    formats = [
        "%Y-%m-%dT%H:%M:%S.%fZ",  # 2024-01-12T10:30:45.123456789Z
        "%Y-%m-%dT%H:%M:%SZ",      # 2024-01-12T10:30:45Z
        "%Y-%m-%d %H:%M:%S",       # 2024-01-12 10:30:45
        "%Y-%m-%d %H:%M:%S.%f",    # 2024-01-12 10:30:45.123456
    ]
    
    for fmt in formats:
        try:
            dt = datetime.strptime(timestamp_str, fmt)
            # Z suffix means UTC, assume UTC if Z is present
            if timestamp_str.endswith('Z'):
                # Already UTC, return as is
                return dt
            return dt
        except ValueError:
            continue
    
    # Try ISO format (more flexible) - handle various formats
    try:
        # Remove Z suffix if present
        clean_str = timestamp_str.replace('Z', '')
        # Remove timezone offset if present (+00:00, -05:00, etc.)
        if '+' in clean_str:
            clean_str = clean_str.split('+')[0]
        elif len(clean_str) > 10 and clean_str[-6] == '-' and clean_str[-3] == ':':
            # Format: 2024-01-12T10:30:45-05:00
            clean_str = clean_str[:-6]
        
        if '.' in clean_str:
            # Has microseconds/nanoseconds
            parts = clean_str.split('.')
            base = parts[0]
            micro_str = parts[1][:6]  # Max 6 digits for microseconds
            return datetime.strptime(f"{base}.{micro_str}", "%Y-%m-%dT%H:%M:%S.%f")
        else:
            return datetime.strptime(clean_str, "%Y-%m-%dT%H:%M:%S")
    except Exception:
        pass
    
    return None


def get_redis_client():
    """Get Redis client for caching"""
    global _redis_client
    if _redis_client is None:
        try:
            _redis_client = redis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                db=settings.REDIS_DB,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=5
            )
            _redis_client.ping()
            logger.debug("Redis client initialized for log caching")
        except Exception as e:
            logger.warning(f"Redis connection failed for log caching: {e}. Caching will be disabled.")
            _redis_client = None
    return _redis_client


def get_cache_key(service: str, log_type: str, lines: int, page: int, search: Optional[str] = None, seconds_back: Optional[int] = None, order_by: Optional[str] = None, order: Optional[str] = None) -> str:
    """Generate cache key for logs"""
    key_parts = [f"logs:{service}:{log_type}:{lines}:{page}"]
    if search:
        key_parts.append(f"search:{search}")
    if seconds_back:
        key_parts.append(f"seconds:{seconds_back}")
    if order_by:
        key_parts.append(f"order_by:{order_by}")
    if order:
        key_parts.append(f"order:{order}")
    return ":".join(key_parts)


def get_vulnerability_cache_key(scan_id: int, updated_at: datetime) -> str:
    """Generate cache key for vulnerability scan results based on scan ID and updated timestamp"""
    key_data = f"{scan_id}:{updated_at.isoformat()}"
    key_hash = hashlib.md5(key_data.encode()).hexdigest()[:16]  # Use first 16 chars for shorter key
    return f"vulnerability_scan:latest:{key_hash}"


def invalidate_vulnerability_cache():
    """Invalidate vulnerability scan cache (called when scan starts/completes/deletes)"""
    redis_client = get_redis_client()
    if not redis_client:
        return
    
    try:
        # Delete all vulnerability scan cache keys (pattern match)
        keys = redis_client.keys("vulnerability_scan:latest:*")
        if keys:
            redis_client.delete(*keys)
            logger.debug(f"Invalidated {len(keys)} vulnerability scan cache keys")
    except Exception as e:
        logger.warning(f"Failed to invalidate vulnerability cache: {e}")


def get_cached_logs(service: str, log_type: str, lines: int, page: int, search: Optional[str] = None, seconds_back: Optional[int] = None, order_by: Optional[str] = None, order: Optional[str] = None) -> Optional[dict]:
    """Get logs from cache"""
    redis_client = get_redis_client()
    if not redis_client:
        return None
    
    try:
        cache_key = get_cache_key(service, log_type, lines, page, search, seconds_back, order_by, order)
        cached = redis_client.get(cache_key)
        if cached:
            return json.loads(cached)
    except Exception as e:
        logger.warning(f"Failed to get cached logs: {e}")
    
    return None


def set_cached_logs(service: str, log_type: str, lines: int, page: int, logs_data: dict, search: Optional[str] = None, seconds_back: Optional[int] = None, order_by: Optional[str] = None, order: Optional[str] = None):
    """Cache logs"""
    redis_client = get_redis_client()
    if not redis_client:
        return
    
    try:
        cache_key = get_cache_key(service, log_type, lines, page, search, seconds_back, order_by, order)
        ttl = TTL_CONFIG.get(service, DEFAULT_TTL)
        
        # Convert LogEntry objects to dict for JSON serialization
        serializable_data = {}
        for key, value in logs_data.items():
            if key == "logs" and isinstance(value, list):
                # Convert LogEntry objects to dict
                serializable_data[key] = [log.model_dump() if hasattr(log, 'model_dump') else dict(log) if isinstance(log, BaseModel) else log for log in value]
            else:
                serializable_data[key] = value
        
        redis_client.setex(cache_key, ttl, json.dumps(serializable_data))
    except Exception as e:
        logger.warning(f"Failed to cache logs: {e}")


@lru_cache(maxsize=1)
def get_docker_client():
    """Get Docker client singleton (cached for performance)"""
    global _docker_client
    if _docker_client is None:
        try:
            _docker_client = docker.from_env()
            # Test connection
            _docker_client.ping()
            logger.debug("Docker client initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize Docker client: {e}")
            _docker_client = None  # Set to None to avoid repeated attempts
            return None
    return _docker_client


def check_docker_compatibility() -> Optional[dict]:
    """
    Docker Engine ve Docker SDK uyumluluğunu kontrol eder.
    Returns compatibility info or None if check fails.
    """
    global _docker_compatibility_checked
    
    if _docker_compatibility_checked:
        return None  # Already checked, avoid repeated checks
    
    try:
        client = get_docker_client()
        if client is None:
            return None
        version_info = client.version()
        engine_version = version_info.get('Version', 'unknown')
        api_version = version_info.get('ApiVersion', 'unknown')
        sdk_version = docker.__version__
        
        # Parse version (e.g., "24.0.7" -> major=24, minor=0)
        try:
            version_parts = engine_version.split('.')
            major = int(version_parts[0])
            minor = int(version_parts[1]) if len(version_parts) > 1 else 0
        except (ValueError, IndexError):
            major, minor = 0, 0
        
        # Docker Engine 20.10+ kontrolü (Docker SDK 6.0+ için gerekli)
        compatible = major > 20 or (major == 20 and minor >= 10)
        
        if not compatible:
            logger.warning(
                f"Docker Engine {engine_version} may not be fully compatible with Docker SDK {sdk_version}. "
                f"Recommended: Docker Engine 20.10+"
            )
        else:
            logger.debug(
                f"Docker compatibility check passed: Engine {engine_version}, SDK {sdk_version}, API {api_version}"
            )
        
        _docker_compatibility_checked = True
        
        return {
            "engine_version": engine_version,
            "api_version": api_version,
            "sdk_version": sdk_version,
            "compatible": compatible
        }
    except Exception as e:
        logger.warning(f"Failed to check Docker compatibility: {e}")
        _docker_compatibility_checked = True  # Mark as checked to avoid repeated failures
        return None


class LogEntry(BaseModel):
    timestamp: Optional[str] = None
    level: Optional[str] = None
    message: str


class LogResponse(BaseModel):
    logs: List[LogEntry]
    total_lines: int
    service: str
    log_type: str
    page: Optional[int] = None
    page_size: Optional[int] = None
    total_pages: Optional[int] = None


class LogCountResponse(BaseModel):
    service: str
    counts: dict  # {"all": 100, "error": 5, "warning": 10, "info": 50, "debug": 35}


class VulnerabilityScanResult(BaseModel):
    tool: str
    status: str
    vulnerabilities: List[dict]
    scan_date: Optional[datetime] = None
    summary: dict


class VulnerabilityScanResponse(BaseModel):
    frontend: Optional[VulnerabilityScanResult] = None
    backend: Optional[VulnerabilityScanResult] = None
    owasp_zap: Optional[VulnerabilityScanResult] = None
    nuclei: Optional[VulnerabilityScanResult] = None
    trivy: Optional[VulnerabilityScanResult] = None


def read_docker_logs(container_name: str, lines: int = 1000, log_type: str = "all", seconds_back: Optional[int] = None) -> List[LogEntry]:
    """Docker container loglarını okur (Docker Python client kullanarak)"""
    try:
        # Container name whitelist (command injection koruması)
        allowed_containers = [
            "fastapi-backend",
            "react-frontend",
            "nginx",
            "celery-worker",
            "postgres-auth-db",
            "redis",
            "prometheus-vmware",
        ]
        
        # Container name validation
        if container_name not in allowed_containers:
            return [LogEntry(message=f"Access denied: Invalid container name")]
        
        # lines parametresi validation
        lines = max(1, min(10000, int(lines)))
        
        # log_type validation
        allowed_log_types = ["all", "error", "warning", "info", "debug"]
        if log_type not in allowed_log_types:
            log_type = "all"
        
        # Docker client al (singleton, performans için)
        client = get_docker_client()
        if client is None:
            return [LogEntry(message="Docker client not available. Docker socket may not be accessible.")]
        
        # İlk çağrıda uyumluluk kontrolü yap (sadece bir kez)
        if not _docker_compatibility_checked:
            try:
                check_docker_compatibility()
            except Exception:
                pass  # Ignore compatibility check failures
        
        # Container'ı bul (container_name whitelist'ten geldiği için güvenli)
        try:
            container = client.containers.get(container_name)
        except docker.errors.NotFound:
            return [LogEntry(message=f"Container not found: {container_name}")]
        except Exception as e:
            return [LogEntry(message=f"Error accessing Docker: {str(e)}")]
        
        # Logları oku
        try:
            # tail parametresi ile son N satırı al
            log_output = container.logs(tail=lines, timestamps=True)
            
            # Bytes ise decode et
            if isinstance(log_output, bytes):
                log_output = log_output.decode('utf-8', errors='replace')
            
            log_lines = log_output.split('\n')
            logs = []
            
            # "Son X saniye" filtresi için zaman hesapla
            cutoff_time = None
            if seconds_back:
                cutoff_time = datetime.utcnow() - timedelta(seconds=seconds_back)
            
            for line in log_lines:
                if not line.strip():
                    continue
                
                # Docker log formatı: "2024-01-12T10:30:45.123456789Z MESSAGE"
                # veya JSON formatı
                timestamp = None
                timestamp_dt = None
                level = None
                message = line
                
                # Timestamp parse et (Docker log formatı)
                if 'T' in line and 'Z' in line:
                    try:
                        # Docker timestamp formatı: "2024-01-12T10:30:45.123456789Z MESSAGE"
                        parts = line.split(' ', 1)
                        if len(parts) == 2:
                            timestamp_str = parts[0]
                            message = parts[1]
                            timestamp = timestamp_str
                            # Parse datetime for filtering
                            timestamp_dt = parse_timestamp(timestamp_str)
                    except Exception:
                        pass
                
                # JSON log formatı kontrolü
                try:
                    log_data = json.loads(message)
                    timestamp = log_data.get("timestamp") or log_data.get("time") or timestamp
                    level = log_data.get("level") or log_data.get("severity")
                    message = log_data.get("message") or log_data.get("msg") or message
                    # JSON'dan timestamp parse et
                    if timestamp and not timestamp_dt:
                        timestamp_dt = parse_timestamp(timestamp)
                except (json.JSONDecodeError, AttributeError):
                    # Plain text log
                    pass
                
                # "Son X saniye" filtresi
                if cutoff_time and timestamp_dt:
                    if timestamp_dt < cutoff_time:
                        continue  # Bu log çok eski, atla
                
                # Hızlı level detection (regex yerine string operations)
                # Öncelik: Log formatı kontrolü (başta level: formatı) -> Genel kelime araması
                if not level:
                    message_upper = message.upper().strip()
                    
                    # Önce log formatını kontrol et (başta level: formatı)
                    # Örnek: "INFO: message", "ERROR: message", "WARNING: message"
                    # Bu formatlar kesin, öncelikli kontrol
                    if message_upper.startswith('INFO:'):
                        level = 'info'
                    elif message_upper.startswith('ERROR:'):
                        level = 'error'
                    elif message_upper.startswith('WARNING:') or message_upper.startswith('WARN:'):
                        level = 'warning'
                    elif message_upper.startswith('DEBUG:'):
                        level = 'debug'
                    elif message_upper.startswith('CRITICAL:') or message_upper.startswith('CRIT:'):
                        level = 'error'
                    elif message_upper.startswith('FATAL:'):
                        level = 'error'
                    # Genel kelime araması (sadece format bulunamazsa ve başta level: yoksa)
                    # ÖNEMLİ: "INFO:" ile başlayan loglarda "ERROR" kelimesi geçse bile info olarak kalmalı
                    elif not message_upper.startswith(('INFO:', 'ERROR:', 'WARNING:', 'WARN:', 'DEBUG:', 'CRITICAL:', 'CRIT:', 'FATAL:')):
                        # Format yoksa genel arama yap
                        if 'ERROR' in message_upper or 'CRIT' in message_upper or 'FATAL' in message_upper:
                            level = 'error'
                        elif 'WARN' in message_upper:
                            level = 'warning'
                        elif 'INFO' in message_upper:
                            level = 'info'
                        elif 'DEBUG' in message_upper:
                            level = 'debug'
                
                # log_type filtreleme (parse öncesi)
                if log_type != "all" and level != log_type:
                    continue
                
                logs.append(LogEntry(
                    timestamp=timestamp,
                    level=level,
                    message=message
                ))
            
            return logs
        except Exception as e:
            return [LogEntry(message=f"Error reading container logs: {str(e)}")]
    except docker.errors.DockerException as e:
        return [LogEntry(message=f"Docker error: {str(e)}")]
    except Exception as e:
        return [LogEntry(message=f"Error: {str(e)}")]


def read_file_logs(file_path: str, lines: int = 1000) -> List[LogEntry]:
    """Dosya tabanlı logları okur"""
    try:
        # Path traversal koruması: sadece whitelist'teki path'ler kullanılabilir
        # Use resolved log dir from config
        from app.core.config import settings
        log_dir = settings.resolved_log_dir
        allowed_paths = [
            "/var/log/docker.log",
            f"{log_dir}/audit.log",
            f"{log_dir}/security.log",
        ]
        
        # Normalize path (trailing slash, .., symlink kontrolü)
        normalized_path = os.path.normpath(file_path)
        
        # Whitelist kontrolü
        if normalized_path not in allowed_paths:
            return [LogEntry(message=f"Access denied: Invalid log file path")]
        
        if not os.path.exists(normalized_path):
            # Log dosyası yoksa bilgilendirici mesaj döndür (hata değil, normal durum olabilir)
            # Örneğin: syslog servisi kapalıysa veya henüz log oluşturulmamışsa
            return [LogEntry(message=f"Log file not found: {normalized_path}. This is normal if the service is not running or no logs have been generated yet.")]
        
        # Path traversal kontrolü: normalized path hala allowed_paths içinde mi?
        if not any(normalized_path.startswith(allowed) for allowed in allowed_paths):
            return [LogEntry(message=f"Access denied: Path traversal detected")]
        
        # lines parametresi validation (zaten Query'de yapılıyor ama ekstra güvenlik)
        lines = max(1, min(10000, int(lines)))
        
        # tail komutu ile son N satırı oku (parametreler whitelist'ten geldiği için güvenli)
        result = subprocess.run(
            ["tail", "-n", str(lines), normalized_path],
            capture_output=True,
            text=True,
            timeout=30
        )
        
        if result.returncode != 0:
            return [LogEntry(message=f"Error reading file: {result.stderr}")]
        
        log_lines = result.stdout.split('\n')
        logs = []
        
        for line in log_lines:
            if not line.strip():
                continue
            
            logs.append(LogEntry(message=line))
        
        return logs
    except Exception as e:
        return [LogEntry(message=f"Error: {str(e)}")]


@router.get("/logs", response_model=LogResponse)
async def get_logs(
    service: str = Query(..., description="Service name (backend, frontend, nginx, celery, postgresql, redis, docker, monitoring)"),
    log_type: str = Query("all", description="Log type (all, error, warning, info, debug)"),
    lines: int = Query(1000, ge=1, le=10000, description="Number of lines to read"),
    search: Optional[str] = Query(None, description="Search term in log messages"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(100, ge=10, le=500, description="Number of logs per page"),
    seconds_back: Optional[int] = Query(None, ge=1, le=3600, description="Show only logs from last N seconds"),
    order_by: str = Query("timestamp", description="Sort by field (timestamp, message)"),
    order: str = Query("desc", description="Sort order (asc, desc)"),
    current_user: User = Depends(get_current_root_user),
):
    """Get logs for a specific service with pagination, search, and caching"""
    
    # Get resolved log dir from config
    from app.core.config import settings
    log_dir = settings.resolved_log_dir
    
    # Cache kontrolü
    cached_result = get_cached_logs(service, log_type, lines, page, search, seconds_back, order_by, order)
    if cached_result:
        logger.debug(f"Cache hit for logs: {service}:{log_type}:{page}")
        return LogResponse(**cached_result)
    
    # Service ve log type mapping
    service_config = {
        "backend": {
            "container": "fastapi-backend",
            "file": None,
        },
        "frontend": {
            "container": "react-frontend",
            "file": None,
        },
        "nginx": {
            "container": "nginx",
            "file": None,
        },
        "celery": {
            "container": "celery-worker",
            "file": None,
        },
        "postgresql": {
            "container": "postgres-auth-db",
            "file": None,
        },
        "redis": {
            "container": "redis",
            "file": None,
        },
        "docker": {
            "container": None,
            "file": "/var/log/docker.log",
        },
        "monitoring": {
            "container": "prometheus-vmware",
            "file": None,
        },
        "audit": {
            "container": None,
            "file": f"{log_dir}/audit.log",
        },
        "security": {
            "container": None,
            "file": f"{log_dir}/security.log",
        },
    }
    
    if service not in service_config:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown service: {service}"
        )
    
    config = service_config[service]
    
    # Container logları
    if config["container"]:
        logs = read_docker_logs(config["container"], lines, log_type, seconds_back)
    # Dosya logları
    elif config["file"]:
        logs = read_file_logs(config["file"], lines)
        # File logs için seconds_back filtreleme (basit implementasyon)
        if seconds_back:
            cutoff_time = datetime.utcnow() - timedelta(seconds=seconds_back)
            filtered_logs = []
            for log in logs:
                if log.timestamp:
                    log_time = parse_timestamp(log.timestamp)
                    if log_time and log_time >= cutoff_time:
                        filtered_logs.append(log)
                    elif not log_time:
                        # Timestamp parse edilemezse dahil et
                        filtered_logs.append(log)
                else:
                    # Timestamp yoksa dahil et (eski loglar olabilir)
                    filtered_logs.append(log)
            logs = filtered_logs
    else:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Service configuration error"
        )
    
    # Search filtreleme (eğer search term varsa)
    if search:
        search_lower = search.lower()
        logs = [
            log for log in logs 
            if search_lower in log.message.lower()
        ]
    
    # Sıralama
    if order_by in ['timestamp', 'message']:
        reverse_order = (order.lower() == 'desc')
        
        if order_by == 'timestamp':
            # Timestamp'e göre sırala
            def sort_key(log: LogEntry):
                if not log.timestamp:
                    return datetime.min if reverse_order else datetime.max
                try:
                    parsed = parse_timestamp(log.timestamp)
                    return parsed if parsed else (datetime.min if reverse_order else datetime.max)
                except Exception:
                    return datetime.min if reverse_order else datetime.max
            
            logs.sort(key=sort_key, reverse=reverse_order)
        elif order_by == 'message':
            # Message'e göre sırala (case-insensitive)
            logs.sort(key=lambda log: (log.message or '').lower(), reverse=reverse_order)
    else:
        # Default: timestamp desc (yeniden eskiye)
        def sort_key(log: LogEntry):
            if not log.timestamp:
                return datetime.min
            try:
                parsed = parse_timestamp(log.timestamp)
                return parsed if parsed else datetime.min
            except Exception:
                return datetime.min
        
        logs.sort(key=sort_key, reverse=True)
    
    # Sayfalandırma
    total_lines = len(logs)
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size
    paginated_logs = logs[start_idx:end_idx]
    total_pages = (total_lines + page_size - 1) // page_size
    
    response_data = {
        "logs": paginated_logs,
        "total_lines": total_lines,
        "service": service,
        "log_type": log_type,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages
    }
    
    # Cache'e yaz
    set_cached_logs(service, log_type, lines, page, response_data, search, seconds_back, order_by, order)
    
    return LogResponse(**response_data)


@router.get("/vulnerability-scan", response_model=VulnerabilityScanResponse)
async def get_vulnerability_scan_results(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_root_user),
):
    """Get latest vulnerability scanning results from database (with caching)"""
    
    scan_repo = VulnerabilityScanRepository(db)
    # En son scan'i al (completed veya running olabilir)
    latest_scan = scan_repo.get_all(skip=0, limit=1)
    
    if not latest_scan or len(latest_scan) == 0:
        # Hiç scan yoksa boş response dön
        return VulnerabilityScanResponse()
    
    latest_scan = latest_scan[0]
    
    # Cache key oluştur (scan_id ve updated_at'a göre)
    cache_key = get_vulnerability_cache_key(latest_scan.id, latest_scan.updated_at)
    
    # Cache'den kontrol et
    redis_client = get_redis_client()
    if redis_client:
        try:
            cached = redis_client.get(cache_key)
            if cached:
                logger.debug(f"Cache hit for vulnerability scan: {cache_key}")
                return VulnerabilityScanResponse(**json.loads(cached))
        except Exception as e:
            logger.warning(f"Failed to read vulnerability cache: {e}")
    
    # Cache miss - database'den çek ve işle
    scan_status = latest_scan.status.value if latest_scan.status else "unknown"
    
    response = VulnerabilityScanResponse()
    
    # Frontend sonuçları
    if latest_scan.frontend_results:
        frontend_data = latest_scan.frontend_results
        response.frontend = VulnerabilityScanResult(
            tool="npm audit",
            status=scan_status,
            vulnerabilities=frontend_data.get("vulnerabilities", []),
            scan_date=latest_scan.completed_at,
            summary=frontend_data.get("metadata", {})
        )
    
    # Backend sonuçları
    if latest_scan.backend_results:
        backend_data = latest_scan.backend_results
        response.backend = VulnerabilityScanResult(
            tool="pip-audit",
            status=scan_status,
            vulnerabilities=backend_data.get("vulnerabilities", []),
            scan_date=latest_scan.completed_at,
            summary=backend_data.get("summary", {})
        )
    
    # OWASP ZAP sonuçları
    if latest_scan.owasp_zap_results:
        zap_data = latest_scan.owasp_zap_results
        response.owasp_zap = VulnerabilityScanResult(
            tool="OWASP ZAP",
            status=scan_status,
            vulnerabilities=zap_data.get("vulnerabilities", []),
            scan_date=latest_scan.completed_at,
            summary=zap_data.get("summary", {})
        )
    
    # Nuclei sonuçları
    nuclei_results = getattr(latest_scan, 'nuclei_results', None)
    if nuclei_results:
        nuclei_data = nuclei_results
        # Nuclei results can be single target or multi-container structure
        all_vulnerabilities = []
        if nuclei_data.get("containers"):
            # Multi-container scan results
            for container_name, container_result in nuclei_data["containers"].items():
                if container_result and isinstance(container_result, dict) and container_result.get("vulnerabilities"):
                    all_vulnerabilities.extend(container_result["vulnerabilities"])
        else:
            # Single target scan results (legacy or single scan)
            if nuclei_data.get("vulnerabilities"):
                all_vulnerabilities.extend(nuclei_data["vulnerabilities"])
        
        response.nuclei = VulnerabilityScanResult(
            tool="Nuclei",
            status=scan_status,
            vulnerabilities=all_vulnerabilities if all_vulnerabilities else nuclei_data.get("vulnerabilities", []),
            scan_date=latest_scan.completed_at,
            summary=nuclei_data.get("summary", {})
        )
    
    # Trivy sonuçları
    trivy_results = getattr(latest_scan, 'trivy_results', None)
    if trivy_results:
        trivy_data = trivy_results
        # Trivy results structure: {"containers": {...}, "images": {...}, "host": {...}, "summary": {...}}
        # Combine all vulnerabilities from containers, images, and legacy host
        all_vulnerabilities = []
        if trivy_data.get("containers"):
            for container_name, container_result in trivy_data["containers"].items():
                if container_result and isinstance(container_result, dict) and container_result.get("vulnerabilities"):
                    all_vulnerabilities.extend(container_result["vulnerabilities"])
        if trivy_data.get("images"):
            for image_name, image_result in trivy_data["images"].items():
                if image_result and isinstance(image_result, dict) and image_result.get("vulnerabilities"):
                    all_vulnerabilities.extend(image_result["vulnerabilities"])
        # Support legacy "host" key (old scans)
        if trivy_data.get("host"):
            host_result = trivy_data["host"]
            if isinstance(host_result, dict) and host_result.get("vulnerabilities"):
                all_vulnerabilities.extend(host_result["vulnerabilities"])
        
        response.trivy = VulnerabilityScanResult(
            tool="Trivy",
            status=scan_status,
            vulnerabilities=all_vulnerabilities,
            scan_date=latest_scan.completed_at,
            summary=trivy_data.get("summary", {})
        )
    
    # Cache'e yaz (5 dakika TTL)
    if redis_client:
        try:
            # Convert Pydantic model to dict for JSON serialization
            # Use mode='json' to serialize datetime objects to ISO format strings
            response_dict = response.model_dump(mode='json')
            redis_client.setex(cache_key, 300, json.dumps(response_dict))  # 300 seconds = 5 minutes
            logger.debug(f"Cached vulnerability scan: {cache_key}")
        except Exception as e:
            logger.warning(f"Failed to write vulnerability cache: {e}")
    
    return response


@router.post("/vulnerability-scan/run")
async def run_vulnerability_scan(
    scan_mode: str = Query("passive", description="Scan mode: 'passive' or 'active'"),
    tools: Optional[str] = Query(None, description="Comma-separated list of tools: 'owasp_zap,nuclei,trivy'. If not provided, all tools will be used."),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_root_user),
):
    """Manually trigger vulnerability scan (runs as Celery task)"""
    # Validation
    if scan_mode not in ["passive", "active"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="scan_mode must be 'passive' or 'active'"
        )
    
    # Parse tools parameter
    tools_list = None
    if tools:
        tools_list = [tool.strip() for tool in tools.split(",")]
        # Validate tools
        valid_tools = ["owasp_zap", "nuclei", "trivy"]
        invalid_tools = [tool for tool in tools_list if tool not in valid_tools]
        if invalid_tools:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid tools: {invalid_tools}. Valid tools: {valid_tools}"
            )
    
    # Import here to avoid circular dependency
    # celery_app.py backend dizininde, bu yüzden backend'i path'e ekle
    import sys
    import os
    from pathlib import Path
    
    # Backend dizinini bul (backend/app/api/v1/dev_tools/routes.py -> backend/)
    current_file = Path(__file__).resolve()
    backend_dir = current_file.parent.parent.parent.parent
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))
    
    try:
        from celery_app import run_vulnerability_scan_task
    except ImportError as e:
        logger.error(f"Failed to import celery_app: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to import celery task: {str(e)}"
        )
    
    try:
        # Yeni scan kaydı oluştur
        scan_repo = VulnerabilityScanRepository(db)
        new_scan = VulnerabilityScan(
            scan_type="full",
            status=ScanStatus.PENDING,
            created_by=current_user.username  # Kullanıcı bilgisini kaydet
        )
        scan = scan_repo.create(new_scan)
        
        # Celery task'ı başlat - scan_mode ve tools parametresi ile
        # Manuel taramalarda kullanıcı isterse spider yapabilir (run_spider=True)
        try:
            task = run_vulnerability_scan_task.delay(
                scan.id, 
                scan_mode=scan_mode, 
                run_spider=True,
                tools=tools_list
            )
            
            # Task ID'yi kaydet
            scan.celery_task_id = task.id
            scan.status = ScanStatus.RUNNING
            scan_repo.update(scan)
            
            # Cache'i temizle (yeni scan başladı)
            invalidate_vulnerability_cache()
            
            return {
                "message": "Vulnerability scan started",
                "scan_id": scan.id,
                "task_id": task.id,
                "tools": tools_list or ["owasp_zap", "nuclei", "trivy"]
            }
        except Exception as task_error:
            logger.error(f"Failed to start Celery task: {task_error}", exc_info=True)
            # Scan kaydını FAILED olarak işaretle
            scan.status = ScanStatus.FAILED
            scan.error_message = f"Failed to start scan task: {str(task_error)}"
            scan_repo.update(scan)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to start vulnerability scan: {str(task_error)}"
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to create vulnerability scan: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"An internal server error occurred: {str(e)}"
        )


@router.get("/vulnerability-scan/history")
async def get_vulnerability_scan_history(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_root_user),
):
    """Get vulnerability scan history"""
    scan_repo = VulnerabilityScanRepository(db)
    scans = scan_repo.get_all(skip=skip, limit=limit)
    
    return {
        "scans": [
            {
                "id": scan.id,
                "scan_type": scan.scan_type,
                "status": scan.status.value,
                "total_vulnerabilities": scan.total_vulnerabilities,
                "critical_count": scan.critical_count,
                "high_count": scan.high_count,
                "medium_count": scan.medium_count,
                "low_count": scan.low_count,
                "started_at": scan.started_at.isoformat() if scan.started_at else None,
                "completed_at": scan.completed_at.isoformat() if scan.completed_at else None,
                "error_message": scan.error_message,
            }
            for scan in scans
        ],
        "total": len(scans)
    }


@router.get("/vulnerability-scan/{scan_id}/details")
async def get_vulnerability_scan_details(
    scan_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_root_user),
):
    """Get detailed vulnerability scan results for a specific scan"""
    scan_repo = VulnerabilityScanRepository(db)
    scan = scan_repo.get_by_id(scan_id)
    
    if not scan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Scan ID {scan_id} not found"
        )
    
    # VulnerabilityScanResponse oluştur
    response = VulnerabilityScanResponse()
    
    if scan.frontend_results:
        frontend_data = scan.frontend_results
        response.frontend = VulnerabilityScanResult(
            tool="npm audit",
            status=scan.status.value,
            vulnerabilities=frontend_data.get("vulnerabilities", []),
            scan_date=scan.completed_at,
            summary=frontend_data.get("metadata", {})
        )
    
    if scan.backend_results:
        backend_data = scan.backend_results
        response.backend = VulnerabilityScanResult(
            tool="pip-audit",
            status=scan.status.value,
            vulnerabilities=backend_data.get("vulnerabilities", []),
            scan_date=scan.completed_at,
            summary=backend_data.get("summary", {})
        )
    
    if scan.owasp_zap_results:
        zap_data = scan.owasp_zap_results
        response.owasp_zap = VulnerabilityScanResult(
            tool="OWASP ZAP",
            status=scan.status.value,
            vulnerabilities=zap_data.get("vulnerabilities", []),
            scan_date=scan.completed_at,
            summary=zap_data.get("summary", {})
        )
    
    # Nuclei sonuçları (güvenli erişim)
    nuclei_results = getattr(scan, 'nuclei_results', None)
    if nuclei_results:
        nuclei_data = nuclei_results
        # Nuclei results can be single target or multi-container structure
        all_vulnerabilities = []
        if nuclei_data.get("containers"):
            # Multi-container scan results
            for container_name, container_result in nuclei_data["containers"].items():
                if container_result and isinstance(container_result, dict) and container_result.get("vulnerabilities"):
                    all_vulnerabilities.extend(container_result["vulnerabilities"])
        else:
            # Single target scan results (legacy or single scan)
            if nuclei_data.get("vulnerabilities"):
                all_vulnerabilities.extend(nuclei_data["vulnerabilities"])
        
        response.nuclei = VulnerabilityScanResult(
            tool="Nuclei",
            status=scan.status.value,
            vulnerabilities=all_vulnerabilities if all_vulnerabilities else nuclei_data.get("vulnerabilities", []),
            scan_date=scan.completed_at,
            summary=nuclei_data.get("summary", {})
        )
    
    # Trivy sonuçları (güvenli erişim)
    trivy_results = getattr(scan, 'trivy_results', None)
    if trivy_results:
        trivy_data = trivy_results
        # Trivy results structure: {"containers": {...}, "images": {...}, "host": {...}, "summary": {...}}
        # Note: "host" is for old scans (before images support), "images" is for new scans
        all_vulnerabilities = []
        if trivy_data.get("containers"):
            for container_name, container_result in trivy_data["containers"].items():
                if container_result and isinstance(container_result, dict) and container_result.get("vulnerabilities"):
                    all_vulnerabilities.extend(container_result["vulnerabilities"])
        if trivy_data.get("images"):
            for image_name, image_result in trivy_data["images"].items():
                if image_result and isinstance(image_result, dict) and image_result.get("vulnerabilities"):
                    all_vulnerabilities.extend(image_result["vulnerabilities"])
        # Support legacy "host" key (old scans)
        if trivy_data.get("host"):
            host_result = trivy_data["host"]
            if isinstance(host_result, dict) and host_result.get("vulnerabilities"):
                all_vulnerabilities.extend(host_result["vulnerabilities"])
        
        response.trivy = VulnerabilityScanResult(
            tool="Trivy",
            status=scan.status.value,
            vulnerabilities=all_vulnerabilities,
            scan_date=scan.completed_at,
            summary=trivy_data.get("summary", {})
        )
    
    return {
        "scan_id": scan.id,
        "scan_type": scan.scan_type,
        "status": scan.status.value,
        "started_at": scan.started_at.isoformat() if scan.started_at else None,
        "completed_at": scan.completed_at.isoformat() if scan.completed_at else None,
        "error_message": scan.error_message,
        "results": response.dict()
    }


@router.delete("/vulnerability-scan/{scan_id}")
async def delete_vulnerability_scan(
    scan_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_root_user),
):
    """Delete a vulnerability scan result"""
    scan_repo = VulnerabilityScanRepository(db)
    scan = scan_repo.get_by_id(scan_id)
    
    if not scan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Scan not found"
        )
    
    success = scan_repo.delete(scan_id)
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete scan"
        )
    
    # Cache'i temizle (scan silindi)
    invalidate_vulnerability_cache()
    
    return {"message": "Scan deleted successfully"}


@router.post("/vulnerability-scan/delete-selected")
async def delete_selected_vulnerability_scans(
    scan_ids: List[int],
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_root_user),
):
    """Delete selected vulnerability scan results"""
    if not scan_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No scan IDs provided"
        )
    
    scan_repo = VulnerabilityScanRepository(db)
    
    try:
        deleted_count = scan_repo.delete_by_ids(scan_ids)
        
        # Cache'i temizle (scan'ler silindi)
        invalidate_vulnerability_cache()
        
        return {
            "message": f"Deleted {deleted_count} scan(s) successfully",
            "deleted_count": deleted_count
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete selected scans: {str(e)}"
        )


@router.post("/vulnerability-scan/cleanup-stuck")
async def cleanup_stuck_scans(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_root_user),
):
    """Clean up stuck scans (running/pending scans older than 10 minutes)"""
    from datetime import datetime, timedelta
    
    scan_repo = VulnerabilityScanRepository(db)
    
    # 10 dakikadan eski running/pending scan'leri bul
    cutoff_time = datetime.utcnow() - timedelta(minutes=10)
    
    stuck_scans = (
        db.query(VulnerabilityScan)
        .filter(
            (VulnerabilityScan.status == ScanStatus.RUNNING) | 
            (VulnerabilityScan.status == ScanStatus.PENDING)
        )
        .filter(VulnerabilityScan.started_at < cutoff_time)
        .all()
    )
    
    cleaned_count = 0
    for scan in stuck_scans:
        scan.status = ScanStatus.FAILED
        scan.error_message = "Scan stuck and cleaned up automatically"
        scan.completed_at = datetime.utcnow()
        scan_repo.update(scan)
        cleaned_count += 1
    
    return {
        "message": f"Cleaned up {cleaned_count} stuck scan(s)",
        "cleaned_count": cleaned_count
    }


@router.get("/logs/counts", response_model=LogCountResponse)
async def get_log_counts(
    service: str = Query(..., description="Service name"),
    lines: int = Query(1000, ge=1, le=10000, description="Number of lines to read for counting"),
    current_user: User = Depends(get_current_root_user),
):
    """Get log counts by type for a service"""
    
    # Get resolved log dir from config
    from app.core.config import settings
    log_dir = settings.resolved_log_dir
    
    # Önce tüm logları oku
    service_config = {
        "backend": {"container": "fastapi-backend", "file": None},
        "frontend": {"container": "react-frontend", "file": None},
        "nginx": {"container": "nginx", "file": None},
        "celery": {"container": "celery-worker", "file": None},
        "postgresql": {"container": "postgres-auth-db", "file": None},
        "redis": {"container": "redis", "file": None},
        "docker": {"container": None, "file": "/var/log/docker.log"},
        "monitoring": {"container": "prometheus-vmware", "file": None},
        "audit": {"container": None, "file": f"{log_dir}/audit.log"},
        "security": {"container": None, "file": f"{log_dir}/security.log"},
    }
    
    if service not in service_config:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown service: {service}"
        )
    
    config = service_config[service]
    
    # Tüm logları oku (filtreleme yok)
    if config["container"]:
        logs = read_docker_logs(config["container"], lines, "all")
    elif config["file"]:
        logs = read_file_logs(config["file"], lines)
    else:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Service configuration error"
        )
    
    # Count'ları hesapla
    counts = {
        "all": len(logs),
        "error": 0,
        "warning": 0,
        "info": 0,
        "debug": 0,
    }
    
    for log in logs:
        if log.level:
            level_lower = log.level.lower()
            if level_lower in counts:
                counts[level_lower] += 1
    
    return LogCountResponse(service=service, counts=counts)


@router.get("/docker/compatibility")
async def get_docker_compatibility(
    current_user: User = Depends(get_current_root_user),
):
    """Get Docker Engine and SDK compatibility information"""
    compatibility_info = check_docker_compatibility()
    
    if compatibility_info is None:
        # Try to get basic info even if compatibility check failed
        try:
            client = get_docker_client()
            if client is None:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Docker client not available. Docker socket may not be accessible."
                )
            version_info = client.version()
            return {
                "engine_version": version_info.get('Version', 'unknown'),
                "api_version": version_info.get('ApiVersion', 'unknown'),
                "sdk_version": docker.__version__,
                "compatible": None,
                "message": "Compatibility check failed, but basic version info retrieved"
            }
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Failed to retrieve Docker information: {str(e)}"
            )
    
    return compatibility_info


@router.post("/vulnerability-scan/export")
async def export_vulnerability_scan(
    format: str = Query("json", description="Export format (json, csv, pdf)"),
    scan_id: Optional[int] = Query(None, description="Specific scan ID to export (default: latest)"),
    scan_ids: Optional[List[int]] = Query(None, description="List of scan IDs to export (multiple scans)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_root_user),
):
    """Export vulnerability scan results from database"""
    
    # Format validation (whitelist)
    allowed_formats = ["json", "csv", "pdf"]
    if format not in allowed_formats:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported format: {format}. Allowed formats: {', '.join(allowed_formats)}"
        )
    
    # Vulnerability scan sonuçlarını DB'den al
    scan_repo = VulnerabilityScanRepository(db)
    scans = []
    
    if scan_ids and len(scan_ids) > 0:
        # Multiple scans export
        for sid in scan_ids:
            scan = scan_repo.get_by_id(sid)
            if scan:
                scans.append(scan)
        if not scans:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No scan results found for provided scan IDs"
            )
    elif scan_id:
        # Single scan export
        scan = scan_repo.get_by_id(scan_id)
        if not scan:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Scan ID {scan_id} not found"
            )
        scans = [scan]
    else:
        # Latest scan export
        scan = scan_repo.get_latest(scan_type="full")
        if not scan:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No scan results found"
            )
        scans = [scan]
    
    # VulnerabilityScanResponse oluştur (DB'den)
    response = VulnerabilityScanResponse()
    
    if scan.frontend_results:
        frontend_data = scan.frontend_results
        response.frontend = VulnerabilityScanResult(
            tool="npm audit",
            status=scan.status.value,
            vulnerabilities=frontend_data.get("vulnerabilities", []),
            scan_date=scan.completed_at,
            summary=frontend_data.get("metadata", {})
        )
    
    if scan.backend_results:
        backend_data = scan.backend_results
        response.backend = VulnerabilityScanResult(
            tool="pip-audit",
            status=scan.status.value,
            vulnerabilities=backend_data.get("vulnerabilities", []),
            scan_date=scan.completed_at,
            summary=backend_data.get("summary", {})
        )
    
    if scan.owasp_zap_results:
        zap_data = scan.owasp_zap_results
        response.owasp_zap = VulnerabilityScanResult(
            tool="OWASP ZAP",
            status=scan.status.value,
            vulnerabilities=zap_data.get("vulnerabilities", []),
            scan_date=scan.completed_at,
            summary=zap_data.get("summary", {})
        )
    
    # Nuclei sonuçları (güvenli erişim)
    nuclei_results = getattr(scan, 'nuclei_results', None)
    if nuclei_results:
        nuclei_data = nuclei_results
        # Nuclei results can be single target or multi-container structure
        all_vulnerabilities = []
        if nuclei_data.get("containers"):
            # Multi-container scan results
            for container_name, container_result in nuclei_data["containers"].items():
                if container_result and isinstance(container_result, dict) and container_result.get("vulnerabilities"):
                    all_vulnerabilities.extend(container_result["vulnerabilities"])
        else:
            # Single target scan results (legacy or single scan)
            if nuclei_data.get("vulnerabilities"):
                all_vulnerabilities.extend(nuclei_data["vulnerabilities"])
        
        response.nuclei = VulnerabilityScanResult(
            tool="Nuclei",
            status=scan.status.value,
            vulnerabilities=all_vulnerabilities if all_vulnerabilities else nuclei_data.get("vulnerabilities", []),
            scan_date=scan.completed_at,
            summary=nuclei_data.get("summary", {})
        )
    
    # Trivy sonuçları (güvenli erişim)
    trivy_results = getattr(scan, 'trivy_results', None)
    if trivy_results:
        trivy_data = trivy_results
        # Trivy results structure: {"containers": {...}, "images": {...}, "host": {...}, "summary": {...}}
        # Note: "host" is for old scans (before images support), "images" is for new scans
        all_vulnerabilities = []
        if trivy_data.get("containers"):
            for container_name, container_result in trivy_data["containers"].items():
                if container_result and isinstance(container_result, dict) and container_result.get("vulnerabilities"):
                    all_vulnerabilities.extend(container_result["vulnerabilities"])
        if trivy_data.get("images"):
            for image_name, image_result in trivy_data["images"].items():
                if image_result and isinstance(image_result, dict) and image_result.get("vulnerabilities"):
                    all_vulnerabilities.extend(image_result["vulnerabilities"])
        # Support legacy "host" key (old scans)
        if trivy_data.get("host"):
            host_result = trivy_data["host"]
            if isinstance(host_result, dict) and host_result.get("vulnerabilities"):
                all_vulnerabilities.extend(host_result["vulnerabilities"])
        
        response.trivy = VulnerabilityScanResult(
            tool="Trivy",
            status=scan.status.value,
            vulnerabilities=all_vulnerabilities,
            scan_date=scan.completed_at,
            summary=trivy_data.get("summary", {})
        )
    
    # Export format'a göre işle
    if format == "json":
        from fastapi.responses import JSONResponse
        return JSONResponse(content=response.dict())
    elif format == "csv":
        from fastapi.responses import Response
        import csv
        import io
        
        output = io.StringIO()
        writer = csv.writer(output)
        
        # Summary section
        writer.writerow(["=== SUMMARY ==="])
        writer.writerow(["Tool", "Status", "Total Vulnerabilities", "Critical", "High", "Medium", "Low"])
        
        if response.frontend:
            summary = response.frontend.summary or {}
            writer.writerow([
                "npm audit (Frontend)",
                response.frontend.status,
                summary.get("total", 0),
                summary.get("critical", 0),
                summary.get("high", 0),
                summary.get("moderate", 0) or summary.get("medium", 0),
                summary.get("low", 0),
            ])
        
        if response.backend:
            summary = response.backend.summary or {}
            writer.writerow([
                "pip-audit (Backend)",
                response.backend.status,
                summary.get("total", 0),
                0, 0, 0, 0,  # pip-audit severity breakdown yok
            ])
        
        if response.owasp_zap:
            summary = response.owasp_zap.summary or {}
            writer.writerow([
                "OWASP ZAP",
                response.owasp_zap.status,
                summary.get("total", 0),
                summary.get("critical", 0),
                summary.get("high", 0),
                summary.get("medium", 0),
                summary.get("low", 0),
            ])
        
        if response.nuclei:
            summary = response.nuclei.summary or {}
            writer.writerow([
                "Nuclei",
                response.nuclei.status,
                summary.get("total", 0),
                summary.get("critical", 0),
                summary.get("high", 0),
                summary.get("medium", 0),
                summary.get("low", 0),
            ])
        
        if response.trivy:
            summary = response.trivy.summary or {}
            writer.writerow([
                "Trivy",
                response.trivy.status,
                summary.get("total", 0),
                summary.get("critical", 0),
                summary.get("high", 0),
                summary.get("medium", 0),
                summary.get("low", 0),
            ])
        
        # SQLMap removed
        
        # Vulnerability details section
        writer.writerow([])
        writer.writerow(["=== VULNERABILITY DETAILS ==="])
        writer.writerow(["Tool", "Name", "Severity", "Description", "URL", "Parameter", "Solution", "Reference", "CVE ID", "CVSS Score", "Package", "Installed Version", "Fixed Version", "Target", "Template ID", "Matched At", "Additional Info"])
        
        def write_vulnerabilities(tool_name: str, vulnerabilities: List[dict]):
            """Write vulnerabilities to CSV with all available fields"""
            for vuln in vulnerabilities:
                # OWASP ZAP fields
                name = vuln.get("name", "")
                severity = vuln.get("severity", "")
                description = vuln.get("description", "") or vuln.get("title", "")
                url = vuln.get("url", "") or vuln.get("matched_at", "")
                parameter = vuln.get("parameter", "") or vuln.get("param", "")
                solution = vuln.get("solution", "") or vuln.get("fix", "")
                reference = vuln.get("reference", "")
                if isinstance(reference, list):
                    reference = ", ".join(str(r) for r in reference[:5])  # First 5 references
                elif isinstance(reference, dict):
                    reference = str(reference)
                
                # Nuclei/Trivy common fields
                cve_id = vuln.get("cve_id", "")
                if isinstance(cve_id, list):
                    cve_id = ", ".join(str(c) for c in cve_id[:5])
                
                cvss_score = vuln.get("cvss_score", "") or vuln.get("cvss", "")
                
                # Trivy specific fields
                package = vuln.get("package", "") or vuln.get("pkg", "")
                installed_version = vuln.get("installed_version", "") or vuln.get("installedVersion", "")
                fixed_version = vuln.get("fixed_version", "") or vuln.get("fixedVersion", "")
                target = vuln.get("target", "") or vuln.get("container", "") or vuln.get("image", "")
                
                # Nuclei specific fields
                template_id = vuln.get("template_id", "") or vuln.get("template-id", "")
                matched_at = vuln.get("matched_at", "") or vuln.get("matched-at", "")
                
                # Additional info (combine various fields)
                additional_info = []
                if vuln.get("attack"):
                    additional_info.append(f"Attack: {vuln.get('attack')}")
                if vuln.get("evidence"):
                    additional_info.append(f"Evidence: {vuln.get('evidence')}")
                if vuln.get("risk"):
                    additional_info.append(f"Risk: {vuln.get('risk')}")
                if vuln.get("confidence"):
                    additional_info.append(f"Confidence: {vuln.get('confidence')}")
                if vuln.get("tags"):
                    tags = vuln.get("tags", [])
                    if isinstance(tags, list):
                        additional_info.append(f"Tags: {', '.join(str(t) for t in tags[:3])}")
                if vuln.get("extracted_results"):
                    extracted = vuln.get("extracted_results", [])
                    if isinstance(extracted, list) and extracted:
                        additional_info.append(f"Extracted: {', '.join(str(e) for e in extracted[:2])}")
                
                additional_info_str = " | ".join(additional_info)
                
                writer.writerow([
                    tool_name,
                    name,
                    severity,
                    description,
                    url[:200],  # Truncate very long URLs
                    parameter[:100],
                    solution[:500] if solution else "",
                    reference[:500] if reference else "",
                    cve_id[:100] if cve_id else "",
                    str(cvss_score) if cvss_score else "",
                    package[:100],
                    installed_version[:50],
                    fixed_version[:50],
                    target[:100],
                    template_id[:100],
                    matched_at[:200],
                    additional_info_str[:300]
                ])
        
        if response.frontend and response.frontend.vulnerabilities:
            write_vulnerabilities("npm audit (Frontend)", response.frontend.vulnerabilities)
        
        if response.backend and response.backend.vulnerabilities:
            write_vulnerabilities("pip-audit (Backend)", response.backend.vulnerabilities)
        
        if response.owasp_zap and response.owasp_zap.vulnerabilities:
            write_vulnerabilities("OWASP ZAP", response.owasp_zap.vulnerabilities)
        
        if response.nuclei and response.nuclei.vulnerabilities:
            write_vulnerabilities("Nuclei", response.nuclei.vulnerabilities)
        
        if response.trivy and response.trivy.vulnerabilities:
            write_vulnerabilities("Trivy", response.trivy.vulnerabilities)
        
        return Response(
            content=output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=vulnerability-scan-{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"}
        )
    elif format == "pdf":
        from fastapi.responses import Response
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas
        import io
        
        buffer = io.BytesIO()
        p = canvas.Canvas(buffer, pagesize=letter)
        width, height = letter
        
        y = height - 50
        p.setFont("Helvetica-Bold", 16)
        p.drawString(50, y, "Vulnerability Scan Report")
        y -= 30
        
        # Summary section
        p.setFont("Helvetica-Bold", 12)
        p.drawString(50, y, "Summary")
        y -= 20
        
        p.setFont("Helvetica", 10)
        if response.frontend:
            summary = response.frontend.summary or {}
            p.drawString(50, y, f"Frontend (npm audit): {summary.get('total', 0)} vulnerabilities")
            y -= 15
        
        if response.backend:
            summary = response.backend.summary or {}
            p.drawString(50, y, f"Backend (pip-audit): {summary.get('total', 0)} vulnerabilities")
            y -= 15
        
        if response.owasp_zap:
            summary = response.owasp_zap.summary or {}
            p.drawString(50, y, f"OWASP ZAP: {summary.get('total', 0)} vulnerabilities")
            y -= 15
        
        if response.nuclei:
            summary = response.nuclei.summary or {}
            p.drawString(50, y, f"Nuclei: {summary.get('total', 0)} exploitable vulnerabilities")
            y -= 15
        
        if response.trivy:
            summary = response.trivy.summary or {}
            p.drawString(50, y, f"Trivy: {summary.get('total', 0)} vulnerabilities")
            y -= 15
        
        # Vulnerability details section
        y -= 10
        p.setFont("Helvetica-Bold", 12)
        p.drawString(50, y, "Vulnerability Details")
        y -= 20
        
        def wrap_text(text: str, max_width: int) -> List[str]:
            """Wrap text to fit within max_width characters per line"""
            if not text:
                return []
            words = str(text).split()
            lines = []
            current_line = ""
            for word in words:
                if len(current_line) + len(word) + 1 <= max_width:
                    current_line += (word + " ") if current_line else word
                else:
                    if current_line:
                        lines.append(current_line)
                    current_line = word
            if current_line:
                lines.append(current_line)
            return lines if lines else [""]
        
        def write_vulnerabilities(p, tool_name: str, vulnerabilities: List[dict], start_y: float) -> float:
            """Write vulnerabilities to PDF with full details, return new y position"""
            y_pos = start_y
            p.setFont("Helvetica-Bold", 10)
            p.drawString(50, y_pos, tool_name)
            y_pos -= 18  # Slightly more space after tool header
            
            p.setFont("Helvetica", 9)
            current_font_size = 9
            line_height = 12  # Consistent line height
            margin_left = 60
            
            for idx, vuln in enumerate(vulnerabilities):
                # Check if we need a new page (with margin for next item)
                if y_pos < 80:
                    p.showPage()
                    y_pos = height - 50
                    p.setFont("Helvetica", current_font_size)
                
                # Vulnerability header
                name = vuln.get("name", "N/A")
                severity = vuln.get("severity", "N/A")
                p.setFont("Helvetica-Bold", 9)
                header_text = f"{idx + 1}. {name} [{severity.upper()}]"
                p.drawString(margin_left, y_pos, header_text[:80])
                y_pos -= line_height
                p.setFont("Helvetica", 9)
                
                # Description
                description = vuln.get("description", "") or vuln.get("title", "")
                if description:
                    desc_lines = wrap_text(description, 85)
                    for line in desc_lines:
                        if y_pos < 80:
                            p.showPage()
                            y_pos = height - 50
                            p.setFont("Helvetica", current_font_size)
                        p.drawString(margin_left + 10, y_pos, line[:85])
                        y_pos -= line_height
                
                # URL / Matched At
                url = vuln.get("url", "") or vuln.get("matched_at", "")
                if url:
                    url_lines = wrap_text(f"Location: {url}", 85)
                    for line in url_lines:
                        if y_pos < 80:
                            p.showPage()
                            y_pos = height - 50
                            p.setFont("Helvetica", current_font_size)
                        p.drawString(margin_left + 10, y_pos, line[:85])
                        y_pos -= line_height
                
                # CVE ID
                cve_id = vuln.get("cve_id", "")
                if cve_id:
                    if isinstance(cve_id, list):
                        cve_id = ", ".join(str(c) for c in cve_id[:3])
                    cve_lines = wrap_text(f"CVE: {cve_id}", 85)
                    for line in cve_lines:
                        if y_pos < 80:
                            p.showPage()
                            y_pos = height - 50
                            p.setFont("Helvetica", current_font_size)
                        p.drawString(margin_left + 10, y_pos, line[:85])
                        y_pos -= line_height
                
                # CVSS Score
                cvss_score = vuln.get("cvss_score", "") or vuln.get("cvss", "")
                if cvss_score:
                    if y_pos < 80:
                        p.showPage()
                        y_pos = height - 50
                        p.setFont("Helvetica", current_font_size)
                    p.drawString(margin_left + 10, y_pos, f"CVSS Score: {cvss_score}")
                    y_pos -= line_height
                
                # Package info (Trivy)
                package = vuln.get("package", "")
                installed_version = vuln.get("installed_version", "") or vuln.get("installedVersion", "")
                fixed_version = vuln.get("fixed_version", "") or vuln.get("fixedVersion", "")
                if package:
                    pkg_info = f"Package: {package}"
                    if installed_version:
                        pkg_info += f" (Installed: {installed_version})"
                    if fixed_version:
                        pkg_info += f" (Fixed: {fixed_version})"
                    pkg_lines = wrap_text(pkg_info, 85)
                    for line in pkg_lines:
                        if y_pos < 80:
                            p.showPage()
                            y_pos = height - 50
                            p.setFont("Helvetica", current_font_size)
                        p.drawString(margin_left + 10, y_pos, line[:85])
                        y_pos -= line_height
                
                # Target (Trivy container/image)
                target = vuln.get("target", "") or vuln.get("container", "") or vuln.get("image", "")
                if target:
                    if y_pos < 80:
                        p.showPage()
                        y_pos = height - 50
                        p.setFont("Helvetica", current_font_size)
                    p.drawString(margin_left + 10, y_pos, f"Target: {target[:85]}")
                    y_pos -= line_height
                
                # Parameter (OWASP ZAP)
                parameter = vuln.get("parameter", "") or vuln.get("param", "")
                if parameter:
                    if y_pos < 80:
                        p.showPage()
                        y_pos = height - 50
                        p.setFont("Helvetica", current_font_size)
                    p.drawString(margin_left + 10, y_pos, f"Parameter: {parameter[:85]}")
                    y_pos -= line_height
                
                # Template ID (Nuclei)
                template_id = vuln.get("template_id", "") or vuln.get("template-id", "")
                if template_id:
                    if y_pos < 80:
                        p.showPage()
                        y_pos = height - 50
                        p.setFont("Helvetica", current_font_size)
                    p.drawString(margin_left + 10, y_pos, f"Template ID: {template_id[:85]}")
                    y_pos -= line_height
                
                # Solution / Fix
                solution = vuln.get("solution", "") or vuln.get("fix", "")
                if solution:
                    solution_lines = wrap_text(f"Solution: {solution}", 85)
                    for line in solution_lines:
                        if y_pos < 80:
                            p.showPage()
                            y_pos = height - 50
                            p.setFont("Helvetica", current_font_size)
                        p.drawString(margin_left + 10, y_pos, line[:85])
                        y_pos -= line_height
                
                # Reference
                reference = vuln.get("reference", "")
                if reference:
                    if isinstance(reference, list):
                        reference = ", ".join(str(r) for r in reference[:3])
                    ref_lines = wrap_text(f"Reference: {reference}", 85)
                    for line in ref_lines[:2]:  # Max 2 lines for references
                        if y_pos < 80:
                            p.showPage()
                            y_pos = height - 50
                            p.setFont("Helvetica", current_font_size)
                        p.drawString(margin_left + 10, y_pos, line[:85])
                        y_pos -= line_height
                
                # Spacing between vulnerabilities
                y_pos -= 8
            
            return y_pos
        
        if response.frontend and response.frontend.vulnerabilities:
            y = write_vulnerabilities(p, "Frontend (npm audit)", response.frontend.vulnerabilities, y)
        
        if response.backend and response.backend.vulnerabilities:
            y = write_vulnerabilities(p, "Backend (pip-audit)", response.backend.vulnerabilities, y)
        
        if response.owasp_zap and response.owasp_zap.vulnerabilities:
            y = write_vulnerabilities(p, "OWASP ZAP", response.owasp_zap.vulnerabilities, y)
        
        if response.nuclei and response.nuclei.vulnerabilities:
            y = write_vulnerabilities(p, "Nuclei", response.nuclei.vulnerabilities, y)
        
        if response.trivy and response.trivy.vulnerabilities:
            y = write_vulnerabilities(p, "Trivy", response.trivy.vulnerabilities, y)
        
        # SQLMap removed
        
        p.save()
        buffer.seek(0)
        
        return Response(
            content=buffer.getvalue(),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=vulnerability-scan-{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"}
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported format: {format}"
        )


class VulnerabilityScanNotificationRequest(BaseModel):
    username: str
    event_type: str  # "vulnerability_scan_completed" or "vulnerability_scan_failed"
    data: dict


@router.post("/internal/notifications/vulnerability-scan")
async def send_vulnerability_scan_notification(
    request: Request,
    notification_data: VulnerabilityScanNotificationRequest,
    db: Session = Depends(get_db),
):
    """Internal endpoint - Vulnerability scan notification gönder (Celery worker'dan çağrılır, X-Internal-Token ile korunur)"""
    # Check internal token
    internal_token = request.headers.get("X-Internal-Token")
    if settings.INTERNAL_API_TOKEN and internal_token != settings.INTERNAL_API_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid internal API token",
        )
    
    try:
        from app.api.websocket.connection_manager import connection_manager
        
        # WebSocket notification gönder
        await connection_manager.broadcast_to_user(
            notification_data.username,
            notification_data.event_type,
            notification_data.data
        )
        logger.info(f"Vulnerability scan notification sent to user: {notification_data.username}, event: {notification_data.event_type}")
        
        return {"status": "success", "message": "Notification sent"}
    except Exception as e:
        logger.error(f"Failed to send vulnerability scan notification: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to send notification: {str(e)}"
        )

