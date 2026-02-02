"""
Database module for storing cheatsheet generations and user data.
"""

import json
import threading
import time
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional
from uuid import uuid4

from lucidpie.note_formatting import join_note_batches

# Database directory (inside lucidpie folder)
DB_DIR = Path(__file__).parent / "data"
DB_DIR.mkdir(exist_ok=True)

# Database files
GENERATIONS_DB = DB_DIR / "generations.json"
CONVERSATIONS_DB = DB_DIR / "conversations.json"
REVIEW_SESSIONS_DB = DB_DIR / "review_sessions.json"
QUESTION_MASTERY_DB = DB_DIR / "question_mastery.json"
GAMIFICATION_DB = DB_DIR / "user_gamification.json"
USER_REWARDS_DB = DB_DIR / "user_rewards.json"

# Thread-safe locks for file operations
_generations_lock = threading.Lock()
_conversations_lock = threading.Lock()
_review_sessions_lock = threading.Lock()
_question_mastery_lock = threading.Lock()
_gamification_lock = threading.Lock()
_rewards_lock = threading.Lock()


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


def save_generations(generations: Dict, caller_holds_lock: bool = False):
    """Save generations to database (thread-safe write). Set caller_holds_lock=True if caller already holds _generations_lock."""
    def _do_save():
        print(f"[DB] save_generations: Saving to {GENERATIONS_DB}", flush=True)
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
                print(f"[DB] save_generations: File written successfully ({file_size} bytes)")
            else:
                print(f"[DB] save_generations: WARNING: File does not exist after write!")
        except PermissionError as e:
            print(f"[DB] save_generations: PERMISSION ERROR: {str(e)}")
            import traceback
            traceback.print_exc()
            raise
        except Exception as e:
            print(f"[DB] save_generations: ERROR writing file: {str(e)}")
            import traceback
            traceback.print_exc()
            raise

    if caller_holds_lock:
        _do_save()
    else:
        with _generations_lock:
            _do_save()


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
    file_metadata: Optional[List[Dict]] = None,  # Detailed metadata about uploaded files
    source: Optional[str] = "api",  # "api" = cheatsheet (show in dashboard); "editor" = LucidNotes (exclude from dashboard)
) -> Dict:
    """Create a new generation record (thread-safe read-modify-write)."""
    print(f"[DB] create_generation ENTRY for user_id={user_id} session_id={session_id}", flush=True)
    with _generations_lock:  # Thread-safe: atomic read-modify-write
        print(f"[DB] create_generation acquired lock for user_id: {user_id}", flush=True)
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
        # LucidNotes: keep a stable, parseable per-file notes structure.
        # This lets us reliably append notes for each file across multiple uploads/runs.
        inferred_file_order: List[str] = []
        try:
            raw_meta = file_metadata or []
            if isinstance(raw_meta, list) and raw_meta:
                for m in raw_meta:
                    if not isinstance(m, dict):
                        continue
                    n = (m.get("filename") or m.get("name") or m.get("file_name") or "").strip()
                    if n:
                        inferred_file_order.append(n)
            if not inferred_file_order:
                for p in (files or []):
                    try:
                        n = Path(str(p)).name
                    except Exception:
                        n = str(p)
                    n = (n or "").strip()
                    if n:
                        inferred_file_order.append(n)
            # Dedupe while preserving order
            _seen = set()
            inferred_file_order = [n for n in inferred_file_order if not (n in _seen or _seen.add(n))]
        except Exception:
            inferred_file_order = []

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
            # LucidNotes/editor: structured notes state
            "file_order": inferred_file_order,
            "notes_by_file": {},  # filename -> markdown (without the file heading line)
            "created_at": datetime.utcnow().isoformat(),
            "status": "completed",
            "source": source or "api",  # "editor" = LucidNotes session (excluded from dashboard Generation History)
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
            
            print(f"[DB] Successfully saved generations to {GENERATIONS_DB}")
            print(f"[DB] Verification: {len(generations.get(user_id, []))} generations for user {user_id}")
        except Exception as e:
            print(f"[DB] ERROR saving generations: {str(e)}")
            import traceback
            traceback.print_exc()
            raise
        
        return generation


def get_user_generations(
    user_id: str,
    limit: Optional[int] = None,
    include_editor_sessions: bool = False,
) -> List[Dict]:
    """Get all generations for a user, sorted by most recent first.
    By default excludes LucidNotes/editor sessions (source=='editor') so dashboard
    Generation History shows only cheatsheet generations.
    """
    generations = load_generations()
    print(f"[DB] get_user_generations - Looking for user_id: {user_id}")
    print(f"[DB] get_user_generations - Available user_ids in DB: {list(generations.keys())}")
    
    if user_id not in generations:
        print(f"[DB] get_user_generations - User ID {user_id} not found in generations DB")
        return []
    
    user_generations = list(generations[user_id])
    if not include_editor_sessions:
        user_generations = [g for g in user_generations if g.get("source") != "editor"]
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

def update_generation(user_id: str, session_id: str, updates: Dict) -> bool:
    """Update a generation record. Reads file directly to avoid nested lock (load_generations also uses the lock)."""
    with _generations_lock:
        if not GENERATIONS_DB.exists():
            return False
        try:
            with open(GENERATIONS_DB, 'r') as f:
                generations = json.load(f)
        except Exception as e:
            print(f"[DB] update_generation: Error reading {GENERATIONS_DB}: {e}", flush=True)
            return False

        if user_id not in generations:
            return False
        
        user_generations = generations[user_id]
        for i, gen in enumerate(user_generations):
            if gen.get("session_id") == session_id:
                # Atomic append for parsed_content (avoids race when multiple background tasks run)
                updates_copy = dict(updates)
                append_entry = updates_copy.pop("_append_parsed_content", None)
                if append_entry is not None:
                    current = user_generations[i].get("parsed_content") or []
                    user_generations[i]["parsed_content"] = current + [append_entry]
                # Append-safe upsert for notes_by_file (prevents partial saves/autosaves from clobbering).
                # If the incoming text appears to be a full replacement (contains existing), replace.
                # If it appears partial (is contained by existing), keep existing.
                # Otherwise, append with a divider.
                upsert_notes = updates_copy.pop("_upsert_notes_by_file", None)
                if upsert_notes is not None and isinstance(upsert_notes, dict):
                    current_notes = user_generations[i].get("notes_by_file") or {}
                    if not isinstance(current_notes, dict):
                        current_notes = {}
                    for k, v in upsert_notes.items():
                        kk = str(k or "").strip()
                        if not kk:
                            continue
                        existing = (current_notes.get(kk) or "").strip()
                        incoming = (v or "").strip()
                        if not incoming:
                            # Never wipe notes via upsert.
                            if kk not in current_notes:
                                current_notes[kk] = ""
                            continue
                        if not existing:
                            current_notes[kk] = incoming
                            continue
                        if incoming == existing:
                            continue
                        # If the incoming content already includes existing, treat it as a replacement.
                        if existing in incoming:
                            current_notes[kk] = incoming
                            continue
                        # If the incoming looks like a partial snapshot of existing, keep existing.
                        if incoming in existing:
                            continue
                        current_notes[kk] = join_note_batches(existing, incoming)
                    user_generations[i]["notes_by_file"] = current_notes
                # Atomic merge for notes_by_file (avoids race between stream + saves)
                merge_notes = updates_copy.pop("_merge_notes_by_file", None)
                if merge_notes is not None and isinstance(merge_notes, dict):
                    current_notes = user_generations[i].get("notes_by_file") or {}
                    if not isinstance(current_notes, dict):
                        current_notes = {}
                    # Merge/overwrite keys provided (caller is responsible for appending logic)
                    current_notes.update(merge_notes)
                    user_generations[i]["notes_by_file"] = current_notes
                # Atomic append for file_order (dedupe, preserve existing order)
                append_order = updates_copy.pop("_append_file_order", None)
                if append_order is not None and isinstance(append_order, list):
                    current_order = user_generations[i].get("file_order") or []
                    if not isinstance(current_order, list):
                        current_order = []
                    seen = set(str(x) for x in current_order if x)
                    for n in append_order:
                        s = str(n or "").strip()
                        if not s or s in seen:
                            continue
                        current_order.append(s)
                        seen.add(s)
                    user_generations[i]["file_order"] = current_order
                # Update the generation
                user_generations[i].update(updates_copy)
                user_generations[i]["updated_at"] = datetime.utcnow().isoformat()
                save_generations(generations, caller_holds_lock=True)
                return True
        
        return False


# ==================== LucidNotes Stream Lock ====================
def acquire_stream_lock(user_id: str, session_id: str, owner_id: str, ttl_seconds: int = 15 * 60) -> bool:
    """
    Acquire a per-session lock stored in the generation record.
    Prevents multiple concurrent streams from generating/appending notes twice.
    """
    now = time.time()
    with _generations_lock:
        if not GENERATIONS_DB.exists():
            return False
        try:
            with open(GENERATIONS_DB, "r") as f:
                generations = json.load(f)
        except Exception:
            return False
        if user_id not in generations:
            return False
        for i, gen in enumerate(generations[user_id]):
            if gen.get("session_id") != session_id:
                continue
            lock = gen.get("_stream_lock") or {}
            lock_owner = lock.get("owner_id")
            lock_ts = float(lock.get("ts") or 0)
            if lock_owner and (now - lock_ts) < ttl_seconds and lock_owner != owner_id:
                return False
            generations[user_id][i]["_stream_lock"] = {"owner_id": owner_id, "ts": now}
            generations[user_id][i]["updated_at"] = datetime.utcnow().isoformat()
            save_generations(generations, caller_holds_lock=True)
            return True
        return False


def release_stream_lock(user_id: str, session_id: str, owner_id: str) -> bool:
    """Release the per-session stream lock if owned by owner_id."""
    with _generations_lock:
        if not GENERATIONS_DB.exists():
            return False
        try:
            with open(GENERATIONS_DB, "r") as f:
                generations = json.load(f)
        except Exception:
            return False
        if user_id not in generations:
            return False
        for i, gen in enumerate(generations[user_id]):
            if gen.get("session_id") != session_id:
                continue
            lock = gen.get("_stream_lock") or {}
            if lock.get("owner_id") != owner_id:
                return False
            generations[user_id][i].pop("_stream_lock", None)
            generations[user_id][i]["updated_at"] = datetime.utcnow().isoformat()
            save_generations(generations, caller_holds_lock=True)
            return True
        return False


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


# ==================== Editor Conversations (ChatGPT-style) ====================

def _read_conversations_unsafe() -> Dict:
    """Read conversations file (caller must hold _conversations_lock)."""
    if not CONVERSATIONS_DB.exists():
        return {}
    try:
        with open(CONVERSATIONS_DB, 'r') as f:
            return json.load(f)
    except Exception as e:
        print(f"[DB] _read_conversations_unsafe: {e}")
        return {}


def load_conversations() -> Dict:
    """Load all conversations (keyed by user_id)."""
    with _conversations_lock:
        return _read_conversations_unsafe()


def save_conversations(data: Dict, caller_holds_lock: bool = False):
    def _do():
        CONVERSATIONS_DB.parent.mkdir(parents=True, exist_ok=True)
        with open(CONVERSATIONS_DB, 'w') as f:
            json.dump(data, f, indent=2)
            f.flush()
            import os
            os.fsync(f.fileno())
    if caller_holds_lock:
        _do()
    else:
        with _conversations_lock:
            _do()


def get_conversations(user_id: str, limit: int = 50) -> List[Dict]:
    """List user's conversations, most recent first."""
    data = load_conversations()
    user_list = data.get(str(user_id), [])
    user_list = sorted(user_list, key=lambda c: c.get("updated_at", c.get("created_at", "")), reverse=True)
    return user_list[:limit]


def get_conversation(user_id: str, conversation_id: str) -> Optional[Dict]:
    """Get one conversation by id."""
    data = load_conversations()
    for c in data.get(str(user_id), []):
        if c.get("id") == conversation_id:
            return dict(c)
    return None


def get_conversation_by_session_id(user_id: str, session_id: str) -> Optional[Dict]:
    """Get the most recently updated conversation linked to a session_id."""
    if not session_id:
        return None
    data = load_conversations()
    matches = [c for c in (data.get(str(user_id), []) or []) if c.get("session_id") == session_id]
    if not matches:
        return None
    matches.sort(key=lambda c: c.get("updated_at", c.get("created_at", "")), reverse=True)
    return dict(matches[0])


def create_conversation(user_id: str, title: str = "New chat", session_id: Optional[str] = None) -> Dict:
    """Create a new conversation."""
    cid = str(uuid4())
    now = datetime.utcnow().isoformat()
    conv = {
        "id": cid,
        "user_id": str(user_id),
        "title": title,
        "messages": [],
        "session_id": session_id,
        "created_at": now,
        "updated_at": now,
    }
    with _conversations_lock:
        # IMPORTANT: caller already holds _conversations_lock; do not call load_conversations() (it re-acquires lock).
        data = _read_conversations_unsafe()
        key = str(user_id)
        if key not in data:
            data[key] = []
        data[key].append(conv)
        save_conversations(data, caller_holds_lock=True)
    return conv


def update_conversation(user_id: str, conversation_id: str, updates: Dict) -> bool:
    """Update a conversation (append messages, set title, etc.)."""
    with _conversations_lock:
        # IMPORTANT: caller already holds _conversations_lock; do not call load_conversations() (it re-acquires lock).
        data = _read_conversations_unsafe()
        key = str(user_id)
        if key not in data:
            return False
        for i, c in enumerate(data[key]):
            if c.get("id") == conversation_id:
                if "messages" in updates:
                    data[key][i]["messages"] = updates["messages"]
                if "title" in updates:
                    data[key][i]["title"] = updates["title"]
                if "session_id" in updates:
                    data[key][i]["session_id"] = updates["session_id"]
                data[key][i]["updated_at"] = datetime.utcnow().isoformat()
                save_conversations(data, caller_holds_lock=True)
                return True
        return False


def delete_conversation(user_id: str, conversation_id: str) -> bool:
    """Delete a conversation."""
    with _conversations_lock:
        data = _read_conversations_unsafe()
        key = str(user_id)
        if key not in data:
            return False
        before = len(data[key])
        data[key] = [c for c in data[key] if c.get("id") != conversation_id]
        if len(data[key]) < before:
            save_conversations(data, caller_holds_lock=True)
            return True
        return False


# ==================== Review Session Tracking ====================

def load_review_sessions() -> Dict:
    """Load review sessions from database (thread-safe read)."""
    with _review_sessions_lock:
        if not REVIEW_SESSIONS_DB.exists():
            return {}
        try:
            with open(REVIEW_SESSIONS_DB, 'r') as f:
                return json.load(f)
        except Exception as e:
            print(f"[DB] Error loading review sessions: {str(e)}")
            return {}


def save_review_sessions(sessions: Dict):
    """Save review sessions to database (thread-safe write)."""
    with _review_sessions_lock:
        try:
            REVIEW_SESSIONS_DB.parent.mkdir(parents=True, exist_ok=True)
            with open(REVIEW_SESSIONS_DB, 'w') as f:
                json.dump(sessions, f, indent=2)
                f.flush()
                import os
                os.fsync(f.fileno())
        except Exception as e:
            print(f"[DB] Error saving review sessions: {str(e)}")
            raise


def create_review_session(
    user_id: str,
    questions_answered: int,
    correct_count: int,
    topics: List[str],
    question_types: Dict[str, int],
    time_spent_seconds: int,
    performance_by_topic: Optional[Dict[str, float]] = None
) -> str:
    """Create a new review session record."""
    session_id = str(uuid4())
    
    with _review_sessions_lock:
        sessions = load_review_sessions()
        
        if user_id not in sessions:
            sessions[user_id] = []
        
        session = {
            "session_id": session_id,
            "user_id": user_id,
            "timestamp": datetime.utcnow().isoformat(),
            "questions_answered": questions_answered,
            "correct_count": correct_count,
            "topics": topics or [],
            "question_types": question_types or {},
            "time_spent_seconds": time_spent_seconds,
            "performance_by_topic": performance_by_topic or {}
        }
        
        sessions[user_id].append(session)
        save_review_sessions(sessions)
    
    return session_id


def get_user_review_sessions(user_id: str, limit: Optional[int] = None) -> List[Dict]:
    """Get all review sessions for a user, sorted by most recent first."""
    sessions = load_review_sessions()
    
    if user_id not in sessions:
        return []
    
    user_sessions = sessions[user_id].copy()
    user_sessions.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    
    if limit:
        return user_sessions[:limit]
    
    return user_sessions


def update_review_session(session_id: str, user_id: str, performance_data: Dict) -> bool:
    """Update an existing review session with additional performance data."""
    with _review_sessions_lock:
        sessions = load_review_sessions()
        
        if user_id not in sessions:
            return False
        
        updated = False
        for session in sessions[user_id]:
            if session.get("session_id") == session_id:
                session.update(performance_data)
                updated = True
                break
        
        if updated:
            save_review_sessions(sessions)
        
        return updated


def get_review_analytics(user_id: str) -> Dict:
    """Get comprehensive analytics for a user's review sessions."""
    sessions = get_user_review_sessions(user_id)
    
    if not sessions:
        return {
            "total_sessions": 0,
            "total_questions": 0,
            "average_accuracy": 0.0,
            "performance_by_topic": {},
            "performance_by_question_type": {},
            "time_spent_stats": {
                "total_seconds": 0,
                "average_per_session": 0
            },
            "improvement_trends": []
        }
    
    total_questions = sum(s.get("questions_answered", 0) for s in sessions)
    total_correct = sum(s.get("correct_count", 0) for s in sessions)
    average_accuracy = (total_correct / total_questions * 100) if total_questions > 0 else 0.0
    
    # Aggregate performance by topic
    performance_by_topic = {}
    topic_counts = {}
    for session in sessions:
        for topic, accuracy in session.get("performance_by_topic", {}).items():
            if topic not in performance_by_topic:
                performance_by_topic[topic] = 0.0
                topic_counts[topic] = 0
            performance_by_topic[topic] += accuracy
            topic_counts[topic] += 1
    
    for topic in performance_by_topic:
        if topic_counts[topic] > 0:
            performance_by_topic[topic] /= topic_counts[topic]
    
    # Aggregate performance by question type
    performance_by_question_type = {}
    type_counts = {}
    for session in sessions:
        question_types = session.get("question_types", {})
        correct = session.get("correct_count", 0)
        total = session.get("questions_answered", 0)
        session_accuracy = (correct / total * 100) if total > 0 else 0.0
        
        for q_type, count in question_types.items():
            if q_type not in performance_by_question_type:
                performance_by_question_type[q_type] = 0.0
                type_counts[q_type] = 0
            performance_by_question_type[q_type] += session_accuracy
            type_counts[q_type] += 1
    
    for q_type in performance_by_question_type:
        if type_counts[q_type] > 0:
            performance_by_question_type[q_type] /= type_counts[q_type]
    
    # Time spent statistics
    total_time = sum(s.get("time_spent_seconds", 0) for s in sessions)
    avg_time = total_time / len(sessions) if sessions else 0
    
    # Improvement trends (last 10 sessions)
    recent_sessions = sessions[:10]
    improvement_trends = []
    for session in reversed(recent_sessions):
        total = session.get("questions_answered", 0)
        correct = session.get("correct_count", 0)
        accuracy = (correct / total * 100) if total > 0 else 0.0
        improvement_trends.append({
            "timestamp": session.get("timestamp"),
            "accuracy": accuracy
        })
    
    return {
        "total_sessions": len(sessions),
        "total_questions": total_questions,
        "average_accuracy": round(average_accuracy, 2),
        "performance_by_topic": performance_by_topic,
        "performance_by_question_type": performance_by_question_type,
        "time_spent_stats": {
            "total_seconds": total_time,
            "average_per_session": round(avg_time, 2)
        },
        "improvement_trends": improvement_trends
    }


def get_topic_performance(user_id: str, topic: Optional[str] = None) -> Dict:
    """Get performance metrics for a specific topic or all topics."""
    sessions = get_user_review_sessions(user_id)
    
    if topic:
        # Performance for specific topic
        topic_sessions = []
        for session in sessions:
            if topic in session.get("topics", []):
                topic_sessions.append(session)
        
        if not topic_sessions:
            return {"topic": topic, "sessions": 0, "average_accuracy": 0.0}
        
        total_questions = sum(s.get("questions_answered", 0) for s in topic_sessions)
        total_correct = sum(s.get("correct_count", 0) for s in topic_sessions)
        accuracy = (total_correct / total_questions * 100) if total_questions > 0 else 0.0
        
        return {
            "topic": topic,
            "sessions": len(topic_sessions),
            "total_questions": total_questions,
            "average_accuracy": round(accuracy, 2)
        }
    else:
        # Performance for all topics
        topic_stats = {}
        for session in sessions:
            for topic_name, accuracy in session.get("performance_by_topic", {}).items():
                if topic_name not in topic_stats:
                    topic_stats[topic_name] = {
                        "sessions": 0,
                        "total_accuracy": 0.0,
                        "count": 0
                    }
                topic_stats[topic_name]["sessions"] += 1
                topic_stats[topic_name]["total_accuracy"] += accuracy
                topic_stats[topic_name]["count"] += 1
        
        result = {}
        for topic_name, stats in topic_stats.items():
            avg_accuracy = stats["total_accuracy"] / stats["count"] if stats["count"] > 0 else 0.0
            result[topic_name] = {
                "sessions": stats["sessions"],
                "average_accuracy": round(avg_accuracy, 2)
            }
        
        return result


# ==================== Spaced Repetition System ====================

def load_question_mastery() -> Dict:
    """Load question mastery data from database (thread-safe read)."""
    with _question_mastery_lock:
        if not QUESTION_MASTERY_DB.exists():
            return {}
        try:
            with open(QUESTION_MASTERY_DB, 'r') as f:
                return json.load(f)
        except Exception as e:
            print(f"[DB] Error loading question mastery: {str(e)}")
            return {}


def save_question_mastery(mastery: Dict):
    """Save question mastery data to database (thread-safe write)."""
    with _question_mastery_lock:
        try:
            QUESTION_MASTERY_DB.parent.mkdir(parents=True, exist_ok=True)
            with open(QUESTION_MASTERY_DB, 'w') as f:
                json.dump(mastery, f, indent=2)
                f.flush()
                import os
                os.fsync(f.fileno())
        except Exception as e:
            print(f"[DB] Error saving question mastery: {str(e)}")
            raise


def create_question_mastery(user_id: str, question_id: str, initial_performance: float) -> Dict:
    """Create a new question mastery record."""
    mastery_key = f"{user_id}_{question_id}"
    
    with _question_mastery_lock:
        mastery_data = load_question_mastery()
        
        # SM-2 algorithm initial values
        ease_factor = 2.5
        interval_days = 1
        repetitions = 0
        
        if initial_performance >= 0.9:
            ease_factor = 2.6
        elif initial_performance >= 0.7:
            ease_factor = 2.5
        elif initial_performance >= 0.5:
            ease_factor = 2.3
        else:
            ease_factor = 2.0
        
        from datetime import timedelta
        next_review = datetime.utcnow() + timedelta(days=interval_days)
        
        mastery_record = {
            "user_id": user_id,
            "question_id": question_id,
            "ease_factor": ease_factor,
            "interval_days": interval_days,
            "repetitions": repetitions,
            "last_reviewed": datetime.utcnow().isoformat(),
            "next_review_date": next_review.isoformat(),
            "mastery_level": initial_performance * 100
        }
        
        mastery_data[mastery_key] = mastery_record
        save_question_mastery(mastery_data)
    
    return mastery_record


def update_question_mastery(user_id: str, question_id: str, performance_rating: int) -> Dict:
    """
    Update question mastery using SM-2 algorithm.
    
    Args:
        user_id: User ID
        question_id: Question ID
        performance_rating: 0-5 scale (0=complete blackout, 5=perfect recall)
    
    Returns:
        Updated mastery record
    """
    mastery_key = f"{user_id}_{question_id}"
    
    with _question_mastery_lock:
        mastery_data = load_question_mastery()
        
        if mastery_key not in mastery_data:
            # Create new record if doesn't exist
            initial_perf = performance_rating / 5.0
            return create_question_mastery(user_id, question_id, initial_perf)
        
        mastery = mastery_data[mastery_key]
        
        # SM-2 Algorithm
        ease_factor = mastery.get("ease_factor", 2.5)
        repetitions = mastery.get("repetitions", 0)
        
        # Update ease factor based on performance
        if performance_rating >= 3:
            # Good performance - increase ease factor
            ease_factor += 0.1 - (5 - performance_rating) * (0.08 + (5 - performance_rating) * 0.02)
        else:
            # Poor performance - decrease
            ease_factor -= 0.2
        
        # Ensure ease factor stays in reasonable range
        ease_factor = max(1.3, min(2.5, ease_factor))
        
        # Calculate interval
        if performance_rating < 3:
            # Reset if performance is poor
            interval_days = 1
            repetitions = 0
        else:
            if repetitions == 0:
                interval_days = 1
            elif repetitions == 1:
                interval_days = 6
            else:
                interval_days = int(mastery.get("interval_days", 1) * ease_factor)
            
            repetitions += 1
        
        # Calculate mastery level (0-100%)
        mastery_level = min(100, (ease_factor / 2.5) * 100 * (1 + repetitions * 0.1))
        
        # Update next review date
        from datetime import timedelta
        next_review = datetime.utcnow() + timedelta(days=interval_days)
        
        mastery["ease_factor"] = round(ease_factor, 2)
        mastery["interval_days"] = interval_days
        mastery["repetitions"] = repetitions
        mastery["last_reviewed"] = datetime.utcnow().isoformat()
        mastery["next_review_date"] = next_review.isoformat()
        mastery["mastery_level"] = round(mastery_level, 2)
        
        mastery_data[mastery_key] = mastery
        save_question_mastery(mastery_data)
    
    return mastery


def get_due_questions(user_id: str) -> List[Dict]:
    """Get all questions due for review."""
    mastery_data = load_question_mastery()
    due_questions = []
    now = datetime.utcnow()
    
    for mastery_key, mastery in mastery_data.items():
        if mastery.get("user_id") != user_id:
            continue
        
        next_review_str = mastery.get("next_review_date")
        if not next_review_str:
            continue
        
        try:
            next_review = datetime.fromisoformat(next_review_str.replace('Z', '+00:00'))
            if next_review <= now:
                due_questions.append({
                    "question_id": mastery.get("question_id"),
                    "mastery_level": mastery.get("mastery_level", 0),
                    "days_overdue": (now - next_review).days,
                    "last_reviewed": mastery.get("last_reviewed"),
                    "ease_factor": mastery.get("ease_factor", 2.5)
                })
        except Exception as e:
            print(f"[DB] Error parsing next_review_date: {str(e)}")
            continue
    
    # Sort by priority: overdue first, then by mastery level (lower = higher priority)
    due_questions.sort(key=lambda x: (x.get("days_overdue", 0) == 0, -x.get("mastery_level", 0)))
    
    return due_questions


def get_review_queue(user_id: str, limit: int = 20) -> List[Dict]:
    """Get review queue with limit."""
    due_questions = get_due_questions(user_id)
    return due_questions[:limit]


def get_mastery_stats(user_id: str) -> Dict:
    """Get mastery statistics for a user."""
    mastery_data = load_question_mastery()
    
    total_questions = 0
    mastered_count = 0
    learning_count = 0
    new_count = 0
    
    for mastery_key, mastery in mastery_data.items():
        if mastery.get("user_id") != user_id:
            continue
        
        total_questions += 1
        mastery_level = mastery.get("mastery_level", 0)
        
        if mastery_level >= 90:
            mastered_count += 1
        elif mastery_level >= 50:
            learning_count += 1
        else:
            new_count += 1
    
        return {
            "total_questions": total_questions,
            "mastered_count": mastered_count,
            "learning_count": learning_count,
            "new_count": new_count
        }


# ==================== Gamification System ====================

def load_gamification() -> Dict:
    """Load gamification data from database (thread-safe read)."""
    with _gamification_lock:
        if not GAMIFICATION_DB.exists():
            return {}
        try:
            with open(GAMIFICATION_DB, 'r') as f:
                return json.load(f)
        except Exception as e:
            print(f"[DB] Error loading gamification: {str(e)}")
            return {}


def save_gamification(gamification: Dict):
    """Save gamification data to database (thread-safe write)."""
    with _gamification_lock:
        try:
            GAMIFICATION_DB.parent.mkdir(parents=True, exist_ok=True)
            with open(GAMIFICATION_DB, 'w') as f:
                json.dump(gamification, f, indent=2)
                f.flush()
                import os
                os.fsync(f.fileno())
        except Exception as e:
            print(f"[DB] Error saving gamification: {str(e)}")
            raise


def calculate_xp(correct_count: int, total_questions: int, time_spent_seconds: int, difficulty_bonus: float = 1.0) -> int:
    """
    Calculate XP based on performance.
    
    Args:
        correct_count: Number of correct answers
        total_questions: Total questions answered
        time_spent_seconds: Time spent in seconds
        difficulty_bonus: Difficulty multiplier (default 1.0)
        
    Returns:
        XP amount earned
    """
    base_xp_per_question = 10
    accuracy_bonus = (correct_count / total_questions) if total_questions > 0 else 0
    time_bonus = max(0, 1.0 - (time_spent_seconds / (total_questions * 60)))  # Faster = more bonus
    
    xp = int((correct_count * base_xp_per_question * accuracy_bonus * difficulty_bonus) + (time_bonus * 5))
    return max(1, xp)  # Minimum 1 XP


def update_user_xp(user_id: str, xp_gained: int) -> Optional[int]:
    """
    Update user XP and check for level up.
    
    Args:
        user_id: User ID
        xp_gained: XP to add
        
    Returns:
        New level if leveled up, None otherwise
    """
    with _gamification_lock:
        gamification = load_gamification()
        
        if user_id not in gamification:
            gamification[user_id] = {
                "xp": 0,
                "level": 1,
                "achievements": [],
                "study_streak": 0,
                "total_study_time": 0,
                "badges": []
            }
        
        user_data = gamification[user_id]
        old_level = user_data.get("level", 1)
        user_data["xp"] = user_data.get("xp", 0) + xp_gained
        
        # Calculate new level
        new_level = calculate_level(user_data["xp"])
        user_data["level"] = new_level
        
        save_gamification(gamification)
        
        if new_level > old_level:
            return new_level
        return None


def calculate_level(total_xp: int) -> int:
    """
    Calculate level from total XP.
    Uses formula: level = floor(sqrt(xp / 100)) + 1
    """
    import math
    return int(math.sqrt(total_xp / 100)) + 1


def check_achievements(user_id: str, action_type: str, action_data: Dict) -> List[str]:
    """
    Check and unlock achievements based on user actions.
    
    Args:
        user_id: User ID
        action_type: Type of action (e.g., "first_question", "perfect_score", "study_streak")
        action_data: Action-specific data
        
    Returns:
        List of newly unlocked achievement IDs
    """
    with _gamification_lock:
        gamification = load_gamification()
        
        if user_id not in gamification:
            gamification[user_id] = {
                "xp": 0,
                "level": 1,
                "achievements": [],
                "study_streak": 0,
                "total_study_time": 0,
                "badges": []
            }
        
        user_data = gamification[user_id]
        unlocked = user_data.get("achievements", [])
        newly_unlocked = []
        
        # Achievement definitions
        achievements = {
            "first_question": {"name": "First Question", "condition": lambda d: d.get("question_count", 0) >= 1},
            "perfect_score": {"name": "Perfect Score", "condition": lambda d: d.get("accuracy", 0) >= 1.0},
            "study_streak_7": {"name": "Week Warrior", "condition": lambda d: d.get("streak", 0) >= 7},
            "study_streak_30": {"name": "Monthly Master", "condition": lambda d: d.get("streak", 0) >= 30},
            "master_topic": {"name": "Topic Master", "condition": lambda d: d.get("mastery_level", 0) >= 90},
            "speed_demon": {"name": "Speed Demon", "condition": lambda d: d.get("time_per_question", 0) < 30},
            "persistent": {"name": "Persistent", "condition": lambda d: d.get("total_questions", 0) >= 100},
            "explorer": {"name": "Explorer", "condition": lambda d: d.get("game_types_tried", 0) >= 5}
        }
        
        for achievement_id, achievement in achievements.items():
            if achievement_id not in unlocked:
                if achievement["condition"](action_data):
                    unlocked.append(achievement_id)
                    newly_unlocked.append(achievement_id)
        
        user_data["achievements"] = unlocked
        save_gamification(gamification)
        
        return newly_unlocked


def update_study_streak(user_id: str) -> int:
    """
    Update study streak for a user.
    
    Returns:
        Current streak count
    """
    with _gamification_lock:
        gamification = load_gamification()
        
        if user_id not in gamification:
            gamification[user_id] = {
                "xp": 0,
                "level": 1,
                "achievements": [],
                "study_streak": 0,
                "last_study_date": None,
                "total_study_time": 0,
                "badges": []
            }
        
        user_data = gamification[user_id]
        last_study = user_data.get("last_study_date")
        current_streak = user_data.get("study_streak", 0)
        
        now = datetime.utcnow().date()
        
        if last_study:
            try:
                last_date = datetime.fromisoformat(last_study).date()
                days_diff = (now - last_date).days
                
                if days_diff == 0:
                    # Same day, keep streak
                    pass
                elif days_diff == 1:
                    # Consecutive day, increment
                    current_streak += 1
                else:
                    # Streak broken
                    current_streak = 1
            except:
                current_streak = 1
        else:
            current_streak = 1
        
        user_data["study_streak"] = current_streak
        user_data["last_study_date"] = now.isoformat()
        
        save_gamification(gamification)
        
        return current_streak


def get_user_stats(user_id: str) -> Dict:
    """Get comprehensive gamification stats for a user."""
    gamification = load_gamification()
    
    if user_id not in gamification:
        return {
            "xp": 0,
            "level": 1,
            "achievements": [],
            "study_streak": 0,
            "total_study_time": 0,
            "badges": [],
            "rank": "Beginner"
        }
    
    user_data = gamification[user_id]
    level = user_data.get("level", 1)
    
    # Calculate rank based on level
    if level >= 50:
        rank = "Master"
    elif level >= 30:
        rank = "Expert"
    elif level >= 20:
        rank = "Advanced"
    elif level >= 10:
        rank = "Intermediate"
    else:
        rank = "Beginner"
    
    return {
        "xp": user_data.get("xp", 0),
        "level": level,
        "achievements": user_data.get("achievements", []),
        "study_streak": user_data.get("study_streak", 0),
        "total_study_time": user_data.get("total_study_time", 0),
        "badges": user_data.get("badges", []),
        "rank": rank
    }


# ==================== Reward System ====================

def load_user_rewards() -> Dict:
    """Load user rewards data from database (thread-safe read)."""
    with _rewards_lock:
        if not USER_REWARDS_DB.exists():
            return {}
        try:
            with open(USER_REWARDS_DB, 'r') as f:
                return json.load(f)
        except Exception as e:
            print(f"[DB] Error loading user rewards: {str(e)}")
            return {}


def save_user_rewards(rewards: Dict):
    """Save user rewards data to database (thread-safe write)."""
    with _rewards_lock:
        try:
            USER_REWARDS_DB.parent.mkdir(parents=True, exist_ok=True)
            with open(USER_REWARDS_DB, 'w') as f:
                json.dump(rewards, f, indent=2)
                f.flush()
                import os
                os.fsync(f.fileno())
        except Exception as e:
            print(f"[DB] Error saving user rewards: {str(e)}")
            raise


def update_user_coins(user_id: str, coin_amount: int, reason: str = "") -> int:
    """
    Update user's coin balance.
    
    Args:
        user_id: User ID
        coin_amount: Amount to add (can be negative)
        reason: Reason for the transaction
        
    Returns:
        New coin balance
    """
    with _rewards_lock:
        rewards = load_user_rewards()
        
        if user_id not in rewards:
            rewards[user_id] = {
                "coins": 0,
                "unlocked_items": [],
                "purchase_history": []
            }
        
        user_data = rewards[user_id]
        current_coins = user_data.get("coins", 0)
        new_balance = max(0, current_coins + coin_amount)  # Can't go below 0
        user_data["coins"] = new_balance
        
        # Log transaction
        if "purchase_history" not in user_data:
            user_data["purchase_history"] = []
        
        user_data["purchase_history"].append({
            "timestamp": datetime.utcnow().isoformat(),
            "amount": coin_amount,
            "reason": reason,
            "balance_after": new_balance
        })
        
        save_user_rewards(rewards)
        
        return new_balance


def get_shop_items() -> List[Dict]:
    """Get available shop items."""
    return [
        {"id": "theme_dark", "name": "Dark Theme", "price": 100, "category": "themes", "description": "Unlock dark theme"},
        {"id": "theme_colorful", "name": "Colorful Theme", "price": 150, "category": "themes", "description": "Unlock colorful theme"},
        {"id": "avatar_1", "name": "Avatar 1", "price": 50, "category": "avatars", "description": "Unlock avatar option 1"},
        {"id": "powerup_hint", "name": "Extra Hints", "price": 200, "category": "powerups", "description": "Get 5 extra hints"},
        {"id": "powerup_time", "name": "Time Extension", "price": 250, "category": "powerups", "description": "Get extra time in tests"},
        {"id": "game_unlock_rpg", "name": "RPG Game Mode", "price": 300, "category": "features", "description": "Unlock RPG game mode"}
    ]


def purchase_item(user_id: str, item_id: str) -> bool:
    """
    Purchase an item from the shop.
    
    Returns:
        True if purchase successful, False otherwise
    """
    with _rewards_lock:
        rewards = load_user_rewards()
        shop_items = get_shop_items()
        
        item = next((i for i in shop_items if i["id"] == item_id), None)
        if not item:
            return False
        
        if user_id not in rewards:
            rewards[user_id] = {
                "coins": 0,
                "unlocked_items": [],
                "purchase_history": []
            }
        
        user_data = rewards[user_id]
        
        # Check if already unlocked
        if item_id in user_data.get("unlocked_items", []):
            return False
        
        # Check coin balance
        if user_data.get("coins", 0) < item["price"]:
            return False
        
        # Deduct coins and unlock item
        user_data["coins"] -= item["price"]
        if "unlocked_items" not in user_data:
            user_data["unlocked_items"] = []
        user_data["unlocked_items"].append(item_id)
        
        # Log purchase
        if "purchase_history" not in user_data:
            user_data["purchase_history"] = []
        user_data["purchase_history"].append({
            "timestamp": datetime.utcnow().isoformat(),
            "item_id": item_id,
            "item_name": item["name"],
            "price": item["price"]
        })
        
        save_user_rewards(rewards)
        
        return True


def get_unlocked_items(user_id: str) -> List[str]:
    """Get list of unlocked item IDs for a user."""
    rewards = load_user_rewards()
    
    if user_id not in rewards:
        return []
    
    return rewards[user_id].get("unlocked_items", [])


def get_user_coins(user_id: str) -> int:
    """Get user's current coin balance."""
    rewards = load_user_rewards()
    
    if user_id not in rewards:
        return 0
    
    return rewards[user_id].get("coins", 0)


def award_coins_for_activity(user_id: str, activity_type: str, performance: Optional[float] = None) -> int:
    """
    Award coins to user based on activity completion.
    
    Args:
        user_id: User ID
        activity_type: Type of activity (e.g., "question_answered", "session_completed", "streak_milestone")
        performance: Optional performance score (0-1) to scale rewards
        
    Returns:
        Coins awarded
    """
    # Base rewards for different activities
    base_rewards = {
        "question_answered": 5,
        "question_correct": 10,
        "session_completed": 50,
        "streak_milestone": 100,
        "achievement_unlocked": 25,
        "game_completed": 30,
        "study_tool_created": 15
    }
    
    base_amount = base_rewards.get(activity_type, 10)
    
    # Scale by performance if provided
    if performance is not None:
        amount = int(base_amount * (0.5 + performance * 0.5))  # 50-100% of base
    else:
        amount = base_amount
    
    if amount > 0:
        update_user_coins(user_id, amount, f"Activity: {activity_type}")
    
    return amount

