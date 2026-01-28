"""
Background task queue for handling resource-intensive operations.
Uses asyncio to manage concurrent background tasks efficiently.
"""

import asyncio
import logging
from typing import Callable, Dict, Optional
from collections import deque
from datetime import datetime

logger = logging.getLogger(__name__)

class BackgroundTaskQueue:
    """Manages background tasks with concurrency limits."""
    
    def __init__(self, max_concurrent: int = 5):
        """
        Initialize task queue.
        
        Args:
            max_concurrent: Maximum number of concurrent tasks
        """
        self.max_concurrent = max_concurrent
        self.running_tasks: Dict[str, asyncio.Task] = {}
        self.pending_queue: deque = deque()
        self.semaphore = asyncio.Semaphore(max_concurrent)
        self.task_counter = 0
        
    async def add_task(
        self,
        task_id: str,
        coro: Callable,
        *args,
        **kwargs
    ) -> None:
        """
        Add a task to the queue.
        
        Args:
            task_id: Unique identifier for the task
            coro: Coroutine function to execute
            *args: Positional arguments for the coroutine
            **kwargs: Keyword arguments for the coroutine
        """
        if task_id in self.running_tasks:
            print(f"[TASK QUEUE] Task {task_id} already running, skipping")
            logger.warning(f"Task {task_id} already running, skipping")
            return
            
        # Add to queue
        self.pending_queue.append((task_id, coro, args, kwargs))
        print(f"[TASK QUEUE] Task {task_id} added to queue (queue size: {len(self.pending_queue)}, running: {len(self.running_tasks)})")
        logger.info(f"Task {task_id} added to queue (queue size: {len(self.pending_queue)})")
        
        # Start processing if not at capacity
        asyncio.create_task(self._process_queue())
    
    async def _process_queue(self):
        """Process pending tasks from the queue."""
        print(f"[TASK QUEUE] _process_queue called (pending: {len(self.pending_queue)}, running: {len(self.running_tasks)})")
        while self.pending_queue and len(self.running_tasks) < self.max_concurrent:
            task_id, coro, args, kwargs = self.pending_queue.popleft()
            
            print(f"[TASK QUEUE] Starting task {task_id}...")
            
            # Acquire semaphore
            await self.semaphore.acquire()
            
            # Create and track task
            task = asyncio.create_task(self._execute_task(task_id, coro, args, kwargs))
            self.running_tasks[task_id] = task
            
            print(f"[TASK QUEUE] Started task {task_id} ({len(self.running_tasks)}/{self.max_concurrent} running)")
            logger.info(f"Started task {task_id} ({len(self.running_tasks)}/{self.max_concurrent} running)")
    
    async def _execute_task(
        self,
        task_id: str,
        coro: Callable,
        args: tuple,
        kwargs: dict
    ):
        """Execute a single task."""
        print(f"[TASK QUEUE] _execute_task starting for {task_id}")
        try:
            start_time = datetime.now()
            print(f"[TASK QUEUE] Calling coroutine {coro.__name__} with args={args}, kwargs={kwargs}")
            await coro(*args, **kwargs)
            duration = (datetime.now() - start_time).total_seconds()
            print(f"[TASK QUEUE] Task {task_id} completed in {duration:.2f}s")
            logger.info(f"Task {task_id} completed in {duration:.2f}s")
        except Exception as e:
            print(f"[TASK QUEUE] Task {task_id} failed: {e}")
            import traceback
            print(f"[TASK QUEUE] Traceback:\n{traceback.format_exc()}")
            logger.error(f"Task {task_id} failed: {e}", exc_info=True)
        finally:
            # Release semaphore and remove from running tasks
            self.semaphore.release()
            self.running_tasks.pop(task_id, None)
            print(f"[TASK QUEUE] Task {task_id} cleaned up (running: {len(self.running_tasks)})")
            
            # Process next task in queue
            if self.pending_queue:
                asyncio.create_task(self._process_queue())
    
    def get_status(self) -> Dict:
        """Get current queue status."""
        return {
            "running": len(self.running_tasks),
            "pending": len(self.pending_queue),
            "max_concurrent": self.max_concurrent
        }

    def cancel_tasks_for_session(self, user_id: str, session_id: str) -> int:
        """
        Best-effort cancellation for all tasks associated with a given session.
        
        This will:
        - Cancel any running asyncio.Tasks whose task_id starts with the user/session prefix
        - Remove any pending tasks in the queue for that user/session
        
        Returns:
            The total number of tasks (running + pending) that were marked for cancellation.
        """
        prefix = f"{user_id}_{session_id}_"
        cancelled = 0

        # Cancel running tasks
        for task_id, task in list(self.running_tasks.items()):
            if task_id.startswith(prefix):
                if not task.done():
                    logger.info(f"Cancel requested for running task {task_id}")
                    task.cancel()
                    cancelled += 1

        # Filter out pending tasks for this session
        if self.pending_queue:
            new_queue: deque = deque()
            for task_id, coro, args, kwargs in self.pending_queue:
                if task_id.startswith(prefix):
                    logger.info(f"Removing pending task {task_id} from queue due to cancel request")
                    cancelled += 1
                    continue
                new_queue.append((task_id, coro, args, kwargs))
            self.pending_queue = new_queue

        logger.info(f"Cancel request for session {session_id} (user {user_id}) affected {cancelled} task(s)")
        return cancelled

# Global task queue instance
_task_queue: Optional[BackgroundTaskQueue] = None

def get_task_queue() -> BackgroundTaskQueue:
    """Get or create the global task queue."""
    global _task_queue
    if _task_queue is None:
        _task_queue = BackgroundTaskQueue(max_concurrent=10)  # Allow up to 10 concurrent background tasks
    return _task_queue
