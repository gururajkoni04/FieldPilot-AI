import asyncio
import threading
from functools import lru_cache

from .config import get_settings
from .store import FirestoreStore, MemoryStore, Store


class EventBus:
    """In-process pub/sub for live UI updates. Single-instance only; use Firestore listeners/Pub/Sub when scaling out."""

    def __init__(self):
        self._subs: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()
        self._lock = threading.Lock()

    def subscribe(self):
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        item = (asyncio.get_running_loop(), q)
        with self._lock:
            self._subs.add(item)
        return item

    def unsubscribe(self, item):
        with self._lock:
            self._subs.discard(item)

    def publish(self, event: dict):
        with self._lock:
            subs = list(self._subs)
        for loop, q in subs:
            def put(q=q):
                if not q.full():
                    q.put_nowait(event)
            try:
                loop.call_soon_threadsafe(put)
            except RuntimeError:
                pass


bus = EventBus()


@lru_cache
def build_store() -> Store:
    s = get_settings()
    if s.data_backend == "firestore":
        return FirestoreStore(s.google_cloud_project, s.firestore_database)
    return MemoryStore(s.dev_data_file)
