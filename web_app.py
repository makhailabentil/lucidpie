"""
FastAPI web application for LucidPie.
Provides REST API and serves frontend for generating cheatsheets.
"""

import os
import re
import shutil
import tempfile
import uuid
import asyncio
import json
import zipfile
import concurrent.futures
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any
from collections import defaultdict
import uvicorn

from fastapi import FastAPI, File, UploadFile, Form, HTTPException, Query, Depends, Header, Request
from fastapi.requests import Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from lucidpie.security_middleware import SecurityHeadersMiddleware
from lucidpie.rate_limiter import RateLimitMiddleware
from lucidpie.background_tasks import get_task_queue

from lucidpie.api import CheatsheetGenerator
from lucidpie.config import GeneratorConfig
from lucidpie import auth
# Import functions from auth module
create_user = auth.create_user
authenticate_user = auth.authenticate_user
verify_token = auth.verify_token
get_user_credits = auth.get_user_credits
use_credit = auth.use_credit
add_credits = auth.add_credits
create_token = auth.create_token
find_user_by_oauth = auth.find_user_by_oauth
find_user_by_email = auth.find_user_by_email
generate_reset_token = auth.generate_reset_token
validate_reset_token = auth.validate_reset_token
mark_reset_token_used = auth.mark_reset_token_used
update_user_password = auth.update_user_password
get_user_subscription_tier = auth.get_user_subscription_tier
has_feature_access = auth.has_feature_access
from lucidpie.database import create_generation, get_user_generations, get_generation_by_session_id, update_generation
from lucidpie.payments import get_pricing_plans, create_paypal_order, process_payment
# Import academic_resources_service - try multiple methods for compatibility
# If import fails, create a dummy class so the app can still start
AcademicResourcesService = None
try:
    # First try: relative import (should work when inside package)
    from .academic_resources_service import AcademicResourcesService
except ImportError:
    try:
        # Second try: direct import from package
        from lucidpie.academic_resources_service import AcademicResourcesService
    except ImportError:
        try:
            # Third try: import directly from file path
            import importlib.util
            import sys
            from pathlib import Path
            current_dir = Path(__file__).parent
            file_path = current_dir / 'academic_resources_service.py'
            if file_path.exists():
                spec = importlib.util.spec_from_file_location("academic_resources_service", file_path)
                academic_resources_service = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(academic_resources_service)
                AcademicResourcesService = academic_resources_service.AcademicResourcesService
            else:
                print(f"⚠ Warning: academic_resources_service.py not found at {file_path}. Academic resources feature will be disabled.")
        except Exception as e:
            # If all else fails, log warning but don't crash
            print(f"⚠ Warning: Could not import AcademicResourcesService: {e}. Academic resources feature will be disabled.")
            AcademicResourcesService = None
from lucidpie.production_config import (
    PRODUCTION, HOST, PORT, MAX_UPLOAD_SIZE,
    UPLOAD_DIR, OUTPUT_DIR, ALLOWED_ORIGINS,
    CLEANUP_INTERVAL, FILE_RETENTION, TESSERACT_CMD,
    ADMIN_EMAILS
)
from lucidpie.database import DB_DIR  # Import DB_DIR to calculate relative paths
from lucidpie.data_export import (
    anonymize_generations, export_to_csv, get_upload_statistics,
    export_all_data
)

# In-memory tutor lecture sessions (per-process)
tutor_sessions: Dict[str, Dict[str, Any]] = {}
# No persistence; lightweight for prototype / single-instance usage


class LoginRequest(BaseModel):
    email: str
    password: str


class SignupRequest(BaseModel):
    name: str
    email: str
    password: str


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str

# Set Tesseract path if provided (for Docker/containerized deployments)
if TESSERACT_CMD:
    try:
        import pytesseract
        pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD
    except ImportError:
        pass

# Create FastAPI app
app = FastAPI(
    title="LucidPie API",
    description="Generate LaTeX cheatsheets from various file formats",
    version="1.0.0"
)

# Security headers middleware - must be added first to apply to all responses
app.add_middleware(SecurityHeadersMiddleware)

# Rate limiting middleware - prevent abuse
app.add_middleware(RateLimitMiddleware)

# CORS middleware for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Create directories with error handling
try:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"✓ Created directories: UPLOAD_DIR={UPLOAD_DIR}, OUTPUT_DIR={OUTPUT_DIR}")
except Exception as e:
    print(f"⚠ Warning: Could not create directories: {e}")
    # Try to continue anyway - directories might already exist

# Initialize background task queue on startup
@app.on_event("startup")
async def startup_event():
    """Initialize background services on startup."""
    task_queue = get_task_queue()
    print(f"✓ Background task queue initialized (max concurrent: {task_queue.max_concurrent})")

# Security
security = HTTPBearer(auto_error=False)

# Load and cache HTML files at module import time
_html_cache = {}
_static_dir = Path(__file__).parent / "static"

def _load_html_file(filename: str) -> str:
    """Load HTML file from static directory."""
    html_path = _static_dir / filename
    if html_path.exists():
        try:
            return html_path.read_text(encoding="utf-8")
        except Exception as e:
            print(f"✗ Error reading {filename}: {e}")
            return f"<html><body><h1>Error loading {filename}</h1></body></html>"
    return f"<html><body><h1>File {filename} not found</h1></body></html>"

# Pre-load all HTML files
_html_cache["index"] = _load_html_file("index.html")
_html_cache["login"] = _load_html_file("login.html")
_html_cache["signup"] = _load_html_file("signup.html")
_html_cache["pricing"] = _load_html_file("pricing.html")
_html_cache["dashboard"] = _load_html_file("dashboard.html")
_html_cache["about"] = _load_html_file("about.html")
_html_cache["generate"] = _load_html_file("generate.html")
print(f"✓ Loaded {len(_html_cache)} HTML files")

# Authentication dependency
async def get_current_user(credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)):
    """Get current user from JWT token."""
    if not credentials:
        raise HTTPException(status_code=401, detail="Not authenticated")
    
    payload = verify_token(credentials.credentials)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    return payload


# Admin authentication dependency
async def verify_admin(authorization: Optional[str] = Header(None)):
    """Verify that the authenticated user is an admin."""
    try:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Authentication required")
        
        token = authorization.replace("Bearer ", "")
        payload = verify_token(token)
        if not payload:
            raise HTTPException(status_code=401, detail="Invalid or expired token")
        
        email = payload.get("email", "").lower()
        
        # Check if user is admin
        if not ADMIN_EMAILS:
            print(f"[Admin] ADMIN_EMAILS is empty or not set. Configured admins: {ADMIN_EMAILS}")
            raise HTTPException(
                status_code=403,
                detail="Admin access required. ADMIN_EMAILS environment variable not configured."
            )
        
        if email not in ADMIN_EMAILS:
            print(f"[Admin] Access denied for {email}. Configured admins: {ADMIN_EMAILS}")
            raise HTTPException(
                status_code=403,
                detail="Admin access required. This endpoint is restricted to administrators."
            )
        
        print(f"[Admin] Access granted for {email}")
        return payload
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"[Admin] Error in verify_admin: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Admin verification error: {str(e)}")

# Serve static files (CSS, JS) - mount after routes to avoid conflicts
# Note: Static files are served via FastAPI's StaticFiles

# HTML Routes
@app.get("/robots.txt")
async def robots_txt():
    """Serve robots.txt for search engine crawlers."""
    robots_content = """User-agent: *
Allow: /
Allow: /generate
Allow: /about
Allow: /pricing
Disallow: /api/
Disallow: /dashboard
Disallow: /login
Disallow: /signup

Sitemap: https://lucidpie.com/sitemap.xml
"""
    return Response(content=robots_content, media_type="text/plain")


@app.get("/sitemap.xml")
async def sitemap_xml():
    """Generate and serve sitemap.xml for SEO."""
    from datetime import datetime
    current_date = datetime.now().strftime("%Y-%m-%d")
    
    sitemap = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
        xsi:schemaLocation="http://www.sitemaps.org/schemas/sitemap/0.9
        http://www.sitemaps.org/schemas/sitemap/0.9/sitemap.xsd">
    <url>
        <loc>https://lucidpie.com/</loc>
        <lastmod>{current_date}</lastmod>
        <changefreq>weekly</changefreq>
        <priority>1.0</priority>
    </url>
    <url>
        <loc>https://lucidpie.com/generate</loc>
        <lastmod>{current_date}</lastmod>
        <changefreq>weekly</changefreq>
        <priority>0.9</priority>
    </url>
    <url>
        <loc>https://lucidpie.com/about</loc>
        <lastmod>{current_date}</lastmod>
        <changefreq>monthly</changefreq>
        <priority>0.8</priority>
    </url>
    <url>
        <loc>https://lucidpie.com/pricing</loc>
        <lastmod>{current_date}</lastmod>
        <changefreq>monthly</changefreq>
        <priority>0.8</priority>
    </url>
</urlset>"""
    return Response(content=sitemap, media_type="application/xml")
    robots_content = """User-agent: *
Allow: /
Disallow: /api/
Disallow: /admin/
Sitemap: https://www.lucidpie.com/sitemap.xml
"""
    return Response(
        content=robots_content,
        media_type="text/plain",
        headers={
            "Cache-Control": "public, max-age=86400"  # Cache for 1 day
        }
    )

@app.get("/")
async def read_root():
    """Serve the main page."""
    # ALWAYS read file directly - never use cache (for live updates in Docker)
    html_path = _static_dir / "index.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: index.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/login")
async def login_page():
    """Serve the login page."""
    # ALWAYS read file directly - never use cache
    html_path = _static_dir / "login.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: login.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/signup")
async def signup_page():
    """Serve the signup page."""
    # ALWAYS read file directly - never use cache
    html_path = _static_dir / "signup.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: signup.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/pricing")
async def pricing_page():
    """Serve the pricing page."""
    # ALWAYS read file directly - never use cache (so Docker mount changes are visible)
    html_path = _static_dir / "pricing.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: pricing.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/about")
async def about_page():
    """Serve the about page."""
    # ALWAYS read file directly - never use cache (for live updates in Docker)
    html_path = _static_dir / "about.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: about.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/privacy")
async def privacy_page():
    """Serve the privacy policy page."""
    # ALWAYS read file directly - never use cache
    html_path = _static_dir / "privacy.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: privacy.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/terms")
async def terms_page():
    """Serve the terms of service page."""
    # ALWAYS read file directly - never use cache
    html_path = _static_dir / "terms.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: terms.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/lucidnotes")
async def lucidnotes_page():
    """Serve the LucidNotes page (main study UI, formerly tutor page)."""
    html_path = _static_dir / "tutor.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: tutor.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )


@app.get("/generate")
async def generate_page():
    """
    Legacy route for LucidNotes.
    Keep for backwards compatibility but redirect to /lucidnotes so there is a single canonical entrypoint.
    """
    return RedirectResponse(url="/lucidnotes", status_code=307)

@app.get("/draft")
async def draft_page():
    """Serve the draft page."""
    # ALWAYS read file directly - never use cache
    html_path = _static_dir / "draft.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: draft.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/dashboard")
async def dashboard_page():
    """Serve the dashboard page."""
    return HTMLResponse(
        content=_html_cache.get("dashboard", "<html><body><h1>Error</h1></body></html>"),
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"}
    )

@app.get("/forgot-password")
async def forgot_password_page():
    """Serve the forgot password page."""
    html_path = _static_dir / "forgot-password.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: forgot-password.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/reset-password")
async def reset_password_page():
    """Serve the reset password page."""
    html_path = _static_dir / "reset-password.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: reset-password.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )


@app.get("/verify-email")
async def verify_email_page():
    """Serve the email verification page."""
    html_path = _static_dir / "verify-email.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: verify-email.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )


@app.post("/api/generate")
async def generate_cheatsheet(
    files: List[UploadFile] = File(None),  # Optional - can be empty for books-only
    title: str = Form("Cheatsheet"),
    max_pages: int = Form(1),
    optimal_pages: str = Form("false"),
    selected_books: Optional[str] = Form(None),  # JSON string of selected book IDs
    authorization: Optional[str] = Header(None)
):
    """
    Generate cheatsheet from uploaded files.
    Requires authentication and credits.
    
    Args:
        files: List of uploaded files
        title: Document title
        max_pages: Maximum number of pages
        optimal_pages: If "true", generate comprehensive coverage of all topics
        authorization: Bearer token for authentication
    
    Returns:
        JSON with session_id for downloading
    """
    # Check authentication
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required. Please login or sign up.")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token. Please login again.")
    
    user_id = payload["user_id"]
    
    # Check if user has access to academic resources feature (legal OER sources)
    has_academic_resources = has_feature_access(user_id, "academic_resources_access")
    
    # Parse selected books if provided (only for users with academic resources access)
    selected_book_ids = []
    if selected_books and has_academic_resources:
        try:
            selected_book_ids = json.loads(selected_books)
        except:
            selected_book_ids = []
    
    # Check and use credit
    if not use_credit(user_id):
        raise HTTPException(
            status_code=402, 
            detail="Insufficient credits. Please purchase more credits to generate cheatsheets."
        )
    
    # Handle optimal pages option - calculate based on content, not hardcoded 50
    is_optimal = optimal_pages.lower() == "true"
    
    # DEBUG: Log received values
    print(f"[DEBUG] Received request:")
    print(f"  - max_pages from form: {max_pages}")
    print(f"  - optimal_pages: {optimal_pages}")
    print(f"  - is_optimal: {is_optimal}")
    
    # Validate that user has either files or books (or both)
    has_files = files and len(files) > 0
    has_books = selected_book_ids and len(selected_book_ids) > 0
    
    if not has_files and not has_books:
        raise HTTPException(
            status_code=400, 
            detail="Please upload files OR select books (or both) to generate a cheatsheet."
        )
    
    # Supported file extensions
    SUPPORTED_EXTENSIONS = {
        '.pdf', '.docx', '.pptx', '.txt', '.md', '.markdown',
        '.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.tif'
    }
    
    # Validate file types and sizes (only if files are provided)
    total_size = 0
    invalid_files = []
    for file in (files or []):
        # Check file extension
        file_ext = Path(file.filename).suffix.lower()
        if file_ext not in SUPPORTED_EXTENSIONS:
            invalid_files.append(f"{file.filename} (unsupported type: {file_ext})")
            continue
        
        # Check file size
        file.file.seek(0, 2)  # Seek to end
        size = file.file.tell()
        file.file.seek(0)  # Reset
        total_size += size
        if size > MAX_UPLOAD_SIZE:
            raise HTTPException(
                status_code=400,
                detail=f"File {file.filename} exceeds maximum size of {MAX_UPLOAD_SIZE / 1024 / 1024:.1f}MB"
            )
    
    if invalid_files:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file types detected. Please upload only: PDF, DOCX, PPTX, Images, Text, or Markdown files.\n\nInvalid files:\n" + "\n".join(invalid_files)
        )
    
    # Create unique session ID
    session_id = str(uuid.uuid4())
    session_dir = UPLOAD_DIR / session_id
    session_dir.mkdir(exist_ok=True)
    
    try:
        # Save uploaded files and collect metadata
        saved_files = []
        file_metadata = []  # Detailed metadata for analytics/data sales
        print(f"Processing {len(files)} files for session {session_id}")
        
        for i, file in enumerate(files):
            file_path = session_dir / file.filename
            file_size = 0
            
            # Save file and get size
            with open(file_path, "wb") as f:
                shutil.copyfileobj(file.file, f)
            # Get file size after writing
            file_size = file_path.stat().st_size
            
            # Store relative path from data directory for portability
            relative_path = None
            try:
                relative_path = file_path.relative_to(DB_DIR)
                saved_files.append(str(relative_path))
            except ValueError:
                # If not relative to DB_DIR, store full path as fallback
                saved_files.append(str(file_path))
            
            # Collect detailed metadata for analytics
            file_ext = Path(file.filename).suffix.lower() if file.filename else ""
            file_metadata.append({
                "filename": file.filename,
                "file_path": str(relative_path) if relative_path else str(file_path),
                "file_size": file_size,  # Size in bytes
                "file_type": file_ext,  # .pdf, .docx, .png, etc.
                "content_type": file.content_type if hasattr(file, 'content_type') else None,
                "uploaded_at": datetime.utcnow().isoformat()
            })
            
            if (i + 1) % 10 == 0:
                print(f"Saved {i + 1}/{len(files)} files...")
        
        print(f"All files saved. Starting generation with parallel processing...")
        
        # Create generator config with defaults (no TOC by default)
        config = GeneratorConfig(
            max_pages=max_pages,
            target_chars_per_page=3000,
            paper_size="a4paper",
            font_size=11,
            title=title,
            author="",
            include_toc=False  # No table of contents by default
        )
        
        # Generate cheatsheet (LaTeX)
        generator = CheatsheetGenerator(config)
        output_file = OUTPUT_DIR / f"{session_id}.tex"
        
        try:
            # Convert relative paths to absolute paths for parsing
            # saved_files contains relative paths from DB_DIR (e.g., "uploads/{session_id}/file.pdf")
            absolute_file_paths = []
            for file_path in saved_files:
                if Path(file_path).is_absolute():
                    absolute_file_paths.append(file_path)
                else:
                    # Convert relative path to absolute path
                    absolute_path = DB_DIR / file_path
                    if absolute_path.exists():
                        absolute_file_paths.append(str(absolute_path))
                    else:
                        # Fallback: try original path
                        absolute_file_paths.append(file_path)
                        print(f"⚠ Warning: File not found at {absolute_path}, trying original path: {file_path}")
            
            print(f"Generating cheatsheet from {len(absolute_file_paths)} files...")
            print(f"Files to process: {[Path(f).name for f in absolute_file_paths]}")
            
            # For optimal pages, calculate based on content size
            actual_max_pages = max_pages
            parsed_content = None
            
            print(f"[DEBUG] Mode: {'OPTIMAL' if is_optimal else 'MANUAL'}")
            print(f"[DEBUG] Initial max_pages: {max_pages}")
            
            if is_optimal:
                # Parse files first to estimate content
                print("Calculating optimal page count...")
                parsed_content = generator.parse_files(absolute_file_paths)
                total_chars = sum(len(c.get('text', '')) for c in parsed_content)
                # ~2500 chars per page in two-column layout, max 10 pages
                estimated_pages = max(1, min(10, (total_chars // 2500) + 1))
                actual_max_pages = estimated_pages
                print(f"Content size: {total_chars} chars -> Optimal pages: {actual_max_pages}")
            else:
                print(f"[DEBUG] MANUAL MODE - Using exact page count: {max_pages}")
            
            print(f"[DEBUG] FINAL actual_max_pages being sent to generator: {actual_max_pages}")
            
            # Pass pre-parsed content to avoid double parsing
            # Note: selected_books parameter removed since book search feature was removed
            generator.generate_from_files(
                absolute_file_paths,  # Use absolute paths for parsing
                str(output_file),
                title=title,
                max_pages=actual_max_pages,
                parsed_contents=parsed_content  # None if not optimal, pre-parsed if optimal
            )
            print(f"Generation complete: {output_file}")
            
            # Verify the output file has content
            if output_file.exists():
                with open(output_file, 'r', encoding='utf-8') as f:
                    content = f.read()
                    if 'No content available' in content or len(content) < 500:
                        print(f"Warning: Generated LaTeX file seems empty or minimal")
                        print(f"File size: {len(content)} bytes")
        except ValueError as e:
            # Re-raise ValueError as 400 (user error)
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            # Clean up on error
            import traceback
            error_msg = f"Error processing files: {str(e)}"
            print(f"Generation error: {error_msg}")
            print(traceback.format_exc())
            raise HTTPException(
                status_code=500,
                detail=error_msg
            )
        
        # Read LaTeX content to store in database
        latex_content = None
        if output_file.exists():
            try:
                with open(output_file, 'r', encoding='utf-8') as f:
                    latex_content = f.read()
            except Exception as e:
                print(f"[SAVE] Warning: Could not read LaTeX content: {str(e)}")
        
        # Save generation history
        try:
            print(f"[SAVE] Attempting to save generation history for user {user_id}")
            print(f"[SAVE] Title: {title}, Files: {saved_files}, Pages: {actual_max_pages}, Session: {session_id}")
            # Store file paths (already relative to DB_DIR from above) and metadata
            generation_record = create_generation(
                user_id=user_id,
                title=title,
                files=saved_files if saved_files else [],  # Already relative paths
                max_pages=actual_max_pages,
                output_file=str(output_file),
                session_id=session_id,
                is_optimal=is_optimal,
                selected_books=selected_book_ids if selected_book_ids else None,
                latex_content=latex_content,  # Store LaTeX content for regeneration
                file_metadata=file_metadata  # Detailed upload metadata for analytics
            )
            print(f"[SAVE] ✓ Generation history saved successfully for user {user_id}")
            print(f"[SAVE] Generation ID: {generation_record.get('generation_id', 'N/A')}")
        except Exception as e:
            print(f"[SAVE] ✗ ERROR: Could not save generation history: {str(e)}")
            import traceback
            traceback.print_exc()
        
        # Send cheatsheet complete email
        try:
            from lucidpie.email_service import send_cheatsheet_complete_email
            from lucidpie.auth import find_user_by_email
            user_email = payload.get("email", "")
            user = find_user_by_email(user_email)
            if user:
                send_cheatsheet_complete_email(
                    user_email,
                    user.get("name", "User"),
                    title,
                    session_id,
                    actual_max_pages
                )
        except Exception as e:
            print(f"[Generate] Warning: Could not send completion email: {str(e)}")
        
        # Check if credits are low and send warning
        try:
            remaining_credits = get_user_credits(user_id)
            if remaining_credits <= 2 and remaining_credits > 0:
                from lucidpie.email_service import send_credit_low_warning_email
                from lucidpie.auth import find_user_by_email
                user_email = payload.get("email", "")
                user = find_user_by_email(user_email)
                if user:
                    send_credit_low_warning_email(user_email, user.get("name", "User"), remaining_credits)
        except Exception as e:
            print(f"[Generate] Warning: Could not check/send credit warning: {str(e)}")
        
        # Return session ID for downloading
        return JSONResponse({
            "session_id": session_id,
            "title": title,
            "status": "success"
        })
    
    except ValueError as e:
        # User-friendly error messages (e.g., missing tesseract)
        raise HTTPException(status_code=400, detail=str(e))
    except ImportError as e:
        # Missing dependencies
        raise HTTPException(status_code=500, detail=f"Missing dependency: {str(e)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating cheatsheet: {str(e)}")
    
    finally:
        # Cleanup uploaded files after a delay (or use background task)
        # For now, we'll keep them for debugging
        pass


async def compile_latex_to_pdf(tex_file: Path) -> Optional[Path]:
    """Compile LaTeX file to PDF using pdflatex."""
    import subprocess
    import shutil
    
    # Check if pdflatex is available
    if not shutil.which('pdflatex'):
        print("pdflatex not found in PATH")
        return None
    
    # Ensure tex_file is an absolute path
    tex_file = tex_file.resolve()
    pdf_file = tex_file.with_suffix('.pdf')
    output_dir = tex_file.parent
    
    # Ensure output directory exists
    output_dir.mkdir(parents=True, exist_ok=True)
    
    try:
        # Run pdflatex twice (first pass for references, second for final output)
        # Use absolute path for tex_file and run from output directory
        for run in [1, 2]:
            result = subprocess.run(
                [
                    'pdflatex',
                    '-interaction=nonstopmode',
                    '-output-directory', str(output_dir),
                    str(tex_file)  # Use absolute path
                ],
                capture_output=True,
                text=True,
                timeout=60,
                cwd=str(output_dir)  # Run from output directory
            )
            
            if result.returncode != 0:
                error_msg = result.stderr or result.stdout
                # Limit error message length to avoid log spam
                error_preview = error_msg[:1000] if error_msg else "Unknown error"
                print(f"PDF compilation warning (run {run}): {error_preview}")
                # Still try second run even if first fails - LaTeX often has warnings but still produces PDF
        
        # Check if PDF was created (even if pdflatex returned non-zero, PDF might still be valid)
        if pdf_file.exists() and pdf_file.stat().st_size > 0:
            print(f"✓ PDF compiled successfully: {pdf_file.name} ({pdf_file.stat().st_size} bytes)")
            return pdf_file
        else:
            # PDF not created - check for common issues
            print(f"✗ PDF file not created or is empty at {pdf_file}")
            # Check if there are LaTeX error files
            log_file = tex_file.with_suffix('.log')
            if log_file.exists():
                with open(log_file, 'r', encoding='utf-8', errors='ignore') as f:
                    log_content = f.read()
                    # Look for critical errors
                    if 'Fatal' in log_content or 'Error' in log_content:
                        error_lines = [line for line in log_content.split('\n') if 'Error' in line or 'Fatal' in line][:5]
                        print(f"LaTeX errors found: {error_lines}")
            # Print more debug info
            if pdf_file.exists():
                print(f"  File exists but size is {pdf_file.stat().st_size} bytes")
            else:
                print(f"  File does not exist at {pdf_file}")
            return None
    
    except FileNotFoundError:
        print("pdflatex not found. Please install a LaTeX distribution.")
        return None
    except subprocess.TimeoutExpired:
        print("PDF compilation timed out.")
        return None
    except Exception as e:
        print(f"Error compiling PDF: {str(e)}")
        import traceback
        print(traceback.format_exc())
        return None


def generate_docx_from_tex(tex_file: Path, output_file: Path, title: str) -> Path:
    """Generate DOCX file from LaTeX content."""
    try:
        from docx import Document
        from docx.shared import Pt
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        import re
        
        # Read LaTeX file
        with open(tex_file, 'r', encoding='utf-8') as f:
            latex_content = f.read()
        
        # Create DOCX document
        doc = Document()
        
        # Add title
        title_para = doc.add_heading(title, 0)
        title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        
        # Remove LaTeX commands and extract content
        # Remove document class, packages, begin/end document
        content = re.sub(r'\\documentclass.*?\{.*?\}', '', latex_content)
        content = re.sub(r'\\usepackage.*?\{.*?\}', '', content)
        content = re.sub(r'\\begin\{document\}', '', content)
        content = re.sub(r'\\end\{document\}', '', content)
        content = re.sub(r'\\maketitle', '', content)
        
        # Remove LaTeX sectioning commands but keep text
        content = re.sub(r'\\section\*?\{(.*?)\}', r'\n\n\1\n', content)
        content = re.sub(r'\\subsection\*?\{(.*?)\}', r'\n\n\1\n', content)
        content = re.sub(r'\\subsubsection\*?\{(.*?)\}', r'\n\n\1\n', content)
        
        # Remove other LaTeX commands
        content = re.sub(r'\\textbf\{(.*?)\}', r'\1', content)
        content = re.sub(r'\\textit\{(.*?)\}', r'\1', content)
        content = re.sub(r'\\texttt\{(.*?)\}', r'\1', content)
        content = re.sub(r'\\emph\{(.*?)\}', r'\1', content)
        content = re.sub(r'\\url\{(.*?)\}', r'\1', content)
        content = re.sub(r'\\href\{(.*?)\}\{(.*?)\}', r'\2 (\1)', content)
        
        # Remove itemize/enumerate environments but keep items
        content = re.sub(r'\\begin\{itemize\}', '', content)
        content = re.sub(r'\\end\{itemize\}', '', content)
        content = re.sub(r'\\begin\{enumerate\}', '', content)
        content = re.sub(r'\\end\{enumerate\}', '', content)
        content = re.sub(r'\\item\s+', '• ', content)
        
        # Remove math mode (simplified)
        content = re.sub(r'\$.*?\$', '[math]', content)
        content = re.sub(r'\\\[.*?\\\]', '[math]', content)
        
        # Remove remaining LaTeX commands
        content = re.sub(r'\\[a-zA-Z]+\*?(\[.*?\])?(\{.*?\})*', '', content)
        content = re.sub(r'\{|\}', '', content)
        
        # Split into paragraphs
        paragraphs = [p.strip() for p in content.split('\n\n') if p.strip()]
        
        for para in paragraphs:
            if not para:
                continue
            
            # Check if it's a heading (all caps or starts with #)
            lines = para.split('\n')
            if len(lines) == 1 and (lines[0].isupper() or len(lines[0]) < 50):
                doc.add_heading(lines[0], level=2)
            else:
                # Regular paragraph
                p = doc.add_paragraph()
                # Handle bullet points
                if para.startswith('•'):
                    p.style = 'List Bullet'
                    para = para[1:].strip()
                
                # Split by newlines to handle line breaks
                for line in para.split('\n'):
                    if line.strip():
                        run = p.add_run(line.strip() + ' ')
                        run.font.size = Pt(11)
        
        # Save document
        doc.save(output_file)
        return output_file
    
    except ImportError:
        raise HTTPException(
            status_code=500,
            detail="python-docx is required for DOCX generation. Please install it."
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error generating DOCX: {str(e)}"
        )


@app.get("/api/download/{session_id}")
async def download_cheatsheet(
    session_id: str, 
    format: str = Query("tex", regex="^(tex|pdf|docx)$"),
    authorization: Optional[str] = Header(None)
):
    """
    Download cheatsheet in specified format.
    
    Args:
        session_id: Session ID from generation
        format: Output format (tex, pdf, or docx)
        authorization: Bearer token for authentication
    
    Returns:
        File download
    """
    # Verify authentication
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    email = payload["email"]
    
    # Get user from database to ensure we use the correct user_id
    user = find_user_by_email(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    # Get generation record to verify ownership and get LaTeX content
    generation = get_generation_by_session_id(db_user_id, session_id)
    
    if not generation:
        raise HTTPException(status_code=404, detail="Cheatsheet not found. Please generate it first.")
    
    # Verify ownership
    if generation.get("user_id") != db_user_id:
        raise HTTPException(status_code=403, detail="You don't have permission to download this cheatsheet.")
    
    title = generation.get("title", "Cheatsheet")
    latex_content = generation.get("latex_content")
    
    tex_file = OUTPUT_DIR / f"{session_id}.tex"
    
    # If file doesn't exist but we have LaTeX content, regenerate it
    if not tex_file.exists() and latex_content:
        print(f"[DOWNLOAD] File not found, regenerating from stored LaTeX content for session {session_id}")
        try:
            tex_file.parent.mkdir(parents=True, exist_ok=True)
            with open(tex_file, 'w', encoding='utf-8') as f:
                f.write(latex_content)
            print(f"[DOWNLOAD] ✓ Regenerated LaTeX file from database")
        except Exception as e:
            print(f"[DOWNLOAD] ✗ Error regenerating file: {str(e)}")
            raise HTTPException(
                status_code=500,
                detail="Could not regenerate cheatsheet. Please try generating it again."
            )
    elif not tex_file.exists():
        raise HTTPException(
            status_code=404, 
            detail="Cheatsheet file not found and cannot be regenerated. Please generate it again."
        )
    
    # Extract title from LaTeX if not already set
    if not title or title == "Cheatsheet":
        try:
            with open(tex_file, 'r', encoding='utf-8') as f:
                content = f.read()
                title_match = re.search(r'\\title\{(.*?)\}', content)
                if title_match:
                    title = title_match.group(1)
        except:
            pass
    
    title_safe = title.replace(' ', '_')
    
    if format == "tex":
        return FileResponse(
            tex_file,
            media_type="application/x-tex",
            filename=f"{title_safe}.tex"
        )
    
    elif format == "pdf":
        try:
            pdf_file = await compile_latex_to_pdf(tex_file)
            if pdf_file and pdf_file.exists():
                return FileResponse(
                    pdf_file,
                    media_type="application/pdf",
                    filename=f"{title_safe}.pdf"
                )
            else:
                # Fallback: return LaTeX file with error message
                raise HTTPException(
                    status_code=500,
                    detail="PDF compilation failed. LaTeX distribution (pdflatex) may not be installed or there was a compilation error. Please try downloading the LaTeX (.tex) file instead and compile it locally."
                )
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"PDF compilation error: {str(e)}. Please try downloading the LaTeX (.tex) file instead."
            )
    
    elif format == "docx":
        docx_file = OUTPUT_DIR / f"{session_id}.docx"
        generate_docx_from_tex(tex_file, docx_file, title)
        return FileResponse(
            docx_file,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename=f"{title_safe}.docx"
        )
    
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported format: {format}. Use tex, pdf, or docx.")


@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "version": "1.0.0"}


@app.get("/api/formats")
async def get_supported_formats():
    """Get list of supported file formats."""
    return {
        "formats": [
            {"ext": ".pdf", "name": "PDF", "description": "Portable Document Format"},
            {"ext": ".docx", "name": "Word Document", "description": "Microsoft Word"},
            {"ext": ".pptx", "name": "PowerPoint", "description": "Microsoft PowerPoint"},
            {"ext": ".png", "name": "PNG Image", "description": "Image (OCR required)"},
            {"ext": ".jpg", "name": "JPEG Image", "description": "Image (OCR required)"},
            {"ext": ".jpeg", "name": "JPEG Image", "description": "Image (OCR required)"},
            {"ext": ".txt", "name": "Text File", "description": "Plain text"},
            {"ext": ".md", "name": "Markdown", "description": "Markdown format"},
        ]
    }


# Authentication endpoints
@app.post("/api/auth/login")
async def api_login(request: LoginRequest, http_request: Request):
    """Login endpoint."""
    try:
        # Normalize email (lowercase)
        email = request.email.lower().strip()
        
        user = authenticate_user(email, request.password)
        if not user:
            # Check if user exists to provide better error message
            from lucidpie.auth import find_user_by_email
            existing_user = find_user_by_email(email)
            if existing_user:
                if existing_user.get("auth_method") == "oauth":
                    raise HTTPException(status_code=401, detail="This account uses OAuth login. Please use Google or Facebook to sign in.")
                else:
                    raise HTTPException(status_code=401, detail="Invalid email or password")
            else:
                raise HTTPException(status_code=401, detail="Invalid email or password")
        
        token = create_token(user["user_id"], user["email"])
        
        # Send login notification email
        try:
            from lucidpie.email_service import send_login_notification_email
            from datetime import datetime
            login_time = user.get("last_login", datetime.utcnow().isoformat())
            # Try to get IP address from request if available
            ip_address = None
            try:
                # Try to get IP from various headers (for proxy/load balancer scenarios)
                forwarded_for = http_request.headers.get("X-Forwarded-For")
                real_ip = http_request.headers.get("X-Real-IP")
                if forwarded_for:
                    ip_address = forwarded_for.split(',')[0].strip()
                elif real_ip:
                    ip_address = real_ip
                elif http_request.client:
                    ip_address = http_request.client.host
            except:
                pass
            send_login_notification_email(
                user["email"],
                user.get("name", "User"),
                login_time,
                ip_address
            )
        except Exception as e:
            print(f"[Login] Warning: Could not send login notification email: {str(e)}")
        
        return JSONResponse({
            "token": token,
            "user": {
                "user_id": user["user_id"],
                "email": user["email"],
                "name": user.get("name", ""),
                "credits": get_user_credits(user["user_id"]),
                "email_verified": user.get("email_verified", False)
            }
        })
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Login error: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Login error: {str(e)}")


@app.post("/api/auth/refresh")
async def refresh_token(authorization: Optional[str] = Header(None)):
    """Refresh user token to extend expiration."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    # Create a new token with extended expiration
    user_id = payload["user_id"]
    email = payload["email"]
    new_token = create_token(user_id, email)
    
    return JSONResponse({"token": new_token})


@app.post("/api/auth/signup")
async def api_signup(request: SignupRequest):
    """Signup endpoint."""
    try:
        # Normalize email (lowercase)
        email = request.email.lower().strip()
        name = request.name.strip()
        
        print(f"[Signup] Attempting to create user: {email}")
        user = create_user(email, request.password, name)
        print(f"[Signup] User created successfully: {user.get('user_id')}")
        
        # Send welcome email
        try:
            from lucidpie.email_service import send_welcome_email
            send_welcome_email(user["email"], user.get("name", "User"))
        except Exception as e:
            print(f"[Signup] Warning: Could not send welcome email: {str(e)}")
        
        # Send email verification email
        try:
            from lucidpie.auth import generate_verification_token
            from lucidpie.email_service import send_email_verification_email
            verification_token = generate_verification_token(email)
            email_sent = send_email_verification_email(email, user.get("name", "User"), verification_token)
            if email_sent:
                print(f"[Signup] ✓ Verification email sent successfully to {email}")
            else:
                print(f"[Signup] ❌ Failed to send verification email to {email}. Check Resend configuration.")
        except Exception as e:
            import traceback
            print(f"[Signup] ❌ Error sending verification email: {str(e)}")
            print(traceback.format_exc())
        
        token = create_token(user["user_id"], user["email"])
        return JSONResponse({
            "token": token,
            "user": {
                "user_id": user["user_id"],
                "email": user["email"],
                "name": user.get("name", ""),
                "credits": get_user_credits(user["user_id"])
            }
        })
    except ValueError as e:
        print(f"[Signup] ValueError: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        import traceback
        print(f"[Signup] Unexpected error: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Signup error: {str(e)}")


@app.post("/api/auth/forgot-password")
async def api_forgot_password(request: ForgotPasswordRequest):
    """Request password reset token."""
    try:
        # Normalize email
        email = request.email.lower().strip()
        
        token = generate_reset_token(email)
        if not token:
            # Don't reveal if user exists - always return success
            return JSONResponse({
                "message": "If an account with that email exists, a password reset link has been sent."
            })
        
        # Send password reset email
        from lucidpie.email_service import send_password_reset_email
        email_sent = send_password_reset_email(email, token)
        
        if email_sent:
            print(f"[Forgot Password] Password reset email sent successfully to {email}")
        else:
            print(f"[Forgot Password] Warning: Could not send email to {email}. Check SMTP configuration.")
            # Still return success to prevent email enumeration
        
        return JSONResponse({
            "message": "If an account with that email exists, a password reset link has been sent."
        })
    except Exception as e:
        import traceback
        print(f"[Forgot Password] Error: {str(e)}")
        print(traceback.format_exc())
        # Always return success to prevent email enumeration
        return JSONResponse({
            "message": "If an account with that email exists, a password reset link has been sent."
        })


@app.post("/api/auth/reset-password")
async def api_reset_password(request: ResetPasswordRequest):
    """Reset password using token."""
    try:
        email = validate_reset_token(request.token)
        if not email:
            raise HTTPException(status_code=400, detail="Invalid or expired reset token")
        
        if len(request.new_password) < 8:
            raise HTTPException(status_code=400, detail="Password must be at least 8 characters long")
        
        success = update_user_password(email, request.new_password)
        if not success:
            raise HTTPException(status_code=400, detail="Failed to update password")
        
        # Mark token as used
        mark_reset_token_used(request.token)
        
        # Send password changed notification email
        try:
            from lucidpie.auth import find_user_by_email
            from lucidpie.email_service import send_password_changed_email
            user = find_user_by_email(email)
            if user:
                send_password_changed_email(email, user.get("name", "User"))
        except Exception as e:
            print(f"[Reset Password] Warning: Could not send password changed email: {str(e)}")
        
        return JSONResponse({
            "message": "Password has been reset successfully. You can now login with your new password."
        })
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error resetting password: {str(e)}")


@app.get("/api/auth/verify-email")
async def verify_email(token: str = Query(...)):
    """Verify user email address using verification token."""
    try:
        from lucidpie.auth import validate_verification_token, mark_verification_token_used, verify_user_email
        
        email = validate_verification_token(token)
        if not email:
            raise HTTPException(status_code=400, detail="Invalid or expired verification token")
        
        # Mark email as verified
        success = verify_user_email(email)
        if not success:
            raise HTTPException(status_code=400, detail="Failed to verify email")
        
        # Mark token as used
        mark_verification_token_used(token)
        
        return JSONResponse({
            "message": "Email verified successfully! You can now use all features of LucidPie."
        })
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error verifying email: {str(e)}")


@app.post("/api/auth/resend-verification")
async def resend_verification_email(authorization: Optional[str] = Header(None)):
    """Resend email verification email to the current user."""
    try:
        print(f"[Resend Verification] Received request, authorization header: {authorization[:50] if authorization else 'None'}...")
        
        if not authorization:
            print("[Resend Verification] No authorization header provided")
            raise HTTPException(status_code=401, detail="Authentication required")
        
        if not authorization.startswith("Bearer "):
            print(f"[Resend Verification] Invalid authorization format: {authorization[:20]}...")
            raise HTTPException(status_code=401, detail="Invalid authorization format")
        
        token = authorization.replace("Bearer ", "").strip()
        print(f"[Resend Verification] Extracted token: {token[:20]}...")
        
        payload = verify_token(token)
        if not payload:
            print("[Resend Verification] Token verification failed")
            raise HTTPException(status_code=401, detail="Invalid or expired token")
        
        print(f"[Resend Verification] Token verified, payload: {payload}")
        
        email = payload["email"]
        print(f"[Resend Verification] Request from user: {email}")
        
        from lucidpie.auth import find_user_by_email, generate_verification_token
        from lucidpie.email_service import send_email_verification_email
        
        user = find_user_by_email(email)
        if not user:
            print(f"[Resend Verification] User not found: {email}")
            raise HTTPException(status_code=404, detail="User not found")
        
        # Check if already verified
        if user.get("email_verified", False):
            print(f"[Resend Verification] User already verified: {email}")
            return JSONResponse({
                "message": "Your email is already verified."
            })
        
        # Generate new verification token
        print(f"[Resend Verification] Generating verification token for: {email}")
        try:
            verification_token = generate_verification_token(email)
            print(f"[Resend Verification] Token generated successfully")
        except Exception as e:
            import traceback
            print(f"[Resend Verification] Error generating token: {str(e)}")
            print(traceback.format_exc())
            raise HTTPException(status_code=500, detail=f"Error generating verification token: {str(e)}")
        
        # Send verification email
        print(f"[Resend Verification] Sending verification email to: {email}")
        try:
            success = send_email_verification_email(email, user.get("name", "User"), verification_token)
            if success:
                print(f"[Resend Verification] ✓ Email sent successfully to {email}")
                return JSONResponse({
                    "message": "Verification email sent successfully. Please check your inbox."
                })
            else:
                print(f"[Resend Verification] ❌ Email sending returned False for {email}")
                print(f"[Resend Verification] Check Render logs above for [Email] messages to see the actual error")
                raise HTTPException(
                    status_code=500, 
                    detail="Failed to send verification email. Check Render logs for details. Common issues: RESEND_API_KEY not set, invalid API key, or domain not verified."
                )
        except HTTPException:
            raise
        except Exception as e:
            import traceback
            print(f"[Resend Verification] Exception sending email: {str(e)}")
            print(f"[Resend Verification] Exception type: {type(e).__name__}")
            print(traceback.format_exc())
            raise HTTPException(status_code=500, detail=f"Error sending verification email: {str(e)}")
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"[Resend Verification] Unexpected error: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error sending verification email: {str(e)}")


@app.post("/api/user/cancel-subscription")
async def cancel_subscription(authorization: Optional[str] = Header(None)):
    """Cancel user subscription."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    email = payload["email"]
    
    try:
        from lucidpie.auth import find_user_by_email, load_users, save_users
        from datetime import datetime, timedelta
        
        user = find_user_by_email(email)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        current_subscription = user.get("subscription", "free")
        if current_subscription == "free":
            raise HTTPException(status_code=400, detail="You don't have an active subscription to cancel")
        
        # Calculate access until date (end of current billing period - 30 days from now as placeholder)
        access_until = (datetime.utcnow() + timedelta(days=30)).isoformat()
        
        # Update subscription to free
        users = load_users()
        users[email]["subscription"] = "free"
        save_users(users)
        
        # Send cancellation email
        try:
            from lucidpie.email_service import send_subscription_cancelled_email
            from lucidpie.payments import PRICING_PLANS
            plan_name = PRICING_PLANS.get(current_subscription, {}).get("name", current_subscription.title())
            send_subscription_cancelled_email(email, user.get("name", "User"), plan_name, access_until)
        except Exception as e:
            print(f"[Cancel] Warning: Could not send cancellation email: {str(e)}")
        
        return JSONResponse({
            "message": "Subscription cancelled successfully. You will have access until the end of your billing period.",
            "access_until": access_until
        })
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error cancelling subscription: {str(e)}")


# OAuth endpoints
@app.get("/auth/google")
async def oauth_google():
    """Initiate Google OAuth login."""
    # Get OAuth credentials from environment
    google_client_id = os.getenv("GOOGLE_CLIENT_ID")
    if not google_client_id:
        raise HTTPException(status_code=500, detail="Google OAuth not configured")
    
    # Generate state token for security
    import secrets
    state = secrets.token_urlsafe(32)
    
    # Store state in session (in production, use proper session storage)
    # For now, we'll pass it in the redirect URL
    redirect_uri = f"{os.getenv('BASE_URL', 'http://localhost:8000')}/auth/callback/google"
    google_oauth_url = (
        f"https://accounts.google.com/o/oauth2/v2/auth?"
        f"client_id={google_client_id}&"
        f"redirect_uri={redirect_uri}&"
        f"response_type=code&"
        f"scope=openid email profile&"
        f"state={state}"
    )
    
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url=google_oauth_url)


@app.get("/auth/facebook")
async def oauth_facebook():
    """Initiate Facebook OAuth login."""
    facebook_app_id = os.getenv("FACEBOOK_APP_ID")
    if not facebook_app_id:
        raise HTTPException(status_code=500, detail="Facebook OAuth not configured")
    
    import secrets
    state = secrets.token_urlsafe(32)
    
    redirect_uri = f"{os.getenv('BASE_URL', 'http://localhost:8000')}/auth/callback/facebook"
    facebook_oauth_url = (
        f"https://www.facebook.com/v18.0/dialog/oauth?"
        f"client_id={facebook_app_id}&"
        f"redirect_uri={redirect_uri}&"
        f"state={state}&"
        f"scope=email"
    )
    
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url=facebook_oauth_url)


@app.get("/auth/callback/{provider}")
async def oauth_callback(provider: str, code: str = Query(...), state: str = Query(None)):
    """Handle OAuth callback from provider."""
    if provider not in ["google", "facebook"]:
        raise HTTPException(status_code=400, detail="Invalid OAuth provider")
    
    try:
        import httpx
        
        if provider == "google":
            # Exchange code for token
            google_client_id = os.getenv("GOOGLE_CLIENT_ID")
            google_client_secret = os.getenv("GOOGLE_CLIENT_SECRET")
            redirect_uri = f"{os.getenv('BASE_URL', 'http://localhost:8000')}/auth/callback/google"
            
            async with httpx.AsyncClient() as client:
                token_response = await client.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "code": code,
                        "client_id": google_client_id,
                        "client_secret": google_client_secret,
                        "redirect_uri": redirect_uri,
                        "grant_type": "authorization_code"
                    }
                )
                token_data = token_response.json()
                access_token = token_data.get("access_token")
                
                # Get user info
                user_response = await client.get(
                    "https://www.googleapis.com/oauth2/v2/userinfo",
                    headers={"Authorization": f"Bearer {access_token}"}
                )
                user_data = user_response.json()
                
                email 