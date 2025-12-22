#!/usr/bin/env python3
"""Script to create a test user account."""

import sys
from pathlib import Path

# Add the lucidpie directory to the path
sys.path.insert(0, str(Path(__file__).parent))

from lucidpie.auth import create_user

try:
    user = create_user(
        email="bentilintelligentsystems@gmail.com",
        password="dev123456",
        name="Developer"
    )
    print(f"✓ Test user created successfully!")
    print(f"  Email: {user['email']}")
    print(f"  Name: {user.get('name', 'N/A')}")
    print(f"  User ID: {user['user_id']}")
    print(f"  Credits: {user.get('credits', 0)}")
except ValueError as e:
    print(f"✗ Error: {e}")
except Exception as e:
    print(f"✗ Unexpected error: {e}")
    import traceback
    traceback.print_exc()

