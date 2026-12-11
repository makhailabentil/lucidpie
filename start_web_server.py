#!/usr/bin/env python3
"""
Run the LucidPie web application.
Entry point for Render/Docker deployment when running from lucidpie directory.
"""

import sys
import os
from pathlib import Path

# Get the current directory (lucidpie/) and parent directory (app/)
current_dir = Path(__file__).parent.absolute()
parent_dir = current_dir.parent

# Add parent directory to sys.path so we can import lucidpie as a package
# This is critical for relative imports in web_app.py (from .auth import) to work
if str(parent_dir) not in sys.path:
    sys.path.insert(0, str(parent_dir))

# Now we can import lucidpie as a package
# The relative imports in web_app.py will work because Python knows lucidpie is a package
from lucidpie.web_app import app
from lucidpie.production_config import HOST, PORT, PRODUCTION
import uvicorn


def seed_accounts_on_startup(*, production: bool = PRODUCTION) -> None:
    """
    Optional local-dev account helpers.

    Production must never create or upgrade accounts with a hardcoded password
    or default unlimited admin identity. Local/dev tooling (e.g. create_test_user.py)
    can still seed accounts explicitly outside this production startup path.
    """
    if production:
        return
    # Intentionally no automatic password seeding — even in development —
    # so credentials are never baked into the server entrypoint.
    return


# Keep startup seeding gated; production is a no-op.
seed_accounts_on_startup()


if __name__ == "__main__":
    # Get port from environment or use default
    port = int(os.getenv("PORT", PORT))
    host = os.getenv("HOST", HOST)
    reload = not PRODUCTION  # Only reload in development

    if PRODUCTION:
        print(f"Starting LucidPie in PRODUCTION mode...")
        print(f"Server running on {host}:{port}")
        # Production: optimized settings
        uvicorn.run(
            app,
            host=host,
            port=port,
            reload=False,
            log_level="info",
            access_log=True,
            timeout_keep_alive=30,
            limit_concurrency=100,
            backlog=2048,
            timeout_graceful_shutdown=60
        )
    else:
        print(f"Starting LucidPie Web Server on port {port}...")
        print(f"Open your browser to: http://localhost:{port}")
        print("Press Ctrl+C to stop the server")
        # Development: with reload
        uvicorn.run(
            app,
            host=host,
            port=port,
            reload=reload,
            timeout_keep_alive=5
        )
