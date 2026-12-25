"""Сравнение на локальном сервере. Запуск через python -m examples.benchmark."""
import asyncio
import http.client
import logging
import tracemalloc
from time import perf_counter

from aiohttp import web

from crawler import AsyncCrawler, HTMLParser


async def page(request):
    await asyncio.sleep(0.01)
    return web.Response(text=f"<title>Тест</title><main>{request.path}</main>",
                        content_type="text/html")


def sequential(port, urls):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    parser = HTMLParser()
    results = {}
    try:
        for index, url in enumerate(urls):
            connection.request("GET", f"/{index}")
            response = connection.getresponse()
            assert response.status == 200
            results[url] = parser._parse(response.read().decode(), url)
        return results
    finally:
        connection.close()


async def parallel(urls):
    async with AsyncCrawler(max_concurrent=25, max_per_domain=25, max_depth=0,
                            respect_robots=False, requests_per_second=100000) as crawler:
        return await crawler.crawl(urls, max_pages=len(urls))


async def main():
    app = web.Application()
    app.router.add_get("/{id}", page)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        port = runner.addresses[0][1]
        for count in (100, 500, 1000):
            urls = [f"http://127.0.0.1:{port}/{i}" for i in range(count)]
            start = perf_counter()
            expected = await asyncio.to_thread(sequential, port, urls)
            middle = perf_counter()
            actual = await parallel(urls)
            end = perf_counter()
            assert actual == expected
            del actual, expected
            tracemalloc.start()
            await parallel(urls)
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            print(f"{count}: sync={middle-start:.3f}s async={end-middle:.3f}s "
                  f"x{(middle-start)/(end-middle):.2f} peak={peak/2**20:.2f} MiB", flush=True)
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    logging.disable(logging.INFO)
    asyncio.run(main())
