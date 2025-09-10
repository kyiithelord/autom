#!/usr/bin/env python3
"""
Security Policies for Odoo Platform
Defines security policies, input validation, and threat protection
"""

import asyncio
import hashlib
import ipaddress
import logging
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set

import redis
from fastapi import HTTPException, Request

logger = logging.getLogger(__name__)

class SecurityPolicies:
    def __init__(self, redis_url: str):
        self.redis_client = redis.Redis.from_url(redis_url)
        
        # Rate limiting configurations
        self.rate_limits = {
            "api": {"requests": 100, "window": 60},  # 100 requests per minute
            "login": {"requests": 5, "window": 300},  # 5 login attempts per 5 minutes
            "webhook": {"requests": 50, "window": 60},  # 50 webhooks per minute
            "build": {"requests": 10, "window": 300},  # 10 builds per 5 minutes
        }
        
        # IP whitelist/blacklist
        self.blocked_ips = set()
        self.allowed_ips = set()
        
        # Input validation patterns
        self.validation_patterns = {
            "username": re.compile(r"^[a-zA-Z0-9_-]{3,30}$"),
            "email": re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"),
            "project_name": re.compile(r"^[a-zA-Z0-9_-]{3,50}$"),
            "repository_url": re.compile(r"^https?://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/.*$"),
            "branch_name": re.compile(r"^[a-zA-Z0-9._/-]{1,100}$"),
        }
        
        # SQL injection patterns
        self.sql_injection_patterns = [
            r"(\b(SELECT|INSERT|UPDATE|DELETE|DROP|CREATE|ALTER|EXEC|UNION)\b)",
            r"(--|#|\/\*|\*\/)",
            r"(\b(OR|AND)\s+\d+\s*=\s*\d+)",
            r"(\b(OR|AND)\s+'.*'\s*=\s*'.*')",
            r"(\bUNION\s+SELECT\b)",
            r"(\bDROP\s+TABLE\b)",
            r"(\bINSERT\s+INTO\b)",
            r"(\bUPDATE\s+SET\b)",
            r"(\bDELETE\s+FROM\b)",
        ]
        
        # XSS patterns
        self.xss_patterns = [
            r"<script[^>]*>.*?</script>",
            r"javascript:",
            r"on\w+\s*=",
            r"<iframe[^>]*>.*?</iframe>",
            r"<object[^>]*>.*?</object>",
            r"<embed[^>]*>.*?</embed>",
            r"<link[^>]*>.*?</link>",
            r"<meta[^>]*>.*?</meta>",
        ]
    
    async def check_rate_limit(self, identifier: str, limit_type: str) -> bool:
        """Check if request is within rate limit"""
        try:
            limit_config = self.rate_limits.get(limit_type)
            if not limit_config:
                return True
            
            key = f"rate_limit:{limit_type}:{identifier}"
            current_requests = self.redis_client.get(key)
            
            if current_requests is None:
                # First request in window
                self.redis_client.setex(key, limit_config["window"], 1)
                return True
            
            current_count = int(current_requests)
            if current_count >= limit_config["requests"]:
                return False
            
            # Increment counter
            self.redis_client.incr(key)
            return True
            
        except Exception as e:
            logger.error(f"Error checking rate limit: {e}")
            return True  # Allow on error
    
    async def check_ip_access(self, ip_address: str) -> bool:
        """Check if IP address is allowed"""
        try:
            # Check if IP is blocked
            if ip_address in self.blocked_ips:
                return False
            
            # Check if IP is in allowed list (if whitelist is enabled)
            if self.allowed_ips and ip_address not in self.allowed_ips:
                return False
            
            return True
            
        except Exception as e:
            logger.error(f"Error checking IP access: {e}")
            return True  # Allow on error
    
    def validate_input(self, input_data: str, input_type: str) -> bool:
        """Validate input data against patterns"""
        try:
            pattern = self.validation_patterns.get(input_type)
            if not pattern:
                return True
            
            return bool(pattern.match(input_data))
            
        except Exception as e:
            logger.error(f"Error validating input: {e}")
            return False
    
    def detect_sql_injection(self, input_data: str) -> bool:
        """Detect potential SQL injection attempts"""
        try:
            input_lower = input_data.lower()
            for pattern in self.sql_injection_patterns:
                if re.search(pattern, input_lower, re.IGNORECASE):
                    logger.warning(f"SQL injection attempt detected: {input_data}")
                    return True
            return False
            
        except Exception as e:
            logger.error(f"Error detecting SQL injection: {e}")
            return False
    
    def detect_xss(self, input_data: str) -> bool:
        """Detect potential XSS attempts"""
        try:
            for pattern in self.xss_patterns:
                if re.search(pattern, input_data, re.IGNORECASE):
                    logger.warning(f"XSS attempt detected: {input_data}")
                    return True
            return False
            
        except Exception as e:
            logger.error(f"Error detecting XSS: {e}")
            return False
    
    def sanitize_input(self, input_data: str) -> str:
        """Sanitize input data"""
        try:
            # Remove null bytes
            input_data = input_data.replace('\x00', '')
            
            # Remove control characters except newlines and tabs
            input_data = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', input_data)
            
            # HTML encode special characters
            input_data = input_data.replace('&', '&amp;')
            input_data = input_data.replace('<', '&lt;')
            input_data = input_data.replace('>', '&gt;')
            input_data = input_data.replace('"', '&quot;')
            input_data = input_data.replace("'", '&#x27;')
            
            return input_data
            
        except Exception as e:
            logger.error(f"Error sanitizing input: {e}")
            return input_data
    
    async def log_security_event(self, event_type: str, details: Dict, ip_address: str = None):
        """Log security events"""
        try:
            event = {
                "timestamp": datetime.now().isoformat(),
                "type": event_type,
                "details": details,
                "ip_address": ip_address
            }
            
            # Store in Redis
            self.redis_client.lpush("security_events", str(event))
            
            # Keep only last 1000 events
            self.redis_client.ltrim("security_events", 0, 999)
            
            logger.warning(f"Security event: {event_type} - {details}")
            
        except Exception as e:
            logger.error(f"Error logging security event: {e}")
    
    async def block_ip(self, ip_address: str, duration: int = 3600):
        """Block IP address for specified duration"""
        try:
            self.blocked_ips.add(ip_address)
            self.redis_client.setex(f"blocked_ip:{ip_address}", duration, "1")
            logger.info(f"Blocked IP: {ip_address} for {duration} seconds")
            
        except Exception as e:
            logger.error(f"Error blocking IP: {e}")
    
    async def unblock_ip(self, ip_address: str):
        """Unblock IP address"""
        try:
            self.blocked_ips.discard(ip_address)
            self.redis_client.delete(f"blocked_ip:{ip_address}")
            logger.info(f"Unblocked IP: {ip_address}")
            
        except Exception as e:
            logger.error(f"Error unblocking IP: {e}")
    
    async def add_allowed_ip(self, ip_address: str):
        """Add IP to allowed list"""
        try:
            self.allowed_ips.add(ip_address)
            self.redis_client.sadd("allowed_ips", ip_address)
            logger.info(f"Added allowed IP: {ip_address}")
            
        except Exception as e:
            logger.error(f"Error adding allowed IP: {e}")
    
    async def remove_allowed_ip(self, ip_address: str):
        """Remove IP from allowed list"""
        try:
            self.allowed_ips.discard(ip_address)
            self.redis_client.srem("allowed_ips", ip_address)
            logger.info(f"Removed allowed IP: {ip_address}")
            
        except Exception as e:
            logger.error(f"Error removing allowed IP: {e}")
    
    async def load_security_config(self):
        """Load security configuration from Redis"""
        try:
            # Load blocked IPs
            blocked_ips = self.redis_client.keys("blocked_ip:*")
            for key in blocked_ips:
                ip = key.decode().replace("blocked_ip:", "")
                self.blocked_ips.add(ip)
            
            # Load allowed IPs
            allowed_ips = self.redis_client.smembers("allowed_ips")
            for ip in allowed_ips:
                self.allowed_ips.add(ip.decode())
            
            logger.info(f"Loaded security config: {len(self.blocked_ips)} blocked IPs, {len(self.allowed_ips)} allowed IPs")
            
        except Exception as e:
            logger.error(f"Error loading security config: {e}")
    
    def generate_csrf_token(self, user_id: int) -> str:
        """Generate CSRF token for user"""
        try:
            timestamp = str(int(datetime.now().timestamp()))
            data = f"{user_id}:{timestamp}:{self.redis_client.get('csrf_secret') or 'default_secret'}"
            return hashlib.sha256(data.encode()).hexdigest()
            
        except Exception as e:
            logger.error(f"Error generating CSRF token: {e}")
            return ""
    
    def verify_csrf_token(self, user_id: int, token: str) -> bool:
        """Verify CSRF token"""
        try:
            expected_token = self.generate_csrf_token(user_id)
            return token == expected_token
            
        except Exception as e:
            logger.error(f"Error verifying CSRF token: {e}")
            return False
    
    async def check_request_security(self, request: Request) -> bool:
        """Comprehensive security check for requests"""
        try:
            # Get client IP
            client_ip = request.client.host
            
            # Check IP access
            if not await self.check_ip_access(client_ip):
                await self.log_security_event("blocked_ip_access", {
                    "ip": client_ip,
                    "path": str(request.url)
                }, client_ip)
                return False
            
            # Check rate limiting
            if not await self.check_rate_limit(client_ip, "api"):
                await self.log_security_event("rate_limit_exceeded", {
                    "ip": client_ip,
                    "path": str(request.url)
                }, client_ip)
                return False
            
            # Check for suspicious headers
            suspicious_headers = ["x-forwarded-for", "x-real-ip", "x-originating-ip"]
            for header in suspicious_headers:
                if header in request.headers:
                    value = request.headers[header]
                    if not self.validate_input(value, "ip_address"):
                        await self.log_security_event("suspicious_header", {
                            "header": header,
                            "value": value,
                            "ip": client_ip
                        }, client_ip)
                        return False
            
            return True
            
        except Exception as e:
            logger.error(f"Error checking request security: {e}")
            return True  # Allow on error
    
    async def get_security_events(self, limit: int = 100) -> List[Dict]:
        """Get recent security events"""
        try:
            events = self.redis_client.lrange("security_events", 0, limit - 1)
            return [eval(event.decode()) for event in events]
            
        except Exception as e:
            logger.error(f"Error getting security events: {e}")
            return []

# Security middleware for FastAPI
class SecurityMiddleware:
    def __init__(self, security_policies: SecurityPolicies):
        self.security_policies = security_policies
    
    async def __call__(self, request: Request, call_next):
        # Check request security
        if not await self.security_policies.check_request_security(request):
            raise HTTPException(status_code=403, detail="Request blocked by security policy")
        
        # Process request
        response = await call_next(request)
        
        # Add security headers
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        
        return response

# Example usage
async def main():
    """Test security policies"""
    security = SecurityPolicies("redis://localhost:6379")
    
    # Load configuration
    await security.load_security_config()
    
    # Test input validation
    print("Testing input validation:")
    print(f"Valid username: {security.validate_input('testuser123', 'username')}")
    print(f"Invalid username: {security.validate_input('ab', 'username')}")
    print(f"Valid email: {security.validate_input('test@example.com', 'email')}")
    print(f"Invalid email: {security.validate_input('invalid-email', 'email')}")
    
    # Test SQL injection detection
    print("\nTesting SQL injection detection:")
    print(f"Safe input: {security.detect_sql_injection('SELECT * FROM users')}")
    print(f"SQL injection: {security.detect_sql_injection('SELECT * FROM users; DROP TABLE users;')}")
    
    # Test XSS detection
    print("\nTesting XSS detection:")
    print(f"Safe input: {security.detect_xss('Hello world')}")
    print(f"XSS attempt: {security.detect_xss('<script>alert(\'XSS\')</script>')}")
    
    # Test rate limiting
    print("\nTesting rate limiting:")
    for i in range(6):
        allowed = await security.check_rate_limit("127.0.0.1", "login")
        print(f"Request {i+1}: {allowed}")

if __name__ == "__main__":
    asyncio.run(main())
