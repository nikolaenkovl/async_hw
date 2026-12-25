import asyncio
import logging
from collections import Counter
from time import monotonic

import aiohttp

from .errors import CrawlerError, NetworkError, PermanentError, TransientError, classify

logger = logging.getLogger(__name__)


class RetryStrategy:
    def __init__(self, max_retries: int = 3, backoff_factor: float = 2.0,
                 retry_on: list = None, *, limits=None, factors=None):
        self.max_retries = max_retries
        self.retry_on = (TransientError, NetworkError) if retry_on is None else tuple(retry_on)
        self.limits = {TransientError: max_retries, NetworkError: max_retries, **(limits or {})}
        self.factors = {TransientError: backoff_factor, NetworkError: 2 * backoff_factor,
                        **(factors or {})}
        if min(max_retries, backoff_factor, *self.limits.values(), *self.factors.values()) < 0:
            raise ValueError("Лимиты и интервалы повторов должны быть неотрицательными")
        self.history = []
        self._successful = 0
        self._wait = 0.0
        self._retries = 0

    def record(self, url, error, attempt=1, delay=None):
        name = type(error).__name__
        self.history.append(dict(url=url, type=name, message=str(error), attempt=attempt,
                                 status=error.status, delay=delay))
        outcome = "неудача" if delay is None else f"повтор через {delay:.3f} с"
        logger.warning("%s %s попытка %d — %s, %s", name, url, attempt, error, outcome)

    def get_stats(self):
        return {
            "errors_by_type": dict(Counter(item["type"] for item in self.history)),
            "successful_retries": self._successful,
            "retries": self._retries,
            "average_retry_delay": self._wait / self._retries if self._retries else 0,
            "permanent_urls": sorted({item["url"] for item in self.history
                                      if item["type"] == PermanentError.__name__}),
        }

    async def execute_with_retry(self, coro, *args, **kwargs):
        url = str(kwargs.get("url", args[0] if args else getattr(coro, "__name__", "?")))
        counts = Counter()
        for attempt in range(1, self.max_retries + 2):
            logger.info("Попытка %d %s", attempt, url)
            try:
                result = await coro(*args, **kwargs)
            except (CrawlerError, aiohttp.ClientError, OSError, asyncio.TimeoutError) as exc:
                error = classify(exc)
                kind = type(error)
                limit = self.limits.get(kind, 0)
                if error.status == 500:
                    limit = min(limit, 2)
                if (kind not in (TransientError, NetworkError)
                        or not isinstance(error, self.retry_on)
                        or attempt > self.max_retries or counts[kind] >= limit):
                    self.record(url, error, attempt)
                    if error is exc:
                        raise
                    raise error from exc
                delay = self.factors[kind] * 2 ** (attempt - 1)
                if error.status == 429:
                    delay *= 2
                delay = max(delay, error.retry_after)
                self.record(url, error, attempt, delay)
                counts[kind] += 1
                start = monotonic()
                await asyncio.sleep(delay)
                self._wait += monotonic() - start
                self._retries += 1
            else:
                if attempt > 1:
                    self._successful += 1
                logger.info("Успех %s попытка %d", url, attempt)
                return result
