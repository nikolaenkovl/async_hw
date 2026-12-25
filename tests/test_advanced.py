import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer

from crawler import AdvancedCrawler, CrawlerStats, SitemapParser
from examples.day7 import page


class AdvancedTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        app = web.Application()
        app.router.add_get("/{path:.*}", page)
        self.server = TestServer(app)
        await self.server.start_server()
        self.url = str(self.server.make_url("/index.xml"))
        self.config = self.folder / "config.json"
        self.config.write_text(json.dumps(dict(sitemaps=[self.url], rate_limit=100,
                                               log_file=str(self.folder / "log.txt"))))

    async def asyncTearDown(self):
        await self.server.close()

    async def test_integrated(self):
        async with AdvancedCrawler.from_config(self.config) as crawler:
            pages = await crawler.crawl()
            stats = crawler.get_stats()
            self.assertEqual(len(pages), 2)
            self.assertEqual(stats["total_pages"], 4)
            self.assertEqual(stats["failed"], 2)
            self.assertEqual(stats["blocked"], 1)
            self.assertEqual(stats["successful_requests"], 5)
            self.assertEqual(stats["failed_requests"], 1)
            self.assertEqual(stats["status_codes"], {200: 5, 404: 1})
            self.assertEqual(stats["top_domains"], {"127.0.0.1": 4})
            self.assertEqual(stats["duration_seconds"], crawler.get_stats()["duration_seconds"])
        logs = [json.loads(line) for line in (self.folder / "log.txt").read_text().splitlines()]
        self.assertTrue(any("100.0%" in line["message"] for line in logs))

    async def test_cli(self):
        output = self.folder / "pages.json"
        report = self.folder / "report.html"
        stats = self.folder / "stats.json"
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "crawler", "--config", str(self.config),
            "--output", str(output), "--max-pages", "1", "--report", str(report),
            "--stats", str(stats), "--log-level", "WARNING",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, err = await proc.communicate()
        self.assertEqual(proc.returncode, 0, err)
        self.assertEqual(json.loads(out), json.loads(stats.read_text()))
        self.assertEqual(len(json.loads(output.read_text())), 1)
        self.assertIn("<meter", report.read_text())


class SitemapTests(unittest.IsolatedAsyncioTestCase):
    async def test_cycle_namespaces_duplicates(self):
        seen = []

        async def load(url):
            seen.append(url)
            if url.endswith("/a"):
                return "<sitemapindex><sitemap><loc>/b</loc></sitemap></sitemapindex>"
            if url.endswith("/b"):
                return """<sitemapindex><sitemap><loc>/a</loc></sitemap>
                <sitemap><loc>/c</loc></sitemap></sitemapindex>"""
            return """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
            <url><loc>/one</loc></url><url><loc>/one</loc></url></urlset>"""

        urls = await SitemapParser(load).fetch_sitemap("https://example.org/a")
        self.assertEqual(urls, ["https://example.org/one"])
        self.assertEqual(len(seen), 3)

    def test_empty_stats(self):
        stats = CrawlerStats()
        stats.finish()
        self.assertEqual(stats.get_stats()["pages_per_second"], 0)
