import asyncio
import json
import logging
from collections import Counter
from pathlib import Path

import aiofiles
from aiohttp import web

from crawler import AsyncCrawler, RetryStrategy


async def main():
    hits = Counter()

    async def page(request):
        path = request.path
        hits[path] += 1
        if path == "/robots.txt":
            return web.Response(text="User-agent: *\nAllow: /")
        if path == "/":
            links = "".join(f'<a href="/{code}">{code}</a>'
                            for code in (503, 429, 404, 403, 500, "slow"))
            return web.Response(text=links, content_type="text/html")
        if path == "/slow":
            if hits[path] == 1:
                await asyncio.sleep(0.25)
        elif path in ("/404", "/403", "/500") or hits[path] == 1:
            return web.Response(status=int(path[1:]))
        return web.Response(text="Готово")

    app = web.Application()
    app.router.add_get("/{path:.*}", page)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        root = f"http://127.0.0.1:{runner.addresses[0][1]}/"
        strategy = RetryStrategy(max_retries=3, backoff_factor=0.05)
        async with AsyncCrawler(retry_strategy=strategy, read_timeout=0.1,
                                requests_per_second=50) as crawler:
            await crawler.crawl([root])
        report = {"stats": strategy.get_stats(), "history": strategy.history,
                  "failed_urls": crawler.failed_urls, "requests_by_path": dict(hits)}
        path = Path("data/day5.json")
        await asyncio.to_thread(path.parent.mkdir, exist_ok=True)
        async with aiofiles.open(path, "w", encoding="utf-8") as file:
            await file.write(json.dumps(report, ensure_ascii=False, indent=2))
        print(json.dumps(report["stats"], ensure_ascii=False, indent=2))
        print(f"Отчёт сохранён в {path}")
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    asyncio.run(main())
