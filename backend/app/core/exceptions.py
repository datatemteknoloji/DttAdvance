"""
Custom Exceptions Module
Phase 3.3: Error Handling & Information Disclosure
"""
from fastapi import HTTPException, status
from typing import Optional, Dict, Any
import traceback
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class BaseAPIException(HTTPException):
    """Base exception class for API errors"""
    
    def __init__(
        self,
        status_code: int,
        detail: str,
        error_code: Optional[str] = None,
        internal_detail: Optional[str] = None
    ):
        super().__init__(status_code=status_code, detail=detail)
        self.error_code = error_code
        self.internal_detail = internal_detail  # Never exposed to client


class ValidationException(BaseAPIException):
    """Validation error exception"""
    
    def __init__(self, detail: str, internal_detail: Optional[str] = None):
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=detail,
            error_code="VALIDATION_ERROR",
            internal_detail=internal_detail
        )


class AuthenticationException(BaseAPIException):
    """Authentication error exception"""
    
    def __init__(self, detail: str = "Authentication failed", internal_detail: Optional[str] = None):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
            error_code="AUTHENTICATION_ERROR",
            internal_detail=internal_detail
        )


class AuthorizationException(BaseAPIException):
    """Authorization error exception"""
    
    def __init__(self, detail: str = "Insufficient permissions", internal_detail: Optional[str] = None):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
            error_code="AUTHORIZATION_ERROR",
            internal_detail=internal_detail
        )


class NotFoundException(BaseAPIException):
    """Resource not found exception"""
    
    def __init__(self, resource: str = "Resource", internal_detail: Optional[str] = None):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{resource} not found",
            error_code="NOT_FOUND",
            internal_detail=internal_detail
        )


class ConflictException(BaseAPIException):
    """Resource conflict exception"""
    
    def __init__(self, detail: str, internal_detail: Optional[str] = None):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
            error_code="CONFLICT",
            internal_detail=internal_detail
        )


class InternalServerException(BaseAPIException):
    """Internal server error exception"""
    
    def __init__(self, detail: str = "An internal error occurred", internal_detail: Optional[str] = None):
        super().__init__(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=detail,
            error_code="INTERNAL_ERROR",
            internal_detail=internal_detail
        )


def mask_sensitive_data(data: Any) -> Any:
    """
    Mask sensitive data in error messages
    
    Args:
        data: Data to mask (can be str, dict, list, etc.)
        
    Returns:
        Masked data
    """
    if isinstance(data, str):
        # Mask email addresses
        import re
        data = re.sub(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b', '***@***.***', data)
        
        # Mask IP addresses
        data = re.sub(r'\b(?:\d{1,3}\.){3}\d{1,3}\b', '***.***.***.***', data)
        
        # Mask tokens (JWT-like strings)
        data = re.sub(r'\b[A-Za-z0-9_-]{20,}\b', '***TOKEN***', data)
        
        # Mask passwords
        if 'password' in data.lower() or 'pwd' in data.lower():
            data = re.sub(r'(?i)(password|pwd|pass)[:=]\s*[^\s,}]+', r'\1=***', data)
        
        return data
    
    elif isinstance(data, dict):
        # Mask sensitive keys
        sensitive_keys = ['password', 'pwd', 'pass', 'token', 'secret', 'key', 'email', 'ip', 'ip_address']
        masked = {}
        for key, value in data.items():
            if any(sensitive in key.lower() for sensitive in sensitive_keys):
                masked[key] = '***'
            else:
                masked[key] = mask_sensitive_data(value)
        return masked
    
    elif isinstance(data, list):
        return [mask_sensitive_data(item) for item in data]
    
    return data


def get_error_response(
    status_code: int,
    detail: str,
    error_code: Optional[str] = None,
    internal_detail: Optional[str] = None,
    exception: Optional[Exception] = None
) -> Dict[str, Any]:
    """
    Get standardized error response
    
    Args:
        status_code: HTTP status code
        detail: User-facing error message (will be masked in production)
        error_code: Error code for client handling
        internal_detail: Internal error detail (never exposed to client)
        exception: Exception object (for logging)
        
    Returns:
        Error response dictionary
    """
    # Mask sensitive data in detail
    masked_detail = mask_sensitive_data(detail) if not settings.DEBUG else detail
    
    # Build response
    response = {
        "detail": masked_detail,
    }
    
    if error_code:
        response["error_code"] = error_code
    
    # Only include stack trace in development
    if settings.DEBUG and exception:
        response["debug"] = {
            "internal_detail": internal_detail or str(exception),
            "traceback": traceback.format_exc()
        }
    
    # Log error (with full details)
    if exception:
        logger.error(
            f"Error {status_code}: {detail}",
            extra={
                "status_code": status_code,
                "error_code": error_code,
                "internal_detail": internal_detail or str(exception),
                "traceback": traceback.format_exc() if settings.DEBUG else None
            },
            exc_info=settings.DEBUG
        )
    
    return response

