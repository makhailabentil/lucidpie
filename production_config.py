"""
Production configuration for LucidPie web app.
Loads API keys from .env file.
"""

import os
from pathlib import Path

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    # Look for .env in the project root (parent of lucidpie)
    env_path = Path(__file__).parent.parent / '.env'
    if env_path.exists():
        load_dotenv(env_path)
        print(f"✓ Loaded environment from {env_path}")
    else:
        # Try current directory
        load_dotenv()
except ImportError:
    pass  # python-dotenv not installed, use system env vars

# Production settings
PRODUCTION = os.getenv("PRODUCTION", "false").lower() == "true"

# Server settings
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", 8000))

# File upload settings
MAX_UPLOAD_SIZE = int(os.getenv("MAX_UPLOAD_SIZE", 50 * 1024 * 1024))  # 50MB default
# Use paths relative to lucidpie directory
# Store uploads in data directory (on persistent disk) instead of ephemeral uploads/
# This allows uploaded files to persist across deployments using the same disk as generations.json
DB_DIR = Path(__file__).parent / "data"
UPLOAD_DIR = DB_DIR / "uploads"  # Changed from: Path(__file__).parent / os.getenv("UPLOAD_DIR", "uploads")
OUTPUT_DIR = Path(__file__).parent / os.getenv("OUTPUT_DIR", "outputs")

# Cleanup settings
CLEANUP_INTERVAL = int(os.getenv("CLEANUP_INTERVAL", 3600))  # 1 hour
FILE_RETENTION = int(os.getenv("FILE_RETENTION", 86400))  # 24 hours

# CORS settings (update for production)
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "*").split(",")

# Tesseract path (for Docker/containerized deployments)
TESSERACT_CMD = os.getenv("TESSERACT_CMD", None)

# OpenAI API settings (for Vision API OCR / parsing)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", None)
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")  # Cheapest option for parsing
OPENAI_DETAIL = os.getenv("OPENAI_DETAIL", "low")  # low = cheapest, high = more accurate but expensive
USE_OPENAI_OCR = os.getenv("USE_OPENAI_OCR", "true").lower() == "true"  # Use OpenAI by default if key is set

# Anthropic API settings (for cheatsheet generation - better at long content)
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", None)
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514")  # Cost-effective model
USE_ANTHROPIC = os.getenv("USE_ANTHROPIC", "true").lower() == "true"  # Use Anthropic for generation if available

# Admin settings (for data export and analytics)
ADMIN_EMAILS = os.getenv("ADMIN_EMAILS", "").split(",") if os.getenv("ADMIN_EMAILS") else []
ADMIN_EMAILS = [email.strip().lower() for email in ADMIN_EMAILS if email.strip()]

# Email/SMTP settings (for password reset emails)
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", SMTP_USER)
SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", "LucidPie")
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").lower() == "true"
SMTP_USE_SSL = os.getenv("SMTP_USE_SSL", "false").lower() == "true"
BASE_URL = os.getenv("BASE_URL", "https://www.lucidpie.com")