"""
Path Utilities
Path resolution and template processing for installation scripts.
"""
import os
import re
from typing import Dict, Optional
from app.core.logging import get_logger
from app.core.network_utils import normalize_app_name_for_path

logger = get_logger(__name__)


def resolve_path_template(template: str, context: Optional[Dict[str, str]] = None) -> str:
    """
    Resolve path template with variable substitution.
    Used during installation to convert templates to actual paths.
    
    Variables:
        ${APP_BASE_DIR} - Application base directory
        ${APP_NAME_NORMALIZED} - Normalized application name (path-friendly)
        ${APP_HOSTNAME} - Application hostname
        ${APP_IP} - Application IP address
        ${APP_DOMAIN} - Application domain
    
    Args:
        template: Path template string (e.g., "${APP_BASE_DIR}/docker/nginx/ssl")
        context: Optional context dictionary with variable values
    
    Returns:
        str: Resolved path
    """
    if context is None:
        context = {}
    
    # Default context values
    if 'APP_BASE_DIR' not in context:
        context['APP_BASE_DIR'] = os.getenv('APP_BASE_DIR', '/datacop')
    
    if 'APP_NAME_NORMALIZED' not in context:
        app_name = os.getenv('APP_NAME', 'DataCop Enterprise Platform')
        context['APP_NAME_NORMALIZED'] = normalize_app_name_for_path(app_name)
    
    if 'APP_HOSTNAME' not in context:
        from app.core.network_utils import get_app_hostname
        context['APP_HOSTNAME'] = get_app_hostname()
    
    if 'APP_IP' not in context:
        from app.core.network_utils import get_app_ip
        context['APP_IP'] = get_app_ip()
    
    if 'APP_DOMAIN' not in context:
        from app.core.network_utils import get_app_domain
        context['APP_DOMAIN'] = get_app_domain() or ''
    
    # Replace variables in template
    resolved = template
    for key, value in context.items():
        placeholder = f"${{{key}}}"
        resolved = resolved.replace(placeholder, value)
    
    # Clean up any unresolved variables (replace with empty string)
    resolved = re.sub(r'\$\{[^}]+\}', '', resolved)
    
    return resolved


def get_path_config() -> Dict[str, str]:
    """
    Get all path configurations with resolved values.
    Used by installation script to generate .env file.
    
    Returns:
        Dict[str, str]: Dictionary of path configuration keys and resolved paths
    """
    app_base_dir = os.getenv('APP_BASE_DIR', '/datacop')
    app_name = os.getenv('APP_NAME', 'DataCop Enterprise Platform')
    app_name_normalized = normalize_app_name_for_path(app_name)
    
    context = {
        'APP_BASE_DIR': app_base_dir,
        'APP_NAME_NORMALIZED': app_name_normalized,
    }
    
    paths = {
        'NGINX_SSL_DIR': resolve_path_template('${APP_BASE_DIR}/docker/nginx/ssl', context),
        'NGINX_CONF_PATH': resolve_path_template('${APP_BASE_DIR}/docker/nginx/nginx.conf', context),
        'BACKEND_CERTS_DIR': resolve_path_template('${APP_BASE_DIR}/backend/certs', context),
        'KEYTABS_DIR': resolve_path_template('${APP_BASE_DIR}/keytabs', context),
        'BACKUP_DIR': resolve_path_template('${APP_BASE_DIR}/backup', context),
        'SETTINGS_FILE': resolve_path_template('${APP_BASE_DIR}/settings.json', context),
        'LOG_DIR': resolve_path_template('/var/log/${APP_NAME_NORMALIZED}', context),
    }
    
    return paths

