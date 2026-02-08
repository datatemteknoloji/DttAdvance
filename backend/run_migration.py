#!/usr/bin/env python3
"""Run migration to add items_per_page to user_preferences"""
import sys
import os

# Add backend to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sqlalchemy import create_engine, text
from app.core.config import settings

def run_migration():
    """Run migration to add items_per_page column"""
    # Create database connection string
    database_url = f"postgresql://{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}@{settings.POSTGRES_HOST}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}"
    
    engine = create_engine(database_url)
    
    try:
        with engine.connect() as conn:
            # Check if column already exists
            check_query = text("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name='user_preferences' AND column_name='items_per_page'
            """)
            result = conn.execute(check_query)
            if result.fetchone():
                print("Column 'items_per_page' already exists. Skipping migration.")
                return
            
            # Add column
            print("Adding 'items_per_page' column to 'user_preferences' table...")
            conn.execute(text("""
                ALTER TABLE user_preferences 
                ADD COLUMN items_per_page INTEGER
            """))
            
            # Set default value to 20 for existing records
            print("Setting default value to 20 for existing records...")
            conn.execute(text("""
                UPDATE user_preferences 
                SET items_per_page = 20 
                WHERE items_per_page IS NULL
            """))
            
            conn.commit()
            print("Migration completed successfully!")
            
    except Exception as e:
        print(f"Migration failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    run_migration()

