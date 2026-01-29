import unittest
import tempfile
from pathlib import Path


import lucidpie.database as db


class TestStreamLock(unittest.TestCase):
    def test_acquire_release_stream_lock(self):
        with tempfile.TemporaryDirectory() as td:
            # Redirect DB paths to an isolated temp folder
            old_db_dir = db.DB_DIR
            old_gen_db = db.GENERATIONS_DB
            try:
                db.DB_DIR = Path(td)
                db.GENERATIONS_DB = Path(td) / "generations.json"

                user_id = "u1"
                session_id = "s1"
                db.create_generation(user_id, "LucidNotes", [], 10, "", session_id, source="editor")

                owner1 = "owner1"
                owner2 = "owner2"
                self.assertTrue(db.acquire_stream_lock(user_id, session_id, owner1, ttl_seconds=600))
                self.assertFalse(db.acquire_stream_lock(user_id, session_id, owner2, ttl_seconds=600))
                self.assertTrue(db.release_stream_lock(user_id, session_id, owner1))
                self.assertTrue(db.acquire_stream_lock(user_id, session_id, owner2, ttl_seconds=600))
            finally:
                db.DB_DIR = old_db_dir
                db.GENERATIONS_DB = old_gen_db


if __name__ == "__main__":
    unittest.main()

