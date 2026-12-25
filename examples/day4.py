import asyncio
import logging

from aiohttp import web

from crawler import AsyncCrawler


async def page(request):
    if request.path == "/robots.txt":
        return web.Response(text="User-agent: MyBot\nDisallow: /private\nCrawl-delay: 0.6")
    if request.path == "/":
        return web.Response(content_type="text/html", text="""
            <a href="/news">Новости</a><a href="/about">О нас</a>
            <a href="/private">Закрытый раздел</a>
        """)
    return web.Response(text=request.path)


async def main():
    app = web.Application()
    app.router.add_get("/{path:.*}", page)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        root = f"http://127.0.0.1:{runner.addresses[0][1]}/"
        async with AsyncCrawler(
            max_concurrent=5, requests_per_second=2, min_delay=0.5,
            jitter=0.05, respect_robots=True, user_agent="MyBot/1.0",
        ) as crawler:
            pages = await crawler.crawl([root])
            stats = crawler.get_stats()
            print(f"Страниц {len(pages)}, HTTP-запросов {stats['requests']}")
            print(f"За последнюю секунду {stats['requests_per_second']} запросов")
            print(f"Средний интервал {stats['average_delay']:.3f} с")
            print(f"Заблокировано {stats['blocked']}", *sorted(crawler.blocked_urls))
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    asyncio.run(main())
