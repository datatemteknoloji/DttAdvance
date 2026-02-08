"""
Secret Management System
Handles encryption/decryption of sensitive configuration values using master key.
Supports both environment variable and key file for master key storage.
"""
import os
import base64
from typing import Optional
from cryptography.fernet import Fernet
from app.core.logging import get_logger

logger = get_logger(__name__)

# Master key cache (memory-only, never written to disk)
_master_key_cache: Optional[bytes] = None


def get_master_key() -> bytes:
    """
    Get master encryption key from environment variable or key file.
    Priority: Environment variable → Key file → Error
    
    Returns:
        bytes: Master encryption key (Fernet format)
    
    Raises:
        ValueError: If master key cannot be found or is invalid
    """
    global _master_key_cache
    
    # Return cached key if available
    if _master_key_cache is not None:
        return _master_key_cache
    
    # Try environment variable first
    master_key_str = os.getenv("MASTER_ENCRYPTION_KEY")
    if master_key_str:
        try:
            key_bytes = master_key_str.encode('utf-8')
            # Validate Fernet key format
            Fernet(key_bytes)
            _master_key_cache = key_bytes
            logger.info("Master key loaded from environment variable")
            return key_bytes
        except Exception as e:
            logger.warning(f"Invalid master key format in environment variable: {e}")
            # Continue to try key file
    
    # Try key file as fallback
    key_file_path = os.getenv("MASTER_KEY_FILE", "/etc/datacop/master.key")
    if os.path.exists(key_file_path):
        try:
            with open(key_file_path, 'rb') as f:
                key_bytes = f.read().strip()
            # Validate Fernet key format
            Fernet(key_bytes)
            _master_key_cache = key_bytes
            logger.info(f"Master key loaded from key file: {key_file_path}")
            return key_bytes
        except Exception as e:
            logger.error(f"Failed to read master key from file {key_file_path}: {e}")
            raise ValueError(f"Invalid master key in key file: {key_file_path}")
    
    # No master key found
    raise ValueError(
        "Master encryption key not found. "
        "Set MASTER_ENCRYPTION_KEY environment variable or create key file at /etc/datacop/master.key"
    )


def encrypt_secret_with_master_key(value: str, master_key: Optional[bytes] = None) -> str:
    """
    Encrypt a secret value using master key.
    
    Args:
        value: Plain text secret to encrypt
        master_key: Master key to use (if None, will get from get_master_key())
    
    Returns:
        str: Base64-encoded encrypted secret
    """
    if not value:
        return ""
    
    if master_key is None:
        master_key = get_master_key()
    
    try:
        f = Fernet(master_key)
        encrypted = f.encrypt(value.encode('utf-8'))
        return base64.b64encode(encrypted).decode('utf-8')
    except Exception as e:
        logger.error(f"Failed to encrypt secret: {e}", exc_info=True)
        raise


def decrypt_secret_with_master_key(encrypted_value: str, master_key: Optional[bytes] = None) -> str:
    """
    Decrypt an encrypted secret value using master key.
    
    Args:
        encrypted_value: Base64-encoded encrypted secret
        master_key: Master key to use (if None, will get from get_master_key())
    
    Returns:
        str: Decrypted plain text secret
    """
    if not encrypted_value:
        return ""
    
    if master_key is None:
        master_key = get_master_key()
    
    try:
        f = Fernet(master_key)
        decrypted = f.decrypt(base64.b64decode(encrypted_value.encode('utf-8')))
        return decrypted.decode('utf-8')
    except Exception as e:
        logger.error(f"Failed to decrypt secret: {e}", exc_info=True)
        raise


def generate_master_key() -> str:
    """
    Generate a new master encryption key.
    
    Returns:
        str: Base64-encoded Fernet key (ready to use as environment variable)
    """
    key = Fernet.generate_key()
    return key.decode('utf-8')


def clear_master_key_cache():
    """
    Clear the master key cache (for testing or security purposes).
    Note: This does not clear environment variables or key files.
    """
    global _master_key_cache
    _master_key_cache = None
    logger.debug("Master key cache cleared")

