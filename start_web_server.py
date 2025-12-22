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
from lucidpie.auth import find_user_by_email, create_user
import uvicorn

# Initialize test user if it doesn't exist (only in production)
if PRODUCTION:
    try:
        test_email = "bentilintelligentsystems@gmail.com"
        user = find_user_by_email(test_email)
        if not user:
            print("Creating test user: bentilintelligentsystems@gmail.com")
            user = create_user(
                email=test_email,
                password="dev123456",
                name="Developer"
            )
            # Set test user as unlimited account
            from lucidpie.auth import load_users, save_users, add_credits
            users = load_users()
            users[test_email]["subscription"] = "unlimited"
            save_users(users)
            # Add unlimited credits (1000 credits for unlimited accounts)
            add_credits(user["user_id"], 1000)
            print(f"✓ Test user created successfully with unlimited account (user_id: {user['user_id']})")
        elif user.get("subscription") != "unlimited":
            # Update existing test user to unlimited if not already
            from lucidpie.auth import load_users, save_users, add_credits
            users = load_users()
            users[test_email]["subscription"] = "unlimited"
            save_users(users)
            add_credits(user["user_id"], 1000)
            print(f"✓ Test user updated to unlimited account (user_id: {user['user_id']})")
        else:
            print(f"✓ Test user already exists and is unlimited (user_id: {user['user_id']})")
            # Check if user has any generations
            from lucidpie.database import get_user_generations
            generations = get_user_generations(user["user_id"])
            print(f"  - Found {len(generations)} generations for test user")
    except Exception as e:
        import traceback
        print(f"Note: Could not create/update test user: {e}")
        print(traceback.format_exc())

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


