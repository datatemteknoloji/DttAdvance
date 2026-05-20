from fastapi import APIRouter, Depends, Query, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime, timedelta
import subprocess
import os
import json
from pathlib import Path
import docker
import redis
from app.core.database import get_db
from app.core.dependencies import get_current_root_user
from app.models.user import User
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
            from app.core.redis_client import redis_connection_kwargs

            _redis_client = redis.Redis(
                **redis_connection_kwargs(
                    decode_responses=True,
                    socket_connect_timeout=5,
                    socket_timeout=5,
                )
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


def get_docker_client():
    """Get Docker client singleton. Do not use lru_cache: a failed first connect
    must be allowed to retry after the socket is ready (otherwise logs stay broken forever)."""
    global _docker_client
    if _docker_client is not None:
        try:
            _docker_client.ping()
            return _docker_client
        except Exception:
            _docker_client = None
    try:
        _docker_client = docker.from_env()
        _docker_client.ping()
        logger.debug("Docker client initialized successfully")
        return _docker_client
    except Exception as e:
        logger.error(f"Failed to initialize Docker client: {e}")
        _docker_client = None
        return None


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


def read_docker_logs(container_name: str, lines: int = 1000, log_type: str = "all", seconds_back: Optional[int] = None) -> List[LogEntry]:
    """Docker container loglarını okur (Docker Python client kullanarak)"""
    try:
        # Container name whitelist (command injection koruması)
        allowed_containers = [
            "fastapi-backend",
            "react-frontend",
            "nginx",
            "celery-worker",
            "celery-beat",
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
    
    # Redis önbelleği kapatıldı: Docker socket ilk denemede başarısız olunca veya
    # geçici hata mesajları cache'lenip "log yok" gibi kalıyordu.
    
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
        "celery-beat": {
            "container": "celery-beat",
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
    
    return LogResponse(**response_data)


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
    
    # Log counts için Redis önbelleği kullanılmıyor (dev-tools ile tutarlı, güncel sayım)
    
    # Önce tüm logları oku
    service_config = {
        "backend": {"container": "fastapi-backend", "file": None},
        "frontend": {"container": "react-frontend", "file": None},
        "nginx": {"container": "nginx", "file": None},
        "celery": {"container": "celery-worker", "file": None},
        "celery-beat": {"container": "celery-beat", "file": None},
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


