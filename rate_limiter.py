"""
Rate limiting middleware for FastAPI to prevent abuse.
"""

import time
from collections import defaultdict, deque
from typing import Dict, Optional
from fastapi import Request, HTTPException, status
from starlette.middleware.base import BaseHTTPMiddleware

class RateLimiter:
    """Simple in-memory rate limiter."""
    
    def __init__(self, requests_per_minute: int = 60, requests_per_hour: int = 1000):
        """
        Initialize rate limiter.
        
        Args:
            requests_per_minute: Max requests per minute per IP
            requests_per_hour: Max requests per hour per IP
        """
        self.requests_per_minute = requests_per_minute
        self.requests_per_hour = requests_per_hour
        self.minute_windows: Dict[str, deque] = defaultdict(lambda: deque())
        self.hour_windows: Dict[str, deque] = defaultdict(lambda: deque())
        self.last_cleanup = time.time()
    
    def is_allowed(self, ip: str) -> bool:
        """
        Check if request from IP is allowed.
        
        Args:
            ip: Client IP address
            
        Returns:
            True if allowed, False if rate limited
        """
        now = time.time()
        
        # Cleanup old entries periodically (every 5 minutes)
        if now - self.last_cleanup > 300:
            self._cleanup(now)
            self.last_cleanup = now
        
        # Check minute limit
        minute_window = self.minute_windows[ip]
        minute_window.append(now)
        # Remove requests older than 1 minute
        while minute_window and minute_window[0] < now - 60:
            minute_window.popleft()
        
        if len(minute_window) > self.requests_per_minute:
            return False
        
        # Check hour limit
        hour_window = self.hour_windows[ip]
        hour_window.append(now)
        # Remove requests older than 1 hour
        while hour_window and hour_window[0] < now - 3600:
            hour_window.popleft()
        
        if len(hour_window) > self.requests_per_hour:
            return False
        
        return True
    
    def _cleanup(self, now: float):
        """Remove old entries from rate limit windows."""
        # Clean minute windows
        for ip in list(self.minute_windows.keys()):
            window = self.minute_windows[ip]
            while window and window[0] < now - 60:
                window.popleft()
            if not window:
                del self.minute_windows[ip]
        
        # Clean hour windows
        for ip in list(self.hour_windows.keys()):
            window = self.hour_windows[ip]
            while window and window[0] < now - 3600:
                window.popleft()
            if not window:
                del self.hour_windows[ip]

class RateLimitMiddleware(BaseHTTPMiddleware):
    """Middleware to apply rate limiting."""
    
    def __init__(self, app, rate_limiter: Optional[RateLimiter] = None):
        super().__init__(app)
        self.rate_limiter = rate_limiter or RateLimiter(requests_per_minute=120, requests_per_hour=2000)
        # Endpoints that should have stricter rate limits
        self.strict_endpoints = {
            "/api/editor/process-document": RateLimiter(requests_per_minute=50, requests_per_hour=500),
            "/api/editor/generate-stream": RateLimiter(requests_per_minute=60, requests_per_hour=600),
            "/api/generate": RateLimiter(requests_per_minute=20, requests_per_hour=200),
        }
    
    async def dispatch(self, request: Request, call_next):
        # Skip rate limiting for static files, health checks, debug, and frequent polling endpoints
        path = request.url.path
        if (path.startswith("/static/") or 
            path == "/api/health" or 
            path.startswith("/api/debug/") or
            path == "/robots.txt" or
            path.startswith("/api/editor/processing-status/")):
            # Processing status endpoint is polled frequently, skip rate limiting
            response = await call_next(request)
            return response
        
        # Get client IP
        client_ip = request.client.host if request.client else "unknown"
        
        # Check for forwarded IP (from proxy/load balancer)
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            client_ip = forwarded_for.split(",")[0].strip()
        
        # Check if endpoint has strict rate limiting
        limiter = self.strict_endpoints.get(path, self.rate_limiter)
        
        # For authenticated endpoints, use more lenient rate limiting
        # Check if request has authorization header
        has_auth = request.headers.get("Authorization") or request.headers.get("authorization")
        if has_auth and path.startswith("/api/"):
            # Authenticated users get 3x the rate limit
            if path not in self.strict_endpoints:
                # Use default limiter but with higher limits for authenticated users
                if not limiter.is_allowed(client_ip):
                    from fastapi.responses import JSONResponse
                    return JSONResponse(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        content={"detail": "Rate limit exceeded. Please try again later."}
                    )
            else:
                # For strict endpoints, still apply limits but be more lenient
                if not limiter.is_allowed(client_ip):
                    from fastapi.responses import JSONResponse
                    return JSONResponse(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        content={"detail": "Rate limit exceeded. Please try again later."}
                    )
        else:
            # Unauthenticated requests use normal rate limiting
            if not limiter.is_allowed(client_ip):
                from fastapi.responses import JSONResponse
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": "Rate limit exceeded. Please try again later."}
                )
        
        response = await call_next(request)
        return response
