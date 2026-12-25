import asyncio
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from urllib.parse import urlsplit


class SemaphoreManager:
    def __init__(self, max_concurrent: int, max_per_domain: int):
        if min(max_concurrent, max_per_domain) < 1:
            raise ValueError("Лимиты запросов должны быть положительными")
        self._global = asyncio.Semaphore(max_concurrent)
        self._domains = defaultdict(lambda: asyncio.Semaphore(max_per_domain))
        self.active_by_domain = Counter()

    @property
    def active_tasks(self) -> int:
        return sum(self.active_by_domain.values())

    @asynccontextmanager
    async def slot(self, url: str):
        domain = urlsplit(url).hostname
        async with self._domains[domain], self._global:
            self.active_by_domain[domain] += 1
            try:
                yield
            finally:
                self.active_by_domain[domain] -= 1
                if not self.active_by_domain[domain]:
                    del self.active_by_domain[domain]
