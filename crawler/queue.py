import heapq
from typing import Optional


class CrawlerQueue:
    """Очередь одного цикла событий. Меньшее число означает больший приоритет."""

    def __init__(self):
        self._pending = []
        self._seen = set()
        self._active = set()
        self._processed = 0
        self.failed_urls = {}

    def add_url(self, url: str, priority: int = 0) -> bool:
        if url in self._seen:
            return False
        self._seen.add(url)
        heapq.heappush(self._pending, (priority, len(self._seen), url))
        return True

    async def get_next(self) -> Optional[str]:
        if not self._pending:
            return None
        _, _, url = heapq.heappop(self._pending)
        self._active.add(url)
        return url

    def mark_processed(self, url: str) -> None:
        self._active.remove(url)
        self._processed += 1

    def mark_failed(self, url: str, error: str) -> None:
        self._active.remove(url)
        self.failed_urls[url] = error

    def get_stats(self) -> dict:
        return {
            "queued": len(self._pending),
            "active": len(self._active),
            "processed": self._processed,
            "failed": len(self.failed_urls),
        }
