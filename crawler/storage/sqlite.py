import asyncio
from datetime import datetime

import aiosqlite

from .base import DataStorage, serialize


class SQLiteStorage(DataStorage):
    def __init__(self, path):
        self.path = path
        self.db = None
        self.lock = asyncio.Lock()

    async def init_db(self):
        async with self.lock:
            await self._connect()

    async def _connect(self):
        if self.db is not None:
            return
        db = await aiosqlite.connect(self.path)
        try:
            await db.executescript("""
                CREATE TABLE IF NOT EXISTS pages (
                    id INTEGER PRIMARY KEY,
                    url TEXT NOT NULL, title TEXT, text TEXT, links TEXT, metadata TEXT,
                    crawled_at TEXT, status_code INTEGER, content_type TEXT, extra TEXT
                );
                CREATE INDEX IF NOT EXISTS pages_url ON pages(url);
                CREATE INDEX IF NOT EXISTS pages_date ON pages(crawled_at);
            """)
        except BaseException:
            await db.close()
            raise
        self.db = db

    @staticmethod
    def _row(data):
        row = dict(data)
        date = row.pop("crawled_at", None)
        return (row.pop("url"), row.pop("title", ""), row.pop("text", ""),
                serialize(row.pop("links", [])), serialize(row.pop("metadata", {})),
                date.isoformat() if isinstance(date, datetime) else date,
                row.pop("status_code", None), row.pop("content_type", None), serialize(row))

    async def save(self, data: dict):
        await self.save_many([data])

    async def save_many(self, pages):
        rows = await asyncio.to_thread(lambda: [self._row(page) for page in pages])
        async with self.lock:
            await self._connect()
            try:
                await self.db.executemany("""
                    INSERT INTO pages(url,title,text,links,metadata,crawled_at,status_code,content_type,extra)
                    VALUES (?,?,?,?,?,?,?,?,?)
                """, rows)
                await self.db.commit()
            except BaseException:
                await self.db.rollback()
                raise

    async def close(self):
        async with self.lock:
            if self.db is not None:
                await self.db.close()
                self.db = None
