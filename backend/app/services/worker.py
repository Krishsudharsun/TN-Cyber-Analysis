"""A single background thread with a queue. One failed item never stops the rest (NFR-08)."""
import logging
import queue
import threading
from collections.abc import Callable

log = logging.getLogger("worker")


class Worker:
    def __init__(self, name: str, process: Callable[[int], None]) -> None:
        self.name = name
        self.process = process
        self._queue: queue.Queue[int] = queue.Queue()
        self._queued: set[int] = set()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            try:
                self.process(item)
            except Exception:
                log.exception("%s failed for item %s", self.name, item)
            finally:
                with self._lock:
                    self._queued.discard(item)
                self._queue.task_done()

    def enqueue(self, items: list[int]) -> None:
        with self._lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True, name=self.name)
                self._thread.start()
            for item in items:
                if item not in self._queued:
                    self._queued.add(item)
                    self._queue.put(item)

    def wait_idle(self) -> None:
        self._queue.join()
