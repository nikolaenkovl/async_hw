import asyncio
import json
from pathlib import Path
from tempfile import mkdtemp

from aiohttp import web

from crawler import AdvancedCrawler


async def page(request):
    documents = {
        "/robots.txt": "User-agent: *\nDisallow: /private",
        "/index.xml": "<sitemapindex><sitemap><loc>/pages.xml</loc></sitemap></sitemapindex>",
        "/pages.xml": "<urlset><url><loc>/</loc></url><url><loc>/news</loc></url></urlset>",
        "/": '<title>Каталог</title><a href="/news">Новости</a><a href="/private">Вход</a>',
        "/news": '<title>Новости</title><a href="/missing">Архив</a>',
    }
    if request.path not in documents:
        raise web.HTTPNotFound()
    return web.Response(text=documents[request.path], content_type="text/html")


async def main():
    directory = Path("data/day7")
    directory.mkdir(parents=True, exist_ok=True)
    folder = Path(mkdtemp(dir=directory, prefix="run-"))
    app = web.Application()
    app.router.add_get("/{path:.*}", page)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        root = f"http://127.0.0.1:{runner.addresses[0][1]}"
        config = dict(sitemaps=[root + "/index.xml"], rate_limit=10, max_pages=10,
                      output=[str(folder / name) for name in ("pages.json", "pages.db")],
                      log_file=str(folder / "crawler.log"))
        path = folder / "config.json"
        path.write_text(json.dumps(config, indent=2), encoding="utf-8")
        async with AdvancedCrawler.from_config(path) as crawler:
            await crawler.crawl()
        crawler.export_to_json(folder / "stats.json")
        crawler.export_to_html_report(folder / "report.html")
        print(json.dumps(crawler.get_stats(), indent=2, ensure_ascii=False))
        print(f"Отчёт и данные в {folder}")
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
