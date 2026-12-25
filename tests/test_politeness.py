import asyncio
import unittest
from time import monotonic
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestServer

from crawler import AsyncCrawler, RateLimiter, RobotsParser


class RateTests(unittest.IsolatedAsyncioTestCase):
    async def test_same_host(self):
        limiter = RateLimiter(50)
        await asyncio.gather(*(limiter.acquire("a") for _ in range(3)))
        self.assertGreaterEqual(limiter.get_stats()["average_delay"], 0.02)

    async def test_independent_hosts(self):
        limiter = RateLimiter(1)
        await limiter.acquire("a")
        await asyncio.wait_for(limiter.acquire("b"), 0.3)
        self.assertEqual(limiter.get_stats()["average_delay"], 0)

    async def test_global_min_delay_and_jitter(self):
        limiter = RateLimiter(100, per_domain=False, min_delay=0.03, jitter=0.02)
        with patch("crawler.rate_limiter.random.uniform", return_value=0.02):
            await limiter.acquire("a")
            await limiter.acquire("b")
        self.assertGreaterEqual(limiter.get_stats()["average_delay"], 0.05)


class RobotsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hits = []
        app = web.Application()
        app.router.add_get("/{path:.*}", self.page)
        self.server = TestServer(app)
        await self.server.start_server()
        self.root = str(self.server.make_url("/"))
        self.client = AsyncCrawler(user_agent="MyBot/1.0", requests_per_second=100,
                                   backoff_factor=0.06)

    async def asyncTearDown(self):
        await self.client.close()
        await self.server.close()

    async def page(self, request):
        self.hits.append((request.path, monotonic(), request.headers["User-Agent"]))
        if request.path == "/robots.txt":
            return web.Response(text="""User-agent: *
Disallow: /other

User-agent: MyBot
Disallow: /private
Allow: /private/open
Crawl-delay: 0.04
""")
        if request.path == "/redirect":
            raise web.HTTPFound("/private")
        if request.path == "/retry" and len(self.hits) < 4:
            raise web.HTTPServiceUnavailable()
        return web.Response(text="ok")

    async def test_parser(self):
        parser = RobotsParser()
        await parser.fetch_robots(self.root)
        self.assertFalse(parser.can_fetch(self.root + "other"))
        self.assertTrue(parser.can_fetch(self.root + "private/open", "MyBot"))
        self.assertFalse(parser.can_fetch(self.root + "private", "MyBot"))
        self.assertEqual(parser.get_crawl_delay("MyBot"), 0.04)

    async def test_cache_block_redirect_and_delay(self):
        urls = [self.root + name for name in ("a", "b", "private", "redirect")]
        with self.assertLogs("crawler.client", level="WARNING") as logs:
            results = await self.client.fetch_urls(urls)
        self.assertIn("robots.txt", str(logs.output))
        self.assertEqual(results[urls[2]], "")
        self.assertEqual(results[urls[3]], "")
        self.assertCountEqual([h[0] for h in self.hits], ["/robots.txt", "/a", "/b", "/redirect"])
        self.assertTrue(all(h[2] == "MyBot/1.0" for h in self.hits))
        for first, second in zip(self.hits, self.hits[1:]):
            self.assertGreaterEqual(second[1] - first[1], 0.03)
        self.assertEqual(self.client.get_stats()["blocked"], 1)
        self.assertEqual(self.client.get_stats()["requests"], 4)

    async def test_backoff(self):
        self.assertEqual(await self.client.fetch_url(self.root + "retry"), "ok")
        times = [h[1] for h in self.hits if h[0] == "/retry"]
        self.assertEqual(len(times), 3)
        self.assertGreaterEqual(times[1] - times[0], 0.06)
        self.assertGreaterEqual(times[2] - times[1], 0.12)
