import asyncio
import math
import random
from collections import defaultdict, deque
from time import monotonic


class RateLimiter:
    def __init__(self, requests_per_second: float = 1.0, per_domain: bool = True,
                 *, min_delay: float = 0, jitter: float = 0):
        if not all(map(math.isfinite, (requests_per_second, min_delay, jitter))):
            raise ValueError("Параметры скорости должны быть конечными")
        if requests_per_second <= 0 or min_delay < 0 or jitter < 0:
            raise ValueError("Скорость должна быть положительной, задержки неотрицательными")
        self.interval = max(1 / requests_per_second, min_delay)
        self.per_domain = per_domain
        self.jitter = jitter
        self._locks = defaultdict(asyncio.Lock)
        self._last = {}
        self._recent = deque()
        self._total_delay = 0.0
        self._requests = 0

    async def acquire(self, domain: str = None, *, crawl_delay: float = 0):
        key = domain if self.per_domain else None
        async with self._locks[key]:
            last = self._last.get(key)
            if last is not None:
                gap = max(self.interval, crawl_delay) + random.uniform(0, self.jitter)
                deadline = last + gap
                while monotonic() < deadline:
                    await asyncio.sleep(deadline - monotonic())
            now = monotonic()
            if last is not None:
                self._total_delay += now - last
            self._last[key] = now
            self._requests += 1
            self._recent.append(now)
            self._trim(now)

    def _trim(self, now):
        while self._recent and self._recent[0] <= now - 1:
            self._recent.popleft()

    def get_stats(self) -> dict:
        self._trim(monotonic())
        intervals = self._requests - len(self._last)
        return {
            "requests": self._requests,
            "requests_per_second": len(self._recent),
            "average_delay": self._total_delay / intervals if intervals else 0.0,
        }
