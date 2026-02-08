from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from contextvars import ContextVar
from typing import Optional
from fastapi import Request
from app.core.config import settings

# Context variable to share DB session between middleware and endpoints
_db_session_context: ContextVar[Optional[sessionmaker]] = ContextVar('db_session', default=None)

engine = create_engine(
    f"postgresql://{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}@{settings.POSTGRES_HOST}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}",
    pool_pre_ping=True,
    pool_size=40,        # Increased from 10 to 40 for 100-150 concurrent users
    max_overflow=60,     # Increased from 20 to 60 (total max: 100 connections)
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db(request: Request = None):
    """
    Database session dependency
    
    Reuses DB session from middleware if available (performance optimization).
    This prevents opening 2 separate DB sessions per request (middleware + endpoint).
    Uses context variable to share session between middleware and endpoints.
    
    Note: request parameter is optional and injected automatically by FastAPI if needed.
    However, we use context variable instead for thread-safety.
    """
    # Check if middleware already created a DB session for this request (via context variable)
    db = _db_session_context.get()
    session_from_middleware = db is not None
    
    # If no session from middleware, create new one
    if db is None:
        db = SessionLocal()
        session_from_middleware = False
    
    try:
        yield db
    finally:
        # Close session only if we created it (not if it came from middleware)
        # Middleware will close its own session after response is sent
        if not session_from_middleware:
            db.close()
            # Clear context if we created and closed it
            _db_session_context.set(None)

def set_db_session_context(db):
    """Set DB session in context variable (called by middleware)"""
    _db_session_context.set(db)

def clear_db_session_context():
    """Clear DB session from context variable (called by middleware after response)"""
    _db_session_context.set(None)










