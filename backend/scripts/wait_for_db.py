"""Wait for PostgreSQL database to be ready before starting the application"""
import sys
import time
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from app.core.config import settings

def wait_for_database(max_retries=30, retry_interval=2):
    """PostgreSQL'in hazır olmasını bekle (retry logic)"""
    engine = create_engine(
        f"postgresql://{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}@{settings.POSTGRES_HOST}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}",
        pool_pre_ping=True,
    )
    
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
                sys.exit(1)
    return False

if __name__ == "__main__":
    wait_for_database()

