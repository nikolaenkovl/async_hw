import asyncio
import json

from aiohttp import web

from crawler import AsyncCrawler


async def page(request):
    number = int(request.match_info["number"])
    html = f"""
    <html><head><title>Урок {number}</title></head>
    <body><main>
      <h1>Урок {number}</h1>
      <img src="/images/{number}.png" alt="Иллюстрация">
      <a href="./{number % 3 + 1}">Следующий урок</a>
      <a href="/lessons/1">К началу</a>
    </main></body></html>
    """
    return web.Response(text=html, content_type="text/html")


async def main():
    app = web.Application()
    app.router.add_get("/lessons/{number}", page)
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        base = f"http://127.0.0.1:{runner.addresses[0][1]}"
        urls = [f"{base}/lessons/{n}" for n in range(1, 4)]
        async with AsyncCrawler(respect_robots=False, requests_per_second=1000) as crawler:
            pages = await asyncio.gather(*(crawler.fetch_and_parse(url) for url in urls))
        summary = [
            {
                "url": data["url"],
                "title": data["title"],
                "headings": data["headings"],
                "text_length": len(data["text"]),
                "links_count": len(data["links"]),
                "links": data["links"],
                "images_count": len(data["images"]),
            }
            for data in pages
        ]
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
