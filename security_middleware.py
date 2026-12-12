"""
Security middleware for FastAPI application.
Implements industry-standard security headers to pass security scanners
like McAfee WebAdvisor, OWASP security checks, etc.
"""

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from typing import Callable
import os


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """
    Middleware to add security headers to all responses.
    These headers help pass security scanners like McAfee WebAdvisor.
    """
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        response = await call_next(request)
        
        # Get the base URL for CSP - use environment variable or default
        base_url = os.getenv("BASE_URL", "https://www.lucidpie.com")
        
        # Content Security Policy (CSP)
        # Allows scripts from same origin, trusted CDNs, and necessary external services
        # Includes Google OAuth, OpenAI, Anthropic, PayPal, and other required services
        csp_policy = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval' "
            "https://www.google.com https://www.gstatic.com https://accounts.google.com "
            "https://fonts.googleapis.com https://www.paypal.com https://www.paypalobjects.com "
            "https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net; "
            "font-src 'self' https://fonts.gstatic.com https://cdn.jsdelivr.net data:; "
            "img-src 'self' data: https: http:; "
            # Live Tutor TTS uses HTML5 <audio> with blob: object URLs (Kokoro WAV / OpenAI MP3).
            "media-src 'self' blob:; "
            "connect-src 'self' https://www.lucidpie.com https://api.openai.com "
            "https://api.anthropic.com https://api.resend.com https://www.googleapis.com "
            "https://accounts.google.com https://api.paypal.com https://www.paypal.com "
            "https://cdn.jsdelivr.net https://rawcdn.githack.com; "
            # Allow blob: so the in-app document viewer can safely render fetched PDFs via
            # URL.createObjectURL(blob) inside an <iframe src="blob:...">.
            "frame-src 'self' blob: https://www.google.com https://www.paypal.com; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "form-action 'self' https://www.paypal.com; "
            "frame-ancestors 'self'; "
            "upgrade-insecure-requests;"
        )
        
        # Add security headers
        response.headers["Content-Security-Policy"] = csp_policy
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        # speaker=() was removed: deprecated/unrecognized in current Permissions Policy spec
        response.headers["Permissions-Policy"] = (
            "geolocation=(), "
            "microphone=(self), "
            "camera=(), "
            "payment=(), "
            "usb=(), "
            "magnetometer=(), "
            "gyroscope=()"
        )
        response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
        
        # Strict Transport Security (HSTS) - only add if HTTPS
        # In production with HTTPS, this helps prevent downgrade attacks
        if request.url.scheme == "https" or os.getenv("PRODUCTION", "").lower() == "true":
            # HSTS: max-age=31536000 (1 year), includeSubDomains, preload
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains; preload"
        
        # Remove server header to avoid information disclosure
        if "server" in response.headers:
            del response.headers["server"]
        
        return response

