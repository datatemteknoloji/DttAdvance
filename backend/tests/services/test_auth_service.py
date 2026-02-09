"""
Unit tests for AuthService
"""
import pytest
from app.models.user import User, UserRole, UserType
from app.services.auth_service import AuthService
from app.core.security import get_password_hash
from app.repositories.user_repository import UserRepository


@pytest.mark.unit
class TestAuthService:
    """Test cases for AuthService"""
    
    def test_authenticate_user_success(self, db_session, test_user_data):
        """Test successful user authentication"""
        # Create test user
        user_repo = UserRepository(db_session)
        user = User(
            username=test_user_data["username"],
            email=test_user_data["email"],
            hashed_password=get_password_hash(test_user_data["password"]),
            role=UserRole.CUSTOMER,
            user_type=UserType.LOCAL,
            is_active=True
        )
        user_repo.create(user)
        
        # Test authentication
        auth_service = AuthService(db_session)
        authenticated_user = auth_service.authenticate_user(
            test_user_data["username"],
            test_user_data["password"]
        )
        
        assert authenticated_user is not None
        assert authenticated_user.username == test_user_data["username"]
        assert authenticated_user.role == UserRole.CUSTOMER
    
    def test_authenticate_user_invalid_password(self, db_session, test_user_data):
        """Test authentication with invalid password"""
        # Create test user
        user_repo = UserRepository(db_session)
        user = User(
            username=test_user_data["username"],
            email=test_user_data["email"],
            hashed_password=get_password_hash(test_user_data["password"]),
            role=UserRole.CUSTOMER,
            user_type=UserType.LOCAL,
            is_active=True
        )
        user_repo.create(user)
        
        # Test authentication with wrong password
        auth_service = AuthService(db_session)
        authenticated_user = auth_service.authenticate_user(
            test_user_data["username"],
            "wrongpassword"
        )
        
        assert authenticated_user is None
    
    def test_authenticate_user_inactive(self, db_session, test_user_data):
        """Test authentication with inactive user"""
        # Create inactive test user
        user_repo = UserRepository(db_session)
        user = User(
            username=test_user_data["username"],
            email=test_user_data["email"],
            hashed_password=get_password_hash(test_user_data["password"]),
            role=UserRole.CUSTOMER,
            user_type=UserType.LOCAL,
            is_active=False  # Inactive
        )
        user_repo.create(user)
        
        # Test authentication
        auth_service = AuthService(db_session)
        authenticated_user = auth_service.authenticate_user(
            test_user_data["username"],
            test_user_data["password"]
        )
        
        assert authenticated_user is None
    
    def test_authenticate_user_not_found(self, db_session):
        """Test authentication with non-existent user"""
        # Mock AD repository to avoid AD table dependencies
        from unittest.mock import Mock
        auth_service = AuthService(db_session)
        # Mock AD user repo to return None (no AD user found)
        auth_service.ad_user_repo = Mock()
        auth_service.ad_user_repo.get_by_username = Mock(return_value=None)
        
        authenticated_user = auth_service.authenticate_user(
            "nonexistent",
            "password123"
        )
        
        assert authenticated_user is None
    
    def test_authenticate_root_user(self, db_session):
        """Test root user authentication"""
        # Create root user
        user_repo = UserRepository(db_session)
        root_user = User(
            username="root",
            email="root@example.com",
            hashed_password=get_password_hash("root123"),
            role=UserRole.ADMIN,
            user_type=UserType.ROOT,
            is_active=True
        )
        user_repo.create(root_user)
        
        # Test authentication
        auth_service = AuthService(db_session)
        authenticated_user = auth_service.authenticate_user("root", "root123")
        
        assert authenticated_user is not None
        assert authenticated_user.username == "root"
        assert authenticated_user.role == UserRole.ADMIN

