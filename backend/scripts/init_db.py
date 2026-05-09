"""Database initialization script — creates default admin user."""
from sqlalchemy.orm import Session
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from app.core.database import SessionLocal, engine
from app.models.user import User, UserRole, UserType
from app.core.security import get_password_hash
import time

def wait_for_database(max_retries=30, retry_interval=2):
    """PostgreSQL'in hazır olmasını bekle (retry logic)"""
    print("Waiting for PostgreSQL to be ready...")
    for attempt in range(max_retries):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            print(f"✓ PostgreSQL is ready (attempt {attempt + 1}/{max_retries})")
            return True
        except OperationalError as e:
            if attempt < max_retries - 1:
                print(f"PostgreSQL not ready yet, waiting {retry_interval}s... (attempt {attempt + 1}/{max_retries})")
                time.sleep(retry_interval)
            else:
                print(f"✗ PostgreSQL connection failed after {max_retries} attempts: {e}")
                raise
    return False

def init_db():
    """Initialize database with default admin user"""
    # Wait for PostgreSQL to be ready
    wait_for_database()
    
    # Note: Tables are created by Alembic migrations, not by Base.metadata.create_all()
    # This function only creates the default admin user and initial data
    # Enum types are created by Alembic migrations if needed
    
    db = SessionLocal()
    try:
        # Check if admin user exists
        admin = db.query(User).filter(User.username == "root").first()
        if not admin:
            # Get root password from settings (supports encrypted passwords)
            from app.core.config import settings
            root_password = settings.resolved_root_password
            admin = User(
                username="root",
                email="admin@datacop.local",
                hashed_password=get_password_hash(root_password),
                role=UserRole.ADMIN,
                user_type=UserType.ROOT,  # Root user is always ROOT type
                is_active=True,
            )
            db.add(admin)
            db.commit()
            print(f"✓ Default admin user created: root / {root_password}")
        else:
            # Ensure existing root user has ROOT type (migration safety)
            if admin.user_type != UserType.ROOT:
                admin.user_type = UserType.ROOT
                db.commit()
                print(f"✓ Updated existing root user to ROOT type")
            else:
                print("✓ Admin user already exists")
    finally:
        db.close()

if __name__ == "__main__":
    init_db()
