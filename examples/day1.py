import asyncio
import logging
from time import perf_counter

from aiohttp import web

from crawler import AsyncCrawler


async def page(request):
    await asyncio.sleep(0.15)
    return web.Response(text=f"<h1>{request.path}</h1>", content_type="text/html")


async def measure(urls, parallel):
    start = perf_counter()
    async with AsyncCrawler(respect_robots=False, requests_per_second=1000) as crawler:
        if parallel:
            await crawler.fetch_urls(urls)
        else:
            for url in urls:
                await crawler.fetch_url(url)
    elapsed = perf_counter() - start
    print("Параллельно" if parallel else "Последовательно", f"{elapsed:.3f} с")
    for url in urls:
        print(url, crawler.statuses[url])
    return elapsed


async def main():
    app = web.Application()
    app.router.add_get("/page/{number}", page)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        base = f"http://127.0.0.1:{runner.addresses[0][1]}"
        urls = [f"{base}/page/{i}" for i in range(6)] + [base + "/missing"]
        sequential = await measure(urls, False)
        parallel = await measure(urls, True)
        print(f"Ускорение в {sequential / parallel:.2f} раза")
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    asyncio.run(main())
