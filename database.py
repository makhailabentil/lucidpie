"""
Database module for storing cheatsheet generations and user data.
"""

import json
import threading
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional
from uuid import uuid4

# Database directory (inside lucidpie folder)
DB_DIR = Path(__file__).parent / "data"
DB_DIR.mkdir(exist_ok=True)

# Database files
GENERATIONS_DB = DB_DIR / "generations.json"

# Thread-safe lock for file operations
_generations_lock = threading.Lock()


def load_generations() -> Dict:
    """Load generations from database (thread-safe read)."""
    with _generations_lock:
        if not GENERATIONS_DB.exists():
            print(f"[DB] load_generations: File {GENERATIONS_DB} does not exist, returning empty dict")
            return {}
        try:
            with open(GENERATIONS_DB, 'r') as f:
                data = json.load(f)
                print(f"[DB] load_generations: Loaded {len(data)} user entries from {GENERATIONS_DB}")
                return data
        except Exception as e:
            print(f"[DB] load_generations: Error loading {GENERATIONS_DB}: {str(e)}")
            return {}


def save_generations(generations: Dict):
    """Save generations to database (thread-safe write)."""
    with _generations_lock:  # Thread-safe: only one write at a time
        print(f"[DB] save_generations: Saving to {GENERATIONS_DB}")
        print(f"[DB] save_generations: Total user entries: {len(generations)}")
        print(f"[DB] save_generations: Directory exists: {GENERATIONS_DB.parent.exists()}")
        print(f"[DB] save_generations: Directory path: {GENERATIONS_DB.parent}")
        try:
            # Ensure directory exists
            GENERATIONS_DB.parent.mkdir(parents=True, exist_ok=True)
            print(f"[DB] save_generations: Directory created/verified: {GENERATIONS_DB.parent.exists()}")
            
            # Write file atomically
            with open(GENERATIONS_DB, 'w') as f:
                json.dump(generations, f, indent=2)
                f.flush()  # Force write to disk
                import os
                os.fsync(f.fileno())  # Ensure data is written to disk
            
            # Verify file was created
            if GENERATIONS_DB.exists():
                file_size = GENERATIONS_DB.stat().st_size
                print(f"[DB] save_generations: ✓ File written successfully ({file_size} bytes)")
            else:
                print(f"[DB] save_generations: ✗ WARNING: File does not exist after write!")
        except PermissionError as e:
            print(f"[DB] save_generations: ✗ PERMISSION ERROR: {str(e)}")
            import traceback
            traceback.print_exc()
            raise
        except Exception as e:
            print(f"[DB] save_generations: ✗ ERROR writing file: {str(e)}")
            import traceback
            traceback.print_exc()
            raise


def create_generation(
    user_id: str,
    title: str,
    files: List[str],
    max_pages: int,
    output_file: str,
    session_id: str,
    is_optimal: bool = False,
    selected_books: Optional[List[str]] = None,
    latex_content: Optional[str] = None,
    file_metadata: Optional[List[Dict]] = None  # Detailed metadata about uploaded files
) -> Dict:
    """Create a new generation record (thread-safe read-modify-write)."""
    with _generations_lock:  # Thread-safe: atomic read-modify-write
        print(f"[DB] create_generation called for user_id: {user_id}")
        print(f"[DB] GENERATIONS_DB path: {GENERATIONS_DB}")
        print(f"[DB] GENERATIONS_DB exists: {GENERATIONS_DB.exists()}")
        
        # Load within lock to ensure consistency
        if not GENERATIONS_DB.exists():
            generations = {}
        else:
            try:
                with open(GENERATIONS_DB, 'r') as f:
                    generations = json.load(f)
            except Exception as e:
                print(f"[DB] Error loading generations: {str(e)}")
                generations = {}
        
        print(f"[DB] Loaded generations, current keys: {list(generations.keys())}")
        
        generation_id = str(uuid4())
        generation = {
            "generation_id": generation_id,
            "user_id": user_id,
            "title": title,
            "files": files or [],
            "file_count": len(files) if files else 0,
            "file_metadata": file_metadata or [],  # Detailed upload metadata for analytics
            "selected_books": selected_books or [],
            "book_count": len(selected_books) if selected_books else 0,
            "max_pages": max_pages,
            "is_optimal": is_optimal,
            "output_file": output_file,
            "session_id": session_id,
            "latex_content": latex_content,  # Store LaTeX content for regeneration
            "created_at": datetime.utcnow().isoformat(),
            "status": "completed"
        }
        
        # Store by user_id for easy lookup
        if user_id not in generations:
            generations[user_id] = []
            print(f"[DB] Created new entry for user_id: {user_id}")
        
        generations[user_id].append(generation)
        print(f"[DB] Added generation to list. Total for user {user_id}: {len(generations[user_id])}")
        
        # Save within same lock to ensure atomicity
        try:
            GENERATIONS_DB.parent.mkdir(parents=True, exist_ok=True)
            with open(GENERATIONS_DB, 'w') as f:
                json.dump(generations, f, indent=2)
                f.flush()
                import os
                os.fsync(f.fileno())
            
            print(f"[DB] ✓ Successfully saved generations to {GENERATIONS_DB}")
            print(f"[DB] Verification: {len(generations.get(user_id, []))} generations for user {user_id}")
        except Exception as e:
            print(f"[DB] ✗ ERROR saving generations: {str(e)}")
            import traceback
            traceback.print_exc()
            raise
        
        return generation


def get_user_generations(user_id: str, limit: Optional[int] = None) -> List[Dict]:
    """Get all generations for a user, sorted by most recent first."""
    generations = load_generations()
    print(f"[DB] get_user_generations - Looking for user_id: {user_id}")
    print(f"[DB] get_user_generations - Available user_ids in DB: {list(generations.keys())}")
    
    if user_id not in generations:
        print(f"[DB] get_user_generations - User ID {user_id} not found in generations DB")
        return []
    
    user_generations = generations[user_id]
    print(f"[DB] get_user_generations - Found {len(user_generations)} generations for user {user_id}")
    # Sort by created_at descending (most recent first)
    user_generations.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    
    if limit:
        return user_generations[:limit]
    
    return user_generations


def get_generation(user_id: str, generation_id: str) -> Optional[Dict]:
    """Get a specific generation by ID."""
    generations = load_generations()
    
    if user_id not in generations:
        return None
    
    for gen in generations[user_id]:
        if gen.get("generation_id") == generation_id:
            return gen
    
    return None


def get_generation_by_session_id(user_id: str, session_id: str) -> Optional[Dict]:
    """Get a specific generation by session_id."""
    generations = load_generations()
    
    if user_id not in generations:
        return None
    
    for gen in generations[user_id]:
        if gen.get("session_id") == session_id:
            return gen
    
    return None


def delete_generation(user_id: str, generation_id: str) -> bool:
    """Delete a generation."""
    generations = load_generations()
    
    if user_id not in generations:
        return False
    
    user_generations = generations[user_id]
    original_count = len(user_generations)
    generations[user_id] = [g for g in user_generations if g.get("generation_id") != generation_id]
    
    if len(generations[user_id]) < original_count:
        save_generations(generations)
        return True
    
    return False


