"""A first-come, first-served lock for the dictation pipeline.

`threading.Lock` makes no promise about who goes next when several threads are waiting, so
ten phone requests fired at once (or a phone request and a desktop dictation) could be served
in any order and an unlucky one could wait behind requests that arrived after it. This lock
hands itself over strictly in arrival order. It is a drop-in for the parts of `threading.Lock`
LocalFlow uses: `acquire(blocking=True, timeout=-1)`, `release()`, `locked()` and `with`.
"""
from __future__ import annotations

import collections
import threading
import time


class FairLock:
    def __init__(self) -> None:
        self._cond = threading.Condition(threading.Lock())
        self._queue: collections.deque[object] = collections.deque()
        self._held = False
        self.held_since = 0.0  # monotonic time the current holder got the lock (0 = free)

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        me = object()
        with self._cond:
            if not self._held and not self._queue:
                self._held = True
                self.held_since = time.monotonic()
                return True
            if not blocking:
                return False
            self._queue.append(me)
            deadline = None if timeout is None or timeout < 0 else time.monotonic() + timeout
            try:
                while self._held or self._queue[0] is not me:
                    if deadline is None:
                        self._cond.wait()
                    else:
                        left = deadline - time.monotonic()
                        if left <= 0:
                            return False
                        self._cond.wait(left)
                self._queue.popleft()
                self._held = True
                self.held_since = time.monotonic()
                return True
            finally:
                if me in self._queue:
                    # gave up (timeout): leave the line and let the next one in
                    self._queue.remove(me)
                    self._cond.notify_all()

    def release(self) -> None:
        with self._cond:
            if not self._held:
                raise RuntimeError("release unlocked FairLock")
            self._held = False
            self.held_since = 0.0
            self._cond.notify_all()

    def locked(self) -> bool:
        return self._held

    def waiting(self) -> int:
        """How many threads are queued for the lock right now."""
        return len(self._queue)

    def __enter__(self) -> "FairLock":
        self.acquire()
        return self

    def __exit__(self, *exc) -> None:
        self.release()
