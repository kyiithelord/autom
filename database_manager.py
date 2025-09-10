#!/usr/bin/env python3
"""
Database Manager for Odoo Platform
Handles database creation, isolation, and management
"""

import asyncio
import logging
import os
import subprocess
from datetime import datetime
from typing import Dict, List, Optional

import asyncpg
import psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT

logger = logging.getLogger(__name__)

class DatabaseManager:
    def __init__(self, host: str = "localhost", port: int = 5432, 
                 user: str = "postgres", password: str = "odoo_password"):
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.main_db = "odoo_platform"
    
    async def create_connection(self, database: str = None) -> asyncpg.Connection:
        """Create async database connection"""
        db_name = database or self.main_db
        return await asyncpg.connect(
            host=self.host,
            port=self.port,
            user=self.user,
            password=self.password,
            database=db_name
        )
    
    def create_sync_connection(self, database: str = None) -> psycopg2.extensions.connection:
        """Create synchronous database connection"""
        db_name = database or self.main_db
        return psycopg2.connect(
            host=self.host,
            port=self.port,
            user=self.user,
            password=self.password,
            database=db_name
        )
    
    async def create_project_database(self, project_name: str, environment: str) -> Dict[str, str]:
        """Create isolated database for project environment"""
        db_name = f"{project_name}_{environment}"
        user_name = f"{db_name}_user"
        password = self._generate_password()
        
        try:
            # Connect to postgres database to create new database
            conn = await self.create_connection("postgres")
            
            # Create database
            await conn.execute(f'CREATE DATABASE "{db_name}"')
            
            # Create user
            await conn.execute(f'CREATE USER "{user_name}" WITH PASSWORD $1', password)
            
            # Grant privileges
            await conn.execute(f'GRANT ALL PRIVILEGES ON DATABASE "{db_name}" TO "{user_name}"')
            
            await conn.close()
            
            # Connect to new database to set up schema
            new_conn = await self.create_connection(db_name)
            
            # Grant schema privileges
            await new_conn.execute(f'GRANT ALL ON SCHEMA public TO "{user_name}"')
            await new_conn.execute(f'GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO "{user_name}"')
            await new_conn.execute(f'GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO "{user_name}"')
            
            await new_conn.close()
            
            logger.info(f"Created database {db_name} with user {user_name}")
            
            return {
                "database_name": db_name,
                "username": user_name,
                "password": password,
                "host": self.host,
                "port": self.port
            }
            
        except Exception as e:
            logger.error(f"Failed to create database {db_name}: {e}")
            raise
    
    async def drop_project_database(self, project_name: str, environment: str) -> bool:
        """Drop project database and user"""
        db_name = f"{project_name}_{environment}"
        user_name = f"{db_name}_user"
        
        try:
            conn = await self.create_connection("postgres")
            
            # Terminate connections to the database
            await conn.execute("""
                SELECT pg_terminate_backend(pid) 
                FROM pg_stat_activity 
                WHERE datname = $1 AND pid <> pg_backend_pid()
            """, db_name)
            
            # Drop database
            await conn.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
            
            # Drop user
            await conn.execute(f'DROP USER IF EXISTS "{user_name}"')
            
            await conn.close()
            
            logger.info(f"Dropped database {db_name} and user {user_name}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to drop database {db_name}: {e}")
            return False
    
    async def backup_database(self, project_name: str, environment: str, 
                            backup_path: str) -> Dict[str, any]:
        """Create database backup"""
        db_name = f"{project_name}_{environment}"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_file = f"{backup_path}/{db_name}_{timestamp}.sql"
        
        try:
            # Create backup using pg_dump
            cmd = [
                "pg_dump",
                "-h", self.host,
                "-p", str(self.port),
                "-U", self.user,
                "-d", db_name,
                "-f", backup_file,
                "--verbose"
            ]
            
            # Set password via environment variable
            env = os.environ.copy()
            env["PGPASSWORD"] = self.password
            
            result = subprocess.run(cmd, env=env, capture_output=True, text=True)
            
            if result.returncode != 0:
                raise Exception(f"pg_dump failed: {result.stderr}")
            
            # Get file size
            file_size = os.path.getsize(backup_file)
            
            logger.info(f"Created backup {backup_file} ({file_size} bytes)")
            
            return {
                "backup_file": backup_file,
                "file_size": file_size,
                "created_at": datetime.now().isoformat(),
                "database_name": db_name
            }
            
        except Exception as e:
            logger.error(f"Failed to backup database {db_name}: {e}")
            raise
    
    async def restore_database(self, project_name: str, environment: str, 
                             backup_file: str) -> bool:
        """Restore database from backup"""
        db_name = f"{project_name}_{environment}"
        
        try:
            # First, drop existing database
            await self.drop_project_database(project_name, environment)
            
            # Create new database
            await self.create_project_database(project_name, environment)
            
            # Restore from backup
            cmd = [
                "psql",
                "-h", self.host,
                "-p", str(self.port),
                "-U", self.user,
                "-d", db_name,
                "-f", backup_file
            ]
            
            env = os.environ.copy()
            env["PGPASSWORD"] = self.password
            
            result = subprocess.run(cmd, env=env, capture_output=True, text=True)
            
            if result.returncode != 0:
                raise Exception(f"psql restore failed: {result.stderr}")
            
            logger.info(f"Restored database {db_name} from {backup_file}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to restore database {db_name}: {e}")
            return False
    
    async def list_project_databases(self) -> List[Dict[str, str]]:
        """List all project databases"""
        try:
            conn = await self.create_connection("postgres")
            
            # Get all databases that match project pattern
            rows = await conn.fetch("""
                SELECT datname, pg_size_pretty(pg_database_size(datname)) as size
                FROM pg_database 
                WHERE datname LIKE '%_dev' OR datname LIKE '%_staging' OR datname LIKE '%_production'
                ORDER BY datname
            """)
            
            await conn.close()
            
            return [{"name": row["datname"], "size": row["size"]} for row in rows]
            
        except Exception as e:
            logger.error(f"Failed to list databases: {e}")
            return []
    
    async def get_database_info(self, project_name: str, environment: str) -> Dict[str, any]:
        """Get detailed information about a database"""
        db_name = f"{project_name}_{environment}"
        
        try:
            conn = await self.create_connection(db_name)
            
            # Get database size
            size_result = await conn.fetchrow("SELECT pg_database_size($1) as size", db_name)
            size = size_result["size"] if size_result else 0
            
            # Get table count
            table_count = await conn.fetchval("""
                SELECT COUNT(*) FROM information_schema.tables 
                WHERE table_schema = 'public'
            """)
            
            # Get connection count
            conn_count = await conn.fetchval("""
                SELECT COUNT(*) FROM pg_stat_activity 
                WHERE datname = $1
            """, db_name)
            
            await conn.close()
            
            return {
                "database_name": db_name,
                "size_bytes": size,
                "size_human": self._format_bytes(size),
                "table_count": table_count,
                "connection_count": conn_count,
                "status": "active" if conn_count > 0 else "inactive"
            }
            
        except Exception as e:
            logger.error(f"Failed to get database info for {db_name}: {e}")
            return {"database_name": db_name, "status": "error", "error": str(e)}
    
    def _generate_password(self, length: int = 16) -> str:
        """Generate secure password for database user"""
        import secrets
        import string
        
        alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
        return ''.join(secrets.choice(alphabet) for _ in range(length))
    
    def _format_bytes(self, bytes_value: int) -> str:
        """Format bytes to human readable format"""
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if bytes_value < 1024.0:
                return f"{bytes_value:.1f} {unit}"
            bytes_value /= 1024.0
        return f"{bytes_value:.1f} PB"

# Example usage and testing
async def main():
    """Test database manager functionality"""
    db_manager = DatabaseManager()
    
    # Test creating a project database
    try:
        result = await db_manager.create_project_database("test-project", "dev")
        print(f"Created database: {result}")
        
        # Test getting database info
        info = await db_manager.get_database_info("test-project", "dev")
        print(f"Database info: {info}")
        
        # Test listing databases
        databases = await db_manager.list_project_databases()
        print(f"Project databases: {databases}")
        
        # Test backup
        backup_info = await db_manager.backup_database("test-project", "dev", "/tmp")
        print(f"Backup created: {backup_info}")
        
        # Clean up
        await db_manager.drop_project_database("test-project", "dev")
        print("Database cleaned up")
        
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    asyncio.run(main())
