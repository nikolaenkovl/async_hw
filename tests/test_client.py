import asyncio
import unittest
from time import perf_counter

from aiohttp import ClientTimeout, web
from aiohttp.test_utils import TestServer

from crawler import AsyncCrawler


class CrawlerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.active = self.peak = 0
        app = web.Application()
        app.router.add_get("/page/{id}", self.page)
        self.server = TestServer(app)
        await self.server.start_server()
        self.base = str(self.server.make_url("/"))
        self.client = AsyncCrawler(respect_robots=False, requests_per_second=1000, max_concurrent=2)

    async def asyncTearDown(self):
        await self.client.close()
        await self.server.close()

    async def page(self, request):
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(0.1)
            return web.Response(text=request.path)
        finally:
            self.active -= 1

    async def test_mixed_results(self):
        good = self.base + "page/1"
        missing = self.base + "missing"
        with self.assertLogs("crawler", level="WARNING") as logs:
            result = await self.client.fetch_urls([missing, good])
        self.assertEqual(result, {good: "/page/1", missing: ""})
        self.assertIn("404", logs.output[0])
        self.assertIn(missing, logs.output[0])

    async def test_timeout(self):
        self.client.timeout = ClientTimeout(sock_read=0.01)
        url = self.base + "page/1"
        self.assertEqual(await self.client.fetch_url(url), "")
        self.assertIn("Таймаут", self.client.statuses[url])

    async def test_connection_error(self):
        await self.server.close()
        self.assertEqual(await self.client.fetch_url(self.base), "")
        self.assertIn("ClientConnectorError", self.client.statuses[self.base])

    async def test_concurrency(self):
        urls = [self.base + f"page/{i}" for i in range(6)]
        start = perf_counter()
        sequential = [await self.client.fetch_url(url) for url in urls]
        middle = perf_counter()
        parallel = await self.client.fetch_urls(urls)
        end = perf_counter()
        self.assertEqual(list(parallel.values()), sequential)
        self.assertEqual(self.peak, 2)
        self.assertLess(end - middle, middle - start)

    async def test_close(self):
        async with self.client:
            await self.client.fetch_url(self.base + "page/1")
            session = self.client._session
        self.assertTrue(session.closed)

    async def test_fetch_and_parse(self):
        url = self.base + "page/2"
        data = await self.client.fetch_and_parse(url)
        self.assertEqual(data["url"], url)
        self.assertEqual(data["text"], "/page/2")
