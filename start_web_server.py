#!/usr/bin/env python3
"""
Run the LucidPie web application.
Entry point for Render/Docker deployment when running from lucidpie directory.
"""

import sys
import os
from pathlib import Path

# Add parent directory to path so lucidpie can be imported as a package
# This allows web_app.py's relative imports (from .api import) to work
current_dir = Path(__file__).parent.absolute()
parent_dir = current_dir.parent
if str(parent_dir) not in sys.path:
    sys.path.insert(0, str(parent_dir))

# Now we can import lucidpie as a package
from lucidpie.web_app import app
from lucidpie.production_config import HOST, PORT, PRODUCTION
import uvicorn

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


