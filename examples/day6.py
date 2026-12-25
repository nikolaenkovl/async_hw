import asyncio
import csv
import io
import json
from pathlib import Path
from tempfile import mkdtemp

import aiofiles
import aiosqlite
from aiohttp import web

from crawler import AsyncCrawler, CSVStorage, JSONStorage, SQLiteStorage


async def page(request):
    if request.path == "/robots.txt":
        return web.Response(text="User-agent: *\nAllow: /")
    title = {"/": "Каталог", "/books": "Книги", "/courses": "Курсы"}[request.path]
    html = f"""<title>{title}</title><main><h1>{title}</h1>
        <a href="/books">Книги</a><a href="/courses">Курсы</a></main>"""
    return web.Response(text=html, content_type="text/html")


async def show_results(folder):
    async with aiofiles.open(folder / "pages.json", encoding="utf-8") as file:
        pages = json.loads(await file.read())
    async with aiofiles.open(folder / "pages.csv", encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(io.StringIO(await file.read())))
    async with aiosqlite.connect(folder / "pages.db") as db:
        records = await db.execute_fetchall("SELECT url,title FROM pages ORDER BY id")
    print(f"JSON — {len(pages)}, CSV — {len(rows)}, SQLite — {len(records)}")
    for url, title in records:
        print(title, url)
    print(f"Результаты в {folder}")


async def main():
    root = Path("data/day6")
    await asyncio.to_thread(root.mkdir, parents=True, exist_ok=True)
    folder = Path(await asyncio.to_thread(mkdtemp, dir=root, prefix="run-"))
    stores = [JSONStorage(folder / "pages.json", indent=2),
              CSVStorage(folder / "pages.csv"), SQLiteStorage(folder / "pages.db")]
    app = web.Application()
    app.router.add_get("/{path:.*}", page)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        url = f"http://127.0.0.1:{runner.addresses[0][1]}/"
        async with AsyncCrawler(storage=stores, requests_per_second=10) as crawler:
            await crawler.crawl([url])
        if crawler.storage_errors:
            print(crawler.storage_errors)
        else:
            await show_results(folder)
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
