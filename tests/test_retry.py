import asyncio
import unittest
from collections import Counter
from unittest.mock import AsyncMock, call, patch

from aiohttp import web
from aiohttp.test_utils import TestServer

from crawler import AsyncCrawler, NetworkError, PermanentError, RetryStrategy, TransientError


class StrategyTests(unittest.IsolatedAsyncioTestCase):
    async def test_backoff(self):
        strategy = RetryStrategy()
        operation = AsyncMock(side_effect=[TransientError(), asyncio.TimeoutError(),
                                           TransientError(), "ok"])
        with patch("crawler.retry.asyncio.sleep", new_callable=AsyncMock) as sleep:
            self.assertEqual(await strategy.execute_with_retry(operation, "url"), "ok")
            self.assertEqual(sleep.await_args_list, [call(2), call(4), call(8)])
        self.assertEqual(strategy.get_stats()["successful_retries"], 1)

    async def test_network_limit(self):
        strategy = RetryStrategy(limits={NetworkError: 1}, factors={NetworkError: 0.01})
        operation = AsyncMock(side_effect=ConnectionRefusedError())
        with self.assertRaises(NetworkError):
            await strategy.execute_with_retry(operation)
        self.assertEqual(operation.await_count, 2)
        self.assertEqual(strategy.history[0]["delay"], 0.01)
        self.assertEqual(strategy.get_stats()["errors_by_type"], {"NetworkError": 2})

    async def test_retry_filter(self):
        for error in (PermanentError(), NetworkError()):
            operation = AsyncMock(side_effect=error)
            with self.assertRaises(type(error)):
                await RetryStrategy(retry_on=[TransientError, PermanentError]).execute_with_retry(operation)
            self.assertEqual(operation.await_count, 1)


class ClientRetryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hits = Counter()
        app = web.Application()
        app.router.add_get("/{path}", self.page)
        self.server = TestServer(app)
        await self.server.start_server()
        self.root = str(self.server.make_url("/"))
        self.strategy = RetryStrategy(3, 0.01)
        self.client = AsyncCrawler(retry_strategy=self.strategy, respect_robots=False,
                                   requests_per_second=1000, read_timeout=0.05,
                                   timeout_multiplier=4)

    async def asyncTearDown(self):
        await self.client.close()
        await self.server.close()

    async def page(self, request):
        path = request.path
        self.hits[path] += 1
        if path == "/slow":
            await asyncio.sleep(0.09)
        elif path in ("/503", "/429") and self.hits[path] == 1:
            return web.Response(status=int(path[1:]), headers={"Retry-After": "1"})
        elif path in ("/404", "/403", "/401", "/500"):
            return web.Response(status=int(path[1:]))
        return web.Response(text="ok")

    async def test_timeout_growth(self):
        self.assertEqual(await self.client.fetch_url(self.root + "slow"), "ok")
        self.assertEqual(self.hits["/slow"], 2)
        self.assertIn("Таймаут", self.strategy.history[0]["message"])

    async def test_http_and_stats(self):
        urls = [self.root + code for code in ("503", "429", "404", "401", "403", "500")]
        pages = await self.client.fetch_urls(urls)
        self.assertEqual([pages[url] for url in urls], ["ok", "ok", "", "", "", ""])
        self.assertEqual(self.hits, {"/503": 2, "/429": 2, "/404": 1, "/401": 1, "/403": 1, "/500": 3})
        stats = self.client.get_stats()
        self.assertEqual(stats["errors_by_type"], {"TransientError": 5, "PermanentError": 3})
        self.assertEqual(stats["successful_retries"], 2)
        self.assertEqual(stats["retries"], 4)
        self.assertGreaterEqual(stats["average_retry_delay"], 0.5)
        self.assertCountEqual(stats["permanent_urls"], urls[2:5])

    async def test_parse_failure(self):
        with patch.object(self.client.parser, "extract_tables", side_effect=ValueError("table")):
            with self.assertLogs("crawler", level="WARNING"):
                data = await self.client.fetch_and_parse(self.root + "page")
        self.assertEqual(data["text"], "ok")
        self.assertEqual(self.hits["/page"], 1)
        self.assertEqual(self.strategy.get_stats()["errors_by_type"], {"ParseError": 1})
