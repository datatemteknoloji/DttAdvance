from datetime import datetime, timedelta
from typing import Optional
from jose import JWTError, jwt
from passlib.context import CryptContext
from cryptography.fernet import Fernet
import base64
import binascii
import hashlib
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# Lazy initialization to avoid bcrypt import issues
_pwd_context = None

def get_pwd_context():
    """Get password context with lazy initialization"""
    global _pwd_context
    if _pwd_context is None:
        _pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
    return _pwd_context


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Şifre doğrulama"""
    return get_pwd_context().verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """Şifre hashleme"""
    return get_pwd_context().hash(password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """JWT token oluşturma"""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt


def decode_access_token(token: str) -> Optional[dict]:
    """JWT token decode etme"""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return payload
    except JWTError:
        return None


def get_encryption_key() -> bytes:
    """Fernet encryption key oluşturma veya mevcut key'i döndürme"""
    # Default key for development
    DEFAULT_KEY = "AewZcO6NnqGAFz41lpuNpSJdioyb7kVE25hziDeuP2Y="
    
    key_str = settings.ENCRYPTION_KEY or DEFAULT_KEY
    
    # Fernet key zaten base64url encoded string olmalı
    try:
        # String'i bytes'a çevir
        key = key_str.encode('utf-8')
        # Fernet key formatını kontrol et
        Fernet(key)  # Bu key'in geçerli olup olmadığını kontrol eder
        return key
    except Exception as e:
        # Geçersiz key formatı, yeni oluştur
        logger.warning(f"Invalid encryption key format: {e}, generating new key")
        key = Fernet.generate_key()
        return key


def encrypt_secret(secret: str) -> str:
    """Gizli bilgiyi şifreleme (vCenter credentials için)"""
    if not secret:
        logger.warning("encrypt_secret: Secret is empty or None")
        return ""
    try:
        key = get_encryption_key()
        f = Fernet(key)
        encrypted = f.encrypt(secret.encode())
        result = base64.b64encode(encrypted).decode()
        logger.debug("encrypt_secret: Successfully encrypted secret")
        return result
    except Exception as e:
        logger.error(f"encrypt_secret: Failed to encrypt secret: {e}", exc_info=True)
        raise


def decrypt_secret(encrypted_secret: str) -> str:
    """Şifreli bilgiyi çözme"""
    if not encrypted_secret:
        logger.warning("decrypt_secret: Encrypted secret is empty or None")
        return ""
    try:
        key = get_encryption_key()
        f = Fernet(key)
        decrypted = f.decrypt(base64.b64decode(encrypted_secret.encode()))
        return decrypted.decode()
    except Exception as e:
        logger.error(f"decrypt_secret: Failed to decrypt secret: {e}", exc_info=True)
        raise


def encrypt_json(data: dict) -> str:
    """JSON verisini şifreleme (audit log details için)"""
    if data is None:
        return ""
    try:
        import json
        json_str = json.dumps(data, ensure_ascii=False)
        key = get_encryption_key()
        f = Fernet(key)
        encrypted = f.encrypt(json_str.encode())
        result = base64.b64encode(encrypted).decode()
        logger.debug("encrypt_json: Successfully encrypted JSON data")
        return result
    except Exception as e:
        logger.error(f"encrypt_json: Failed to encrypt JSON: {e}", exc_info=True)
        raise


def decrypt_json(encrypted_json: str) -> dict:
    """Şifreli JSON verisini çözme"""
    if not encrypted_json:
        return {}
    try:
        import json
        key = get_encryption_key()
        f = Fernet(key)
        decrypted = f.decrypt(base64.b64decode(encrypted_json.encode()))
        json_str = decrypted.decode()
        result = json.loads(json_str)
        return result
    except Exception as e:
        logger.error(f"decrypt_json: Failed to decrypt JSON: {e}", exc_info=True)
        return {}


def try_decrypt_json(encrypted_json: Optional[str]) -> Optional[dict]:
    """
    Audit geçişi için: şifre çözülemezse None döner; çağıran legacy `details` kolonuna düşebilir.
    Boş dict geçerli bir çözüm sonucudur (None değildir).
    """
    if not encrypted_json or not str(encrypted_json).strip():
        return None
    try:
        import json
        key = get_encryption_key()
        f = Fernet(key)
        decrypted = f.decrypt(base64.b64decode(encrypted_json.encode()))
        return json.loads(decrypted.decode())
    except Exception:
        logger.debug("try_decrypt_json: decrypt failed")
        return None


def try_decrypt_secret(encrypted_secret: Optional[str]) -> Optional[str]:
    """Audit geçişi için: şifre çözülemezse None; başarılı çözüm boş string olabilir."""
    if not encrypted_secret or not str(encrypted_secret).strip():
        return None
    try:
        key = get_encryption_key()
        f = Fernet(key)
        decrypted = f.decrypt(base64.b64decode(encrypted_secret.encode()))
        return decrypted.decode()
    except Exception:
        logger.debug("try_decrypt_secret: decrypt failed")
        return None


def get_token_hash(token: str) -> str:
    """Hash a token using SHA-256 (for blacklist and refresh tokens)"""
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def create_refresh_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a refresh token (longer expiration than access token)"""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode.update({"exp": expire, "type": "refresh"})  # Mark as refresh token
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt


def decode_refresh_token(token: str) -> Optional[dict]:
    """Decode a refresh token"""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        # Verify it's a refresh token
        if payload.get("type") != "refresh":
            logger.warning("Token is not a refresh token")
            return None
        return payload
    except JWTError:
        return None


def generate_session_id() -> str:
    """Generate a unique session ID"""
    import secrets
    return secrets.token_urlsafe(32)  # 32 bytes = 43 characters base64url encoded


# ==================== Database-Level Encryption (pgcrypto) ====================

def check_pgcrypto_extension(db_session) -> bool:
    """Check if pgcrypto extension is installed in PostgreSQL"""
    try:
        from sqlalchemy import text
        result = db_session.execute(text("SELECT * FROM pg_extension WHERE extname = 'pgcrypto'"))
        return result.fetchone() is not None
    except Exception as e:
        logger.error(f"Failed to check pgcrypto extension: {e}", exc_info=True)
        return False


def create_pgcrypto_extension(db_session) -> bool:
    """Create pgcrypto extension in PostgreSQL"""
    try:
        from sqlalchemy import text
        db_session.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
        db_session.commit()
        logger.info("pgcrypto extension created successfully")
        return True
    except Exception as e:
        logger.error(f"Failed to create pgcrypto extension: {e}", exc_info=True)
        db_session.rollback()
        return False


def encrypt_column_pgcrypto(value: str, encryption_key: str) -> bytes:
    """
    Encrypt a column value using pgcrypto pgp_sym_encrypt.
    This function prepares the SQL query, actual encryption happens in database.
    
    Returns: SQL expression string for use in INSERT/UPDATE queries
    """
    if not value:
        return None
    
    # pgp_sym_encrypt returns bytea, we'll use it in raw SQL
    # Note: This should be used in raw SQL queries, not in ORM
    escaped_value = value.replace("'", "''")
    escaped_key = encryption_key.replace("'", "''")
    return f"pgp_sym_encrypt('{escaped_value}', '{escaped_key}')"


def decrypt_column_pgcrypto(encrypted_value: bytes, encryption_key: str) -> str:
    """
    Decrypt a column value using pgcrypto pgp_sym_decrypt.
    This function prepares the SQL query, actual decryption happens in database.
    
    Returns: SQL expression string for use in SELECT queries
    """
    if not encrypted_value:
        return None
    
    # pgp_sym_decrypt requires bytea input
    # Note: This should be used in raw SQL queries, not in ORM
    escaped_key = encryption_key.replace("'", "''")
    return f"pgp_sym_decrypt({encrypted_value}::bytea, '{escaped_key}')"


def encrypt_column_value(value: str, encryption_key: str, db_session) -> bytes:
    """
    Encrypt a column value using pgcrypto (executes in database).
    Returns the encrypted bytea value.
    """
    if not value:
        return None
    
    try:
        from sqlalchemy import text
        # Use parameterized query to prevent SQL injection
        result = db_session.execute(
            text("SELECT pgp_sym_encrypt(:value, :key) as encrypted"),
            {"value": value, "key": encryption_key}
        )
        row = result.fetchone()
        if row:
            return row[0]  # Returns bytea
        return None
    except Exception as e:
        logger.error(f"Failed to encrypt column value: {e}", exc_info=True)
        raise


def decrypt_column_value(encrypted_value: bytes, encryption_key: str, db_session) -> str:
    """
    Decrypt a column value using pgcrypto (executes in database).
    Returns the decrypted string value.
    """
    if not encrypted_value:
        return None
    
    try:
        from sqlalchemy import text
        from psycopg2.extensions import adapt, AsIs
        # Convert bytes to PostgreSQL bytea format
        # Use CAST function instead of ::bytea syntax in parameterized query
        result = db_session.execute(
            text("SELECT pgp_sym_decrypt(CAST(:encrypted AS bytea), :key) as decrypted"),
            {"encrypted": encrypted_value, "key": encryption_key}
        )
        row = result.fetchone()
        if row:
            return row[0]  # Returns text
        return None
    except Exception as e:
        logger.error(f"Failed to decrypt column value: {e}", exc_info=True)
        raise

