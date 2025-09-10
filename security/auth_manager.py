#!/usr/bin/env python3
"""
Authentication and Authorization Manager
Handles user authentication, authorization, and security policies
"""

import asyncio
import hashlib
import logging
import secrets
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set

import asyncpg
import redis
from jose import JWTError, jwt
from passlib.context import CryptContext

logger = logging.getLogger(__name__)

class AuthManager:
    def __init__(self, database_url: str, redis_url: str, secret_key: str):
        self.database_url = database_url
        self.redis_url = redis_url
        self.redis_client = redis.Redis.from_url(redis_url)
        self.secret_key = secret_key
        self.algorithm = "HS256"
        self.access_token_expire_minutes = 30
        self.refresh_token_expire_days = 7
        
        # Password hashing
        self.pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
        
        # Rate limiting
        self.max_login_attempts = 5
        self.login_attempt_window = 300  # 5 minutes
        
        # Session management
        self.session_timeout = 3600  # 1 hour
    
    async def create_user(self, username: str, email: str, password: str, 
                         role: str = "user") -> Dict:
        """Create a new user"""
        try:
            conn = await asyncpg.connect(self.database_url)
            
            # Check if user already exists
            existing_user = await conn.fetchrow(
                "SELECT id FROM users WHERE username = $1 OR email = $2",
                username, email
            )
            if existing_user:
                raise ValueError("Username or email already exists")
            
            # Hash password
            hashed_password = self.pwd_context.hash(password)
            
            # Create user
            user_id = await conn.fetchval("""
                INSERT INTO users (username, email, password_hash, role)
                VALUES ($1, $2, $3, $4) RETURNING id
            """, username, email, hashed_password, role)
            
            await conn.close()
            
            logger.info(f"Created user: {username}")
            return {
                "id": user_id,
                "username": username,
                "email": email,
                "role": role
            }
            
        except Exception as e:
            logger.error(f"Error creating user {username}: {e}")
            raise
    
    async def authenticate_user(self, username: str, password: str) -> Optional[Dict]:
        """Authenticate user with username and password"""
        try:
            # Check rate limiting
            if await self.is_rate_limited(username):
                raise ValueError("Too many login attempts. Please try again later.")
            
            conn = await asyncpg.connect(self.database_url)
            
            # Get user
            user = await conn.fetchrow(
                "SELECT * FROM users WHERE username = $1", username
            )
            
            if not user:
                await self.record_failed_attempt(username)
                await conn.close()
                return None
            
            # Verify password
            if not self.pwd_context.verify(password, user["password_hash"]):
                await self.record_failed_attempt(username)
                await conn.close()
                return None
            
            # Reset failed attempts on successful login
            await self.reset_failed_attempts(username)
            
            # Update last login
            await conn.execute(
                "UPDATE users SET last_login = NOW() WHERE id = $1",
                user["id"]
            )
            
            await conn.close()
            
            logger.info(f"User authenticated: {username}")
            return dict(user)
            
        except Exception as e:
            logger.error(f"Error authenticating user {username}: {e}")
            raise
    
    async def create_access_token(self, user: Dict) -> Dict[str, str]:
        """Create access and refresh tokens for user"""
        try:
            # Create access token
            access_token_expires = timedelta(minutes=self.access_token_expire_minutes)
            access_token = jwt.encode(
                {
                    "sub": user["username"],
                    "user_id": user["id"],
                    "role": user["role"],
                    "exp": datetime.utcnow() + access_token_expires
                },
                self.secret_key,
                algorithm=self.algorithm
            )
            
            # Create refresh token
            refresh_token_expires = timedelta(days=self.refresh_token_expire_days)
            refresh_token = jwt.encode(
                {
                    "sub": user["username"],
                    "user_id": user["id"],
                    "type": "refresh",
                    "exp": datetime.utcnow() + refresh_token_expires
                },
                self.secret_key,
                algorithm=self.algorithm
            )
            
            # Store refresh token in Redis
            await self.store_refresh_token(user["id"], refresh_token, refresh_token_expires)
            
            return {
                "access_token": access_token,
                "refresh_token": refresh_token,
                "token_type": "bearer",
                "expires_in": self.access_token_expire_minutes * 60
            }
            
        except Exception as e:
            logger.error(f"Error creating tokens for user {user['username']}: {e}")
            raise
    
    async def verify_token(self, token: str) -> Optional[Dict]:
        """Verify and decode JWT token"""
        try:
            payload = jwt.decode(token, self.secret_key, algorithms=[self.algorithm])
            username = payload.get("sub")
            user_id = payload.get("user_id")
            
            if not username or not user_id:
                return None
            
            # Check if token is blacklisted
            if await self.is_token_blacklisted(token):
                return None
            
            return {
                "username": username,
                "user_id": user_id,
                "role": payload.get("role", "user")
            }
            
        except JWTError:
            return None
    
    async def refresh_access_token(self, refresh_token: str) -> Optional[Dict[str, str]]:
        """Refresh access token using refresh token"""
        try:
            # Verify refresh token
            payload = jwt.decode(refresh_token, self.secret_key, algorithms=[self.algorithm])
            
            if payload.get("type") != "refresh":
                return None
            
            user_id = payload.get("user_id")
            username = payload.get("sub")
            
            if not user_id or not username:
                return None
            
            # Check if refresh token exists in Redis
            if not await self.verify_refresh_token(user_id, refresh_token):
                return None
            
            # Get user from database
            conn = await asyncpg.connect(self.database_url)
            user = await conn.fetchrow("SELECT * FROM users WHERE id = $1", user_id)
            await conn.close()
            
            if not user:
                return None
            
            # Create new access token
            access_token_expires = timedelta(minutes=self.access_token_expire_minutes)
            access_token = jwt.encode(
                {
                    "sub": user["username"],
                    "user_id": user["id"],
                    "role": user["role"],
                    "exp": datetime.utcnow() + access_token_expires
                },
                self.secret_key,
                algorithm=self.algorithm
            )
            
            return {
                "access_token": access_token,
                "token_type": "bearer",
                "expires_in": self.access_token_expire_minutes * 60
            }
            
        except JWTError:
            return None
    
    async def revoke_token(self, token: str) -> bool:
        """Revoke/blacklist a token"""
        try:
            # Decode token to get expiration
            payload = jwt.decode(token, self.secret_key, algorithms=[self.algorithm])
            exp = payload.get("exp")
            
            if exp:
                # Add to blacklist with expiration
                ttl = int(exp - datetime.utcnow().timestamp())
                if ttl > 0:
                    self.redis_client.setex(f"blacklist:{token}", ttl, "1")
                    return True
            
            return False
            
        except JWTError:
            return False
    
    async def logout_user(self, user_id: int, refresh_token: str = None) -> bool:
        """Logout user and revoke tokens"""
        try:
            # Revoke refresh token
            if refresh_token:
                await self.revoke_refresh_token(user_id, refresh_token)
            
            # Add user to logout list for session invalidation
            self.redis_client.sadd("logged_out_users", user_id)
            
            logger.info(f"User {user_id} logged out")
            return True
            
        except Exception as e:
            logger.error(f"Error logging out user {user_id}: {e}")
            return False
    
    async def check_permission(self, user_id: int, resource: str, action: str) -> bool:
        """Check if user has permission for resource and action"""
        try:
            conn = await asyncpg.connect(self.database_url)
            
            # Get user role
            user = await conn.fetchrow("SELECT role FROM users WHERE id = $1", user_id)
            if not user:
                return False
            
            role = user["role"]
            
            # Admin has all permissions
            if role == "admin":
                return True
            
            # Define permissions matrix
            permissions = {
                "user": {
                    "projects": ["read", "create"],
                    "builds": ["read", "create"],
                    "deployments": ["read", "create"]
                },
                "project_admin": {
                    "projects": ["read", "create", "update", "delete"],
                    "builds": ["read", "create", "update"],
                    "deployments": ["read", "create", "update"]
                }
            }
            
            user_permissions = permissions.get(role, {})
            resource_permissions = user_permissions.get(resource, [])
            
            await conn.close()
            return action in resource_permissions
            
        except Exception as e:
            logger.error(f"Error checking permission for user {user_id}: {e}")
            return False
    
    async def is_rate_limited(self, username: str) -> bool:
        """Check if user is rate limited"""
        key = f"login_attempts:{username}"
        attempts = self.redis_client.get(key)
        return attempts and int(attempts) >= self.max_login_attempts
    
    async def record_failed_attempt(self, username: str):
        """Record failed login attempt"""
        key = f"login_attempts:{username}"
        current_attempts = self.redis_client.get(key)
        
        if current_attempts:
            self.redis_client.incr(key)
        else:
            self.redis_client.setex(key, self.login_attempt_window, 1)
    
    async def reset_failed_attempts(self, username: str):
        """Reset failed login attempts"""
        key = f"login_attempts:{username}"
        self.redis_client.delete(key)
    
    async def is_token_blacklisted(self, token: str) -> bool:
        """Check if token is blacklisted"""
        return bool(self.redis_client.get(f"blacklist:{token}"))
    
    async def store_refresh_token(self, user_id: int, refresh_token: str, expires: timedelta):
        """Store refresh token in Redis"""
        key = f"refresh_token:{user_id}"
        self.redis_client.setex(key, expires, refresh_token)
    
    async def verify_refresh_token(self, user_id: int, refresh_token: str) -> bool:
        """Verify refresh token exists in Redis"""
        key = f"refresh_token:{user_id}"
        stored_token = self.redis_client.get(key)
        return stored_token and stored_token.decode() == refresh_token
    
    async def revoke_refresh_token(self, user_id: int, refresh_token: str):
        """Revoke refresh token"""
        key = f"refresh_token:{user_id}"
        self.redis_client.delete(key)
    
    async def change_password(self, user_id: int, old_password: str, new_password: str) -> bool:
        """Change user password"""
        try:
            conn = await asyncpg.connect(self.database_url)
            
            # Get current password hash
            user = await conn.fetchrow("SELECT password_hash FROM users WHERE id = $1", user_id)
            if not user:
                return False
            
            # Verify old password
            if not self.pwd_context.verify(old_password, user["password_hash"]):
                return False
            
            # Hash new password
            new_password_hash = self.pwd_context.hash(new_password)
            
            # Update password
            await conn.execute(
                "UPDATE users SET password_hash = $1, updated_at = NOW() WHERE id = $2",
                new_password_hash, user_id
            )
            
            await conn.close()
            
            logger.info(f"Password changed for user {user_id}")
            return True
            
        except Exception as e:
            logger.error(f"Error changing password for user {user_id}: {e}")
            return False
    
    async def get_user_sessions(self, user_id: int) -> List[Dict]:
        """Get active sessions for user"""
        try:
            # Get refresh tokens
            key = f"refresh_token:{user_id}"
            refresh_token = self.redis_client.get(key)
            
            sessions = []
            if refresh_token:
                # Decode token to get info
                try:
                    payload = jwt.decode(refresh_token, self.secret_key, algorithms=[self.algorithm])
                    sessions.append({
                        "type": "refresh",
                        "created_at": datetime.fromtimestamp(payload.get("iat", 0)).isoformat(),
                        "expires_at": datetime.fromtimestamp(payload.get("exp", 0)).isoformat()
                    })
                except JWTError:
                    pass
            
            return sessions
            
        except Exception as e:
            logger.error(f"Error getting sessions for user {user_id}: {e}")
            return []

# Example usage
async def main():
    """Test authentication manager"""
    auth_manager = AuthManager(
        database_url="postgresql://odoo:odoo_password@localhost:5432/odoo_platform",
        redis_url="redis://localhost:6379",
        secret_key="your-secret-key-here"
    )
    
    # Create test user
    try:
        user = await auth_manager.create_user("testuser", "test@example.com", "password123")
        print(f"Created user: {user}")
        
        # Authenticate user
        auth_user = await auth_manager.authenticate_user("testuser", "password123")
        if auth_user:
            print(f"Authenticated user: {auth_user['username']}")
            
            # Create tokens
            tokens = await auth_manager.create_access_token(auth_user)
            print(f"Created tokens: {tokens}")
            
            # Verify token
            token_info = await auth_manager.verify_token(tokens["access_token"])
            if token_info:
                print(f"Token verified: {token_info}")
            
        else:
            print("Authentication failed")
            
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    asyncio.run(main())
