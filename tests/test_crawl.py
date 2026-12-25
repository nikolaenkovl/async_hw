import asyncio
import unittest
from collections import Counter

from aiohttp import web
from aiohttp.test_utils import TestServer

from crawler import AsyncCrawler, CrawlerQueue, SemaphoreManager
from crawler.filters import URLFilter


class QueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_priority_and_stats(self):
        queue = CrawlerQueue()
        queue.add_url("z", 1)
        queue.add_url("a", 1)
        queue.add_url("b", 0)
        self.assertFalse(queue.add_url("z"))
        self.assertEqual(await queue.get_next(), "b")
        queue.mark_failed("b", "404")
        self.assertEqual(await queue.get_next(), "z")
        queue.mark_processed("z")
        self.assertFalse(queue.add_url("z"))
        self.assertEqual(await queue.get_next(), "a")
        self.assertIsNone(await queue.get_next())
        self.assertEqual(queue.get_stats(), dict(active=1, queued=0, failed=1, processed=1))

    async def test_limits(self):
        manager = SemaphoreManager(2, 1)
        peaks = []

        async def run(host):
            async with manager.slot("https://" + host):
                peaks.append(manager.active_tasks)
                self.assertEqual(manager.active_by_domain[host], 1)
                await asyncio.sleep(0.01)

        await asyncio.gather(*(run(host) for host in "aabc"))
        self.assertEqual(max(peaks), 2)
        self.assertEqual(manager.active_tasks, 0)

    def test_domains(self):
        other = "https://other.org/"
        for flag, expected in [(True, ""), (False, other)]:
            rules = URLFilter(["https://example.org"], flag, [], [])
            self.assertEqual(rules.normalize(other), expected)


class CrawlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hits = Counter()
        app = web.Application()
        app.router.add_get("/{path:.*}", self.page)
        self.server = TestServer(app)
        await self.server.start_server()
        self.root = str(self.server.make_url("/"))
        self.client = AsyncCrawler(respect_robots=False, requests_per_second=1000, max_depth=1, max_per_domain=1)

    async def asyncTearDown(self):
        await self.client.close()
        await self.server.close()

    async def page(self, request):
        self.hits[request.path] += 1
        if request.path == "/bad":
            raise web.HTTPNotFound()
        if request.path == "/out":
            raise web.HTTPFound("https://other.org/")
        links = ["/a", "/a#x", "/", "/b", "/bad", "/out"] if request.path == "/" else ["/deep"]
        html = "".join(f'<a href="{url}">link</a>' for url in links)
        return web.Response(text=html, content_type="text/html")

    async def test_depth_duplicates_and_errors(self):
        with self.assertLogs("crawler.client", level="INFO") as logs:
            pages = await self.client.crawl([self.root, self.root])
        self.assertIn("стр/с", logs.output[-1])
        self.assertEqual(len(pages), 3)
        self.assertEqual(self.hits, {p: 1 for p in ("/", "/a", "/b", "/bad", "/out")})
        self.assertEqual(self.client.depths[self.root + "a"], 1)
        self.assertEqual(len(self.client.visited_urls), 5)
        self.assertIn("404", self.client.failed_urls[self.root + "bad"])
        self.assertIn("фильтром", self.client.failed_urls[self.root + "out"])

    async def test_filters(self):
        pages = await self.client.crawl([self.root], include_patterns=[r"/[ab]?$"],
                                        exclude_patterns=["/b$"])
        self.assertEqual(set(pages), {self.root, self.root + "a"})
        self.assertEqual(set(self.hits), {"/", "/a"})

    async def test_budget_and_reset(self):
        await self.client.crawl([self.root], max_pages=2)
        self.assertEqual(len(self.client.visited_urls), 2)
        self.assertEqual(self.client.queue.get_stats()["queued"], 3)
        self.client.max_depth = 0
        await self.client.crawl([self.root])
        self.assertEqual(self.client.visited_urls, {self.root})
        self.assertEqual(self.client.queue.get_stats()["queued"], 0)
