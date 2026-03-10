#!/usr/bin/env python3
"""
Environment Setup Script
Detects existing passwords from containers, encrypts them, and creates .env file.
This script is used to migrate from plain passwords to encrypted passwords.
"""
import os
import sys
import subprocess
import base64
from pathlib import Path
from cryptography.fernet import Fernet

# Colors for output
RED = '\033[0;31m'
GREEN = '\033[0;32m'
YELLOW = '\033[1;33m'
BLUE = '\033[0;34m'
NC = '\033[0m'  # No Color

def print_info(msg):
    print(f"{BLUE}ℹ️  {msg}{NC}")

def print_success(msg):
    print(f"{GREEN}✓ {msg}{NC}")

def print_warning(msg):
    print(f"{YELLOW}⚠️  {msg}{NC}")

def print_error(msg):
    print(f"{RED}✗ {msg}{NC}")

def get_container_env(container_name, env_var):
    """Get environment variable value from Docker container"""
    try:
        result = subprocess.run(
            ['docker', 'inspect', '--format', f'{{{{range .Config.Env}}}}{{{{if eq (index (split . "=") 0) "{env_var}"}}}}{{{{index (split . "=") 1}}}}{{{{end}}}}{{{{end}}}}', container_name],
            capture_output=True,
            text=True,
            check=True
        )
        value = result.stdout.strip()
        return value if value else None
    except subprocess.CalledProcessError:
        return None
    except FileNotFoundError:
        print_error("Docker command not found. Please install Docker.")
        sys.exit(1)

def generate_master_key():
    """Generate a new master encryption key"""
    key = Fernet.generate_key()
    return key.decode('utf-8')

def encrypt_password(password, master_key):
    """Encrypt password using master key"""
    if not password:
        return ""
    try:
        f = Fernet(master_key.encode('utf-8'))
        encrypted = f.encrypt(password.encode('utf-8'))
        return base64.b64encode(encrypted).decode('utf-8')
    except Exception as e:
        print_error(f"Failed to encrypt password: {e}")
        raise

def generate_random_password(length=32):
    """Generate a random password"""
    import secrets
    return secrets.token_urlsafe(length)

def read_existing_env(env_file):
    """Read existing .env file and return as dictionary"""
    env_vars = {}
    if os.path.exists(env_file):
        with open(env_file, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    env_vars[key] = value
    return env_vars

def main():
    script_dir = Path(__file__).parent
    project_root = script_dir.parent
    env_file = project_root / ".env"
    
    print_info("Environment Setup Script")
    print_info("This script will:")
    print_info("  1. Detect existing passwords from containers")
    print_info("  2. Generate missing passwords and keys")
    print_info("  3. Encrypt passwords using master key")
    print_info("  4. Create .env file with encrypted values")
    print()
    
    # Read existing .env file to preserve values
    existing_env = read_existing_env(env_file)
    
    # Application config (preserve existing or use defaults)
    APP_BASE_DIR = existing_env.get("APP_BASE_DIR", "/datacop")
    # Remove quotes from APP_NAME if present
    app_name_raw = existing_env.get("APP_NAME", "DttAdvance Enterprise Platform")
    APP_NAME = app_name_raw.strip('"').strip("'")
    APP_DOMAIN = existing_env.get("APP_DOMAIN", "")
    APP_HOSTNAME = existing_env.get("APP_HOSTNAME", "")
    LICENSE_PUBLIC_KEY = existing_env.get("LICENSE_PUBLIC_KEY", "")
    
    # Detect existing passwords from containers
    print_info("Detecting existing passwords from containers...")
    
    postgres_password = None
    grafana_db_password = None
    grafana_vmware_db_password = None
    
    # Try to get from postgres-auth-db container
    postgres_password = get_container_env("postgres-auth-db", "POSTGRES_PASSWORD")
    if postgres_password:
        print_success(f"Found POSTGRES_PASSWORD from container: {postgres_password[:10]}...")
    else:
        print_warning("POSTGRES_PASSWORD not found in container, will use default or generate")
        postgres_password = existing_env.get("POSTGRES_PASSWORD", "postgres123")
    
    # Try to get from postgres-grafana-db container (if exists)
    grafana_db_password = get_container_env("postgres-grafana-db", "POSTGRES_PASSWORD")
    if grafana_db_password:
        print_success(f"Found GRAFANA_DB_PASSWORD from container: {grafana_db_password[:10]}...")
    else:
        print_warning("GRAFANA_DB_PASSWORD not found in container, will generate new")
        grafana_db_password = existing_env.get("GRAFANA_DB_PASSWORD")
        if not grafana_db_password:
            grafana_db_password = generate_random_password(32)
    
    # Try to get from postgres-grafana-vmware-db container
    grafana_vmware_db_password = get_container_env("postgres-grafana-vmware-db", "POSTGRES_PASSWORD")
    if grafana_vmware_db_password:
        print_success(f"Found GRAFANA_VMWARE_DB_PASSWORD from container: {grafana_vmware_db_password[:10]}...")
    else:
        print_warning("GRAFANA_VMWARE_DB_PASSWORD not found in container, will use default or generate")
        grafana_vmware_db_password = existing_env.get("GRAFANA_VMWARE_DB_PASSWORD", "grafana_vmware123")
    
    # Generate or get master key
    print_info("Generating/checking master encryption key...")
    master_key = existing_env.get("MASTER_ENCRYPTION_KEY")
    if not master_key:
        master_key = generate_master_key()
        print_success("Generated new MASTER_ENCRYPTION_KEY")
    else:
        print_success("Using existing MASTER_ENCRYPTION_KEY")
    
    # Encrypt passwords
    print_info("Encrypting passwords...")
    encrypted_postgres_password = encrypt_password(postgres_password, master_key)
    encrypted_grafana_db_password = encrypt_password(grafana_db_password, master_key)
    encrypted_grafana_vmware_db_password = encrypt_password(grafana_vmware_db_password, master_key)
    
    # Encrypt ROOT_PASSWORD
    root_password = existing_env.get("ROOT_PASSWORD", "root123")
    if existing_env.get("ENCRYPTED_ROOT_PASSWORD"):
        encrypted_root_password = existing_env.get("ENCRYPTED_ROOT_PASSWORD")
        print_success("Using existing ENCRYPTED_ROOT_PASSWORD")
    else:
        encrypted_root_password = encrypt_password(root_password, master_key)
        print_success("Encrypted ROOT_PASSWORD")
    
    print_success("Passwords encrypted")
    
    # Generate other secrets if not exists
    secret_key = existing_env.get("SECRET_KEY") or existing_env.get("ENCRYPTED_SECRET_KEY")
    if not secret_key:
        secret_key = generate_random_password(32)
        print_success("Generated new SECRET_KEY")
    else:
        print_success("Using existing SECRET_KEY")
    
    encryption_key = existing_env.get("ENCRYPTION_KEY") or existing_env.get("ENCRYPTED_ENCRYPTION_KEY")
    if not encryption_key:
        encryption_key = Fernet.generate_key().decode('utf-8')
        print_success("Generated new ENCRYPTION_KEY")
    else:
        print_success("Using existing ENCRYPTION_KEY")
    
    internal_api_token = existing_env.get("INTERNAL_API_TOKEN") or existing_env.get("ENCRYPTED_INTERNAL_API_TOKEN")
    if not internal_api_token:
        internal_api_token = generate_random_password(32)
        print_success("Generated new INTERNAL_API_TOKEN")
    else:
        print_success("Using existing INTERNAL_API_TOKEN")
    
    grafana_admin_password = existing_env.get("GRAFANA_ADMIN_PASSWORD") or existing_env.get("ENCRYPTED_GRAFANA_ADMIN_PASSWORD")
    if not grafana_admin_password:
        grafana_admin_password = generate_random_password(16)
        print_success("Generated new GRAFANA_ADMIN_PASSWORD")
    else:
        print_success("Using existing GRAFANA_ADMIN_PASSWORD")
    
    redis_password = existing_env.get("REDIS_PASSWORD") or existing_env.get("ENCRYPTED_REDIS_PASSWORD")
    if not redis_password:
        redis_password = generate_random_password(32)
        print_success("Generated new REDIS_PASSWORD")
    else:
        print_success("Using existing REDIS_PASSWORD")
    
    owasp_zap_api_key = existing_env.get("OWASP_ZAP_API_KEY")
    if not owasp_zap_api_key:
        owasp_zap_api_key = generate_random_password(32)
        print_success("Generated new OWASP_ZAP_API_KEY")
    else:
        print_success("Using existing OWASP_ZAP_API_KEY")
    
    # Encrypt other secrets
    encrypted_secret_key = encrypt_password(secret_key, master_key)
    encrypted_encryption_key = encrypt_password(encryption_key, master_key)
    encrypted_internal_api_token = encrypt_password(internal_api_token, master_key)
    encrypted_grafana_admin_password = encrypt_password(grafana_admin_password, master_key)
    encrypted_redis_password = encrypt_password(redis_password, master_key) if redis_password else ""
    
    # Create .env file
    print_info(f"Creating .env file at {env_file}...")
    
    with open(env_file, 'w') as f:
        f.write("# ============================================================================\n")
        f.write("# DataCop Enterprise Platform - Environment Variables\n")
        f.write("# Generated automatically by environment setup script (scripts/setup_environment.py)\n")
        from datetime import datetime
        f.write(f"# Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write("# ============================================================================\n\n")
        
        f.write("# ========== APPLICATION CONFIG ==========\n")
        f.write(f"APP_BASE_DIR={APP_BASE_DIR}\n")
        f.write(f"APP_NAME={APP_NAME}\n")
        f.write(f"REACT_APP_APP_NAME={APP_NAME}\n")
        f.write(f"APP_DOMAIN={APP_DOMAIN}\n")
        f.write(f"APP_HOSTNAME={APP_HOSTNAME}\n")
        f.write("APP_IP=\n\n")
        
        f.write("# ========== ROOT USER PASSWORD (ENCRYPTED) ==========\n")
        # Use encrypted_root_password that was already encrypted above
        f.write(f"ENCRYPTED_ROOT_PASSWORD={encrypted_root_password}\n\n")
        
        f.write("# ========== DATABASE PASSWORDS (ENCRYPTED) ==========\n")
        f.write("POSTGRES_USER=postgres\n")
        f.write(f"ENCRYPTED_POSTGRES_PASSWORD={encrypted_postgres_password}\n")
        f.write("POSTGRES_DB=datacop_db\n")
        f.write("POSTGRES_HOST=postgres-auth-db\n")
        f.write("POSTGRES_PORT=5432\n\n")
        
        f.write("GRAFANA_DB_USER=grafana\n")
        f.write(f"ENCRYPTED_GRAFANA_DB_PASSWORD={encrypted_grafana_db_password}\n")
        f.write("GRAFANA_DB_NAME=grafana_db\n")
        f.write("GRAFANA_DB_HOST=postgres-grafana-db\n")
        f.write("GRAFANA_DB_PORT=5432\n\n")
        
        f.write("GRAFANA_VMWARE_DB_USER=grafana_vmware\n")
        f.write(f"ENCRYPTED_GRAFANA_VMWARE_DB_PASSWORD={encrypted_grafana_vmware_db_password}\n")
        f.write("GRAFANA_VMWARE_DB_NAME=grafana_vmware_db\n")
        f.write("GRAFANA_VMWARE_DB_HOST=postgres-grafana-vmware-db\n")
        f.write("GRAFANA_VMWARE_DB_PORT=5432\n\n")
        
        f.write("# ========== SECURITY KEYS (ENCRYPTED) ==========\n")
        f.write(f"ENCRYPTED_SECRET_KEY={encrypted_secret_key}\n")
        f.write(f"ENCRYPTED_ENCRYPTION_KEY={encrypted_encryption_key}\n")
        f.write(f"ENCRYPTED_INTERNAL_API_TOKEN={encrypted_internal_api_token}\n")
        f.write(f"MASTER_ENCRYPTION_KEY={master_key}\n")
        f.write("MASTER_KEY_FILE=/etc/datacop/master.key\n\n")
        
        f.write("# ========== GRAFANA ADMIN (ENCRYPTED) ==========\n")
        f.write("GRAFANA_ADMIN_USER=admin\n")
        f.write(f"ENCRYPTED_GRAFANA_ADMIN_PASSWORD={encrypted_grafana_admin_password}\n\n")
        
        f.write("# ========== REDIS (ENCRYPTED) ==========\n")
        if encrypted_redis_password:
            f.write(f"ENCRYPTED_REDIS_PASSWORD={encrypted_redis_password}\n")
        f.write("REDIS_HOST=redis\n")
        f.write("REDIS_PORT=6379\n")
        f.write("REDIS_DB=0\n\n")
        
        f.write("# ========== NETWORK PORTS ==========\n")
        f.write("BACKEND_PORT=8000\n")
        f.write("FRONTEND_PORT=3000\n")
        f.write("GRAFANA_PORT=3001\n")
        f.write("NGINX_HTTP_PORT=80\n")
        f.write("NGINX_HTTPS_PORT=443\n")
        f.write("POSTGRES_AUTH_PORT=5432\n")
        f.write("POSTGRES_GRAFANA_PORT=5433\n")
        f.write("POSTGRES_GRAFANA_VMWARE_PORT=5434\n\n")
        
        f.write("# ========== ANSIBLE WORKER ==========\n")
        f.write("FASTAPI_BACKEND_CONTAINER=fastapi-backend\n\n")
        
        f.write("# ========== OWASP ZAP ==========\n")
        f.write(f"OWASP_ZAP_API_KEY={owasp_zap_api_key}\n")
        f.write("OWASP_ZAP_PORT=8090\n\n")
        
        if LICENSE_PUBLIC_KEY:
            f.write("# ========== LICENSE ==========\n")
            f.write(f"LICENSE_PUBLIC_KEY={LICENSE_PUBLIC_KEY}\n")
    
    print_success(f".env file created at {env_file}")
    print()
    print_info("Next steps:")
    print_info("  1. Review the .env file and update APP_DOMAIN and APP_HOSTNAME if needed")
    print_info("  2. Restart containers: docker compose restart")
    print_info("  3. Verify that services are working correctly")

if __name__ == "__main__":
    main()

