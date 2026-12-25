import asyncio
import json
import logging
from pathlib import Path

import aiofiles
from aiohttp import web

from crawler import AsyncCrawler


async def page(request):
    await asyncio.sleep(0.1)
    paths = {
        "/": ["/news", "/courses", "/news#top", "/private"],
        "/news": ["/", "/python", "/missing"],
        "/courses": ["/python", "/async"],
        "/python": ["/advanced"],
        "/async": ["/courses"],
    }
    if request.path not in paths:
        raise web.HTTPNotFound()
    links = "".join(f'<a href="{path}">{path}</a>' for path in paths[request.path])
    html = f"<title>Раздел {request.path}</title><main><h1>{request.path}</h1>{links}</main>"
    return web.Response(text=html, content_type="text/html")


async def main():
    app = web.Application()
    app.router.add_get("/{path:.*}", page)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        root = f"http://127.0.0.1:{runner.addresses[0][1]}/"
        async with AsyncCrawler(respect_robots=False, requests_per_second=1000, max_concurrent=4, max_per_domain=2, max_depth=2) as crawler:
            results = await crawler.crawl([root], exclude_patterns=["/private"])
        report = {
            "pages": results,
            "errors": crawler.failed_urls,
            "depths": crawler.depths,
            "stats": crawler.queue.get_stats(),
        }
        path = Path("data/day3.json")
        await asyncio.to_thread(path.parent.mkdir, exist_ok=True)
        async with aiofiles.open(path, "w", encoding="utf-8") as file:
            await file.write(json.dumps(report, ensure_ascii=False, indent=2))
        print(f"Сохранено страниц — {len(results)}. Файл — {path}")
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    asyncio.run(main())
