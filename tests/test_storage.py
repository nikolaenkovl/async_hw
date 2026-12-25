import asyncio
import csv
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import aiosqlite
from aiohttp import web
from aiohttp.test_utils import TestServer

from crawler import AsyncCrawler, CSVStorage, JSONStorage, SQLiteStorage


class StorageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.page = dict(url="https://example.org/", title='Книга, "том 1"\nЦена',
                         links=["/1", "/2"], metadata={"lang": "ru"},
                         crawled_at=datetime.now(timezone.utc), text="Тест",
                         content_type="text/html", status_code=200)

    async def test_json_concurrent_append(self):
        path = self.root / "pages.json"
        async with JSONStorage(path, indent=2) as store:
            await asyncio.gather(*(store.save(dict(self.page, id=i)) for i in range(20)))
        async with JSONStorage(path) as store:
            await store.save(self.page)
        rows = json.loads(path.read_text(encoding="utf-8"))
        self.assertCountEqual([row["id"] for row in rows[:-1]], range(20))
        self.assertEqual(rows[-1], dict(self.page, crawled_at=self.page["crawled_at"].isoformat()))

    async def test_json_lines(self):
        path = self.root / "pages.jsonl"
        async with JSONStorage(path) as store:
            for _ in range(3):
                await store.save(self.page)
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        self.assertEqual([row["title"] for row in rows], [self.page["title"]] * 3)

    async def test_csv_reopen(self):
        path = self.root / "pages.csv"
        for _ in range(2):
            async with CSVStorage(path, encoding="cp1251") as store:
                await store.save(self.page)
        with path.open(encoding="cp1251", newline="") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["title"], self.page["title"])
        self.assertEqual(json.loads(rows[0]["links"]), self.page["links"])

    async def test_batch_and_rollback(self):
        path = self.root / "pages.db"
        async with SQLiteStorage(path) as store:
            await store.init_db()
            with self.assertRaises(aiosqlite.IntegrityError):
                await store.save_many([self.page, dict(self.page, url=None)])
            await store.save_many([self.page, dict(self.page, url="https://example.org/2")])
        async with aiosqlite.connect(path) as db:
            rows = await db.execute_fetchall("SELECT title, metadata, status_code FROM pages")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0], (self.page["title"], json.dumps(self.page["metadata"]), 200))

    async def test_crawler_retries_and_failure(self):
        async def handler(request):
            return web.Response(text='<title>Пример</title><a href="/next">Далее</a>',
                                status=201, content_type="text/html")

        app = web.Application()
        app.router.add_get("/{path:.*}", handler)
        flaky, broken = AsyncMock(), AsyncMock()
        flaky.save.side_effect = [OSError("busy"), None, None, None]
        broken.save.side_effect = OSError("no space")
        path = self.root / "pages.json"
        async with TestServer(app) as server:
            url = str(server.make_url("/"))
            with self.assertLogs("crawler.client", level="WARNING"):
                async with AsyncCrawler(storage=[flaky, broken, JSONStorage(path)],
                                        storage_retries=1, respect_robots=False,
                                        requests_per_second=1000) as client:
                    pages = await client.crawl([url])
                    await client.fetch_and_parse(url)
        self.assertEqual(len(pages), 2)
        self.assertEqual(len(client.storage_errors), 3)
        self.assertEqual(flaky.save.await_count, 4)
        self.assertEqual(broken.save.await_count, 6)
        broken.close.assert_awaited_once()
        rows = json.loads(path.read_text())
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["status_code"], 201)
        self.assertEqual(rows[0]["content_type"], "text/html")
        self.assertIsNotNone(datetime.fromisoformat(rows[0]["crawled_at"]).tzinfo)
