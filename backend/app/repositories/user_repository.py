from sqlalchemy.orm import Session
from typing import Optional, List
from app.models.user import User
from app.core.security import encrypt_secret


class UserRepository:
    def __init__(self, db: Session):
        self.db = db
    
    def get_by_id(self, user_id: int) -> Optional[User]:
        return self.db.query(User).filter(User.id == user_id).first()
    
    def get_by_username(self, username: str) -> Optional[User]:
        return self.db.query(User).filter(User.username == username).first()
    
    def get_by_email(self, email: str) -> Optional[User]:
        # Önce eski kolonda ara, sonra yeni kolonda ara (backward compatibility)
        user = self.db.query(User).filter(User.email == email).first()
        if user:
            return user
        # Yeni kolonda ara (şifrelenmiş email'leri kontrol et)
        from app.core.security import decrypt_secret
        all_users = self.db.query(User).filter(User.encrypted_email.isnot(None)).all()
        for u in all_users:
            if u.get_email == email:
                return u
        return None
    
    def create(self, user: User) -> User:
        # Email'i şifrele
        if user.email and not user.encrypted_email:
            user.encrypted_email = encrypt_secret(user.email)
            user.email = None  # Eski kolonu temizle
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user
    
    def update(self, user: User) -> User:
        # Email güncellenmişse şifrele
        if user.email and not user.encrypted_email:
            user.encrypted_email = encrypt_secret(user.email)
            user.email = None  # Eski kolonu temizle
        self.db.commit()
        self.db.refresh(user)
        return user

    def delete(self, user_id: int) -> bool:
        """Delete a user by ID"""
        user = self.get_by_id(user_id)
        if user:
            self.db.delete(user)
            self.db.commit()
            return True
        return False
    
    def get_all_local_users(self) -> List[User]:
        """Get all local users (excluding root)"""
        from app.models.user import UserType
        return (
            self.db.query(User)
            .filter(User.user_type == UserType.LOCAL)
            .all()
        )
    
    def get_by_user_type(self, user_type: str) -> List[User]:
        """Get users by user type"""
        from app.models.user import UserType
        return (
            self.db.query(User)
            .filter(User.user_type == UserType(user_type))
            .all()
        )










