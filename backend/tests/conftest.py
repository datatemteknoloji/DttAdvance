"""
Pytest configuration and fixtures for DataCop Enterprise Platform tests
"""
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient
from typing import Generator

from app.core.database import Base, get_db
from app.main import app
from app.core.config import settings

# Import only models needed for tests (avoid ARRAY type issues with SQLite)
from app.models.user import User
from app.models.vcenter import VCenter
from app.models.vm import VM

# In-memory SQLite database for testing
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

# Enable foreign key constraints for SQLite
@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_conn, connection_record):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="function")
def db_session() -> Generator[Session, None, None]:
    """
    Create a fresh database session for each test.
    Database is created and dropped for each test function.
    Only includes models needed for testing (User, VCenter, VM).
    """
    # Drop all tables first to avoid index conflicts
    Base.metadata.drop_all(bind=engine, checkfirst=True)
    
    # Create only the tables we need for tests
    # This avoids ARRAY type issues with SQLite
    User.__table__.create(bind=engine, checkfirst=True)
    VCenter.__table__.create(bind=engine, checkfirst=True)
    VM.__table__.create(bind=engine, checkfirst=True)
    
    # Create session
    session = TestingSessionLocal()
    
    try:
        yield session
    finally:
        session.close()
        # Drop all tables after test
        Base.metadata.drop_all(bind=engine, checkfirst=True)


@pytest.fixture(scope="function")
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """
    Create a test client with database dependency override.
    """
    def override_get_db():
        try:
            yield db_session
        finally:
            pass
    
    app.dependency_overrides[get_db] = override_get_db
    
    with TestClient(app) as test_client:
        yield test_client
    
    # Clean up
    app.dependency_overrides.clear()


@pytest.fixture(scope="function")
def test_user_data():
    """Sample user data for testing"""
    return {
        "username": "testuser",
        "email": "test@example.com",
        "password": "testpass123",
        "role": "CUSTOMER",
    }


@pytest.fixture(scope="function")
def test_admin_user_data():
    """Sample admin user data for testing"""
    return {
        "username": "testadmin",
        "email": "admin@example.com",
        "password": "adminpass123",
        "role": "ADMIN",
    }

