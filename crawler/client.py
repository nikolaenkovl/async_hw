import asyncio
import logging
from time import perf_counter
from urllib.parse import urljoin, urlsplit
from datetime import datetime, timezone
from typing import Optional, Union

from .stats import CrawlerStats
from .storage import DataStorage

import aiohttp

from .errors import CrawlerError, ParseError, PermanentError
from .retry import RetryStrategy
from .rate_limiter import RateLimiter
from .robots import RobotsParser
from .filters import URLFilter
from .queue import CrawlerQueue
from .semaphores import SemaphoreManager
from .parser import HTMLParser

logger = logging.getLogger(__name__)


class AsyncCrawler:
    def __init__(
        self, max_concurrent: int = 10, max_depth: int = 2, max_per_domain: int = 5,
        *, requests_per_second: float = 1.0, per_domain: bool = True,
        respect_robots: bool = True, min_delay: float = 0, jitter: float = 0,
        user_agent: str = "AsyncCrawler/1.0", max_retries: int = 2,
        backoff_factor: float = 0.5, retry_strategy: Optional[RetryStrategy] = None,
        connect_timeout: float = 5, read_timeout: float = 10, total_timeout: float = 30,
        timeout_multiplier: float = 1.5,
        storage: Optional[Union[DataStorage, list[DataStorage]]] = None,
        storage_retries: int = 2,
    ):
        if storage_retries < 0:
            raise ValueError("Число повторов записи должно быть неотрицательным")
        self.stats = CrawlerStats()
        self.storage = storage
        self._stores = storage if isinstance(storage, list) else ([] if storage is None else [storage])
        self.storage_retries = storage_retries
        self.storage_errors = []
        if timeout_multiplier < 1:
            raise ValueError("Множитель таймаута должен быть не меньше 1")
        self.timeout_multiplier = timeout_multiplier
        self.retry_strategy = retry_strategy or RetryStrategy(max_retries, backoff_factor)
        self.user_agent = user_agent
        self.respect_robots = respect_robots
        self.rate_limiter = RateLimiter(requests_per_second, per_domain,
                                        min_delay=min_delay, jitter=jitter)
        self.robots = RobotsParser(self._load_robots)
        self.blocked_urls = set()
        if max_depth < 0:
            raise ValueError("max_depth не может быть отрицательным")
        self.parser = HTMLParser()
        self._limit = max_concurrent
        self.max_depth = max_depth
        self.semaphores = SemaphoreManager(max_concurrent, max_per_domain)
        self._reset_crawl()
        self._session: Optional[aiohttp.ClientSession] = None
        self.timeout = aiohttp.ClientTimeout(total=total_timeout, connect=connect_timeout,
                                             sock_read=read_timeout)
        self.statuses: dict[str, str] = {}

    async def fetch_url(self, url: str) -> str:
        """Возвращает текст страницы или пустую строку при ошибке."""
        body, _, _ = await self._download(url)
        return body if body is not None else ""

    def get_stats(self) -> dict:
        return {**self.retry_strategy.get_stats(), **self.rate_limiter.get_stats(), "blocked": len(self.blocked_urls)}

    async def _load_robots(self, url):
        status, body, _, _, _ = await self._request(url, robots=True)
        return status, body

    async def _request(self, url, *, robots=False, delay=0):
        multiplier = 1.0

        async def request_once(url):
            nonlocal multiplier
            base = self.timeout
            timeout = aiohttp.ClientTimeout(
                total=base.total * multiplier if base.total else None,
                connect=base.connect * multiplier if base.connect else None,
                sock_read=base.sock_read * multiplier if base.sock_read else None,
                sock_connect=base.sock_connect * multiplier if base.sock_connect else None,
            )
            multiplier *= self.timeout_multiplier
            async with self.semaphores.slot(url):
                if self._session is None:
                    self._session = aiohttp.ClientSession(
                        connector=aiohttp.TCPConnector(limit=self._limit),
                        timeout=self.timeout,
                        headers={"User-Agent": self.user_agent},
                    )
                await self.rate_limiter.acquire(urlsplit(url).hostname, crawl_delay=delay)
                logger.info("Начало загрузки %s", url)
                self.stats.requests += 1
                async with self._session.get(url, allow_redirects=False, timeout=timeout) as response:
                    self.stats.status_codes[response.status] += 1
                    if not robots or response.status not in (401, 403, 404, 410):
                        response.raise_for_status()
                    body = await response.text(errors="replace")
                    if response.status < 400:
                        self.stats.successful_requests += 1
                    return (response.status, body, str(response.url),
                            response.headers.get("Location"), response.content_type)

        return await self.retry_strategy.execute_with_retry(request_once, url)

    async def _download(self, url, filters=None):
        current = url
        try:
            for _ in range(10):
                delay = 0
                if self.respect_robots:
                    await self.robots.fetch_robots(current)
                    if not self.robots.can_fetch(current, self.user_agent):
                        self.blocked_urls.add(current)
                        raise ValueError(f"Запрещено robots.txt — {current}")
                    delay = self.robots.get_crawl_delay(self.user_agent, url=current)
                status, body, final_url, location, content_type = await self._request(current, delay=delay)
                if location and status in (301, 302, 303, 307, 308):
                    current = urljoin(final_url, location)
                    if filters:
                        current = filters.normalize(current)
                        if not current:
                            raise ValueError("Перенаправление запрещено фильтром")
                    continue
                self.statuses[url] = f"HTTP {status}"
                logger.info("Загружено %s HTTP %s", current, status)
                return body, final_url, (status, content_type)
            raise ValueError("Слишком много перенаправлений")
        except CrawlerError as exc:
            error = f"{type(exc).__name__}: {exc}"
        except ValueError as exc:
            failure = PermanentError(str(exc))
            self.retry_strategy.record(current, failure)
            error = f"PermanentError: {failure}"

        self.statuses[url] = error
        logger.warning("Ошибка загрузки %s — %s", url, error)
        return None, current, None

    async def fetch_urls(self, urls: list[str]) -> dict[str, str]:
        unique = list(dict.fromkeys(urls))
        bodies = await asyncio.gather(*(self.fetch_url(url) for url in unique))
        return dict(zip(unique, bodies))

    async def _save(self, store, record):
        for attempt in range(self.storage_retries + 1):
            try:
                await store.save(record)
                return
            except Exception as exc:
                name = type(store).__name__
                logger.warning("Запись %s в %s, попытка %d — %s",
                               record["url"], name, attempt + 1, exc)
                if attempt == self.storage_retries:
                    self.storage_errors.append(dict(url=record["url"], storage=name, error=str(exc)))
                    return
                await asyncio.sleep(0.1 * 2 ** attempt)

    async def _parse_page(self, html, url, final_url, info):
        data = await self.parser.parse_html(html or "", final_url)
        data["url"] = url
        for message in data.get("parse_errors", []):
            self.retry_strategy.record(url, ParseError(message))
        if self._stores and info is not None:
            status, content_type = info
            record = dict(data, crawled_at=datetime.now(timezone.utc), status_code=status,
                          content_type=content_type, parse_errors=data.get("parse_errors", []))
            await asyncio.gather(*(self._save(store, record) for store in self._stores))
        return data

    async def fetch_and_parse(self, url: str) -> dict:
        html, final_url, info = await self._download(url)
        return await self._parse_page(html, url, final_url, info)

    def _reset_crawl(self):
        self.queue = CrawlerQueue()
        self.visited_urls = set()
        self.processed_urls = {}
        self.failed_urls = self.queue.failed_urls
        self.depths = {}

    async def crawl(self, start_urls: list[str], max_pages: int = 100,
                    same_domain_only: bool = True, include_patterns=None,
                    exclude_patterns=None) -> dict:
        self.stats = CrawlerStats()
        return await self._crawl(start_urls, max_pages, same_domain_only, include_patterns, exclude_patterns)

    async def _crawl(self, start_urls, max_pages, same_domain_only, include_patterns, exclude_patterns):
        if max_pages < 0:
            raise ValueError("max_pages не может быть отрицательным")
        filters = URLFilter(start_urls, same_domain_only, include_patterns, exclude_patterns)
        self._reset_crawl()

        def enqueue(link, depth):
            url = filters.normalize(link)
            if url and self.queue.add_url(url, priority=depth):
                self.depths[url] = depth

        async def worker(jobs):
            for _ in jobs:
                url = await self.queue.get_next()
                if url is None:
                    return
                self.visited_urls.add(url)
                depth = self.depths[url]
                try:
                    html, final_url, info = await self._download(url, filters)
                    if html is None:
                        self.queue.mark_failed(url, self.statuses[url])
                    else:
                        data = await self._parse_page(html, url, final_url, info)
                        if depth < self.max_depth:
                            for link in data["links"]:
                                enqueue(link, depth + 1)
                        self.processed_urls[url] = data
                        self.queue.mark_processed(url)
                except Exception as exc:
                    logger.exception("Ошибка обработки %s", url)
                    self.queue.mark_failed(url, str(exc))

                self.stats.record(url, url in self.processed_urls)
                self._progress(max_pages)

        for url in start_urls:
            enqueue(url, 0)
        # Общий итератор выдаёт ровно столько заданий, сколько было на этом уровне.
        while len(self.visited_urls) < max_pages:
            count = min(self.queue.get_stats()["queued"], max_pages - len(self.visited_urls))
            if not count:
                break
            jobs = iter(range(count))
            await asyncio.gather(*(worker(jobs) for _ in range(min(count, self._limit))))
        self.stats.finish()
        return self.processed_urls

    def _progress(self, max_pages):
        if not logger.isEnabledFor(logging.INFO):
            return
        stats = self.queue.get_stats()
        done = stats["processed"] + stats["failed"]
        target = min(max_pages, done + stats["queued"] + stats["active"])
        speed = done / max(perf_counter() - self.stats.started, 1e-9)
        logger.info("%.1f%% | обработано %d/%d | очередь %d | активно %d | ошибок %d | "
                    "%.2f стр/с | осталось ~%.1f с", 100 * done / target, done, target,
                    stats["queued"], stats["active"], stats["failed"], len(self.stats.recent),
                    (target - done) / speed)

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None
        for store in self._stores:
            try:
                await store.close()
            except Exception as exc:
                logger.exception("Ошибка закрытия %s", type(store).__name__)
                self.storage_errors.append(dict(url=None, storage=type(store).__name__, error=str(exc)))

    async def __aenter__(self) -> "AsyncCrawler":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()
