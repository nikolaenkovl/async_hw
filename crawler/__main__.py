import argparse
import asyncio
import json
import re
from pathlib import Path

from .advanced import AdvancedCrawler


async def run(options, stats, report):
    crawler = AdvancedCrawler(**options)
    async with crawler:
        await crawler.crawl()
    if stats:
        await asyncio.to_thread(crawler.export_to_json, stats)
    if report:
        await asyncio.to_thread(crawler.export_to_html_report, report)
    print(json.dumps(crawler.get_stats(), ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(prog="python -m crawler", description="Асинхронный обход сайта", argument_default=argparse.SUPPRESS)
    parser.add_argument("--config", help="JSON с настройками")
    parser.add_argument("--urls", nargs="+", dest="start_urls")
    parser.add_argument("--sitemaps", nargs="+")
    parser.add_argument("--max-pages", type=int)
    parser.add_argument("--max-depth", type=int)
    parser.add_argument("--output", help="Файл страниц .json, .jsonl, .csv, .db или .sqlite")
    parser.add_argument("--respect-robots", action=argparse.BooleanOptionalAction)
    parser.add_argument("--rate-limit", type=float, dest="requests_per_second")
    parser.add_argument("--log-file")
    parser.add_argument("--log-level", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    parser.add_argument("--stats", help="JSON со статистикой")
    parser.add_argument("--report", help="HTML-отчёт")
    options = vars(parser.parse_args())
    config = options.pop("config", None)
    try:
        settings = AdvancedCrawler.read_config(config) if config else {}
        settings.update(options)
        settings.setdefault("log_file", "crawler.log")
        stats = settings.pop("stats", None)
        report = settings.pop("report", None)
        output = settings.get("output", [])
        paths = output if isinstance(output, list) else [output]
        files = [Path(p).resolve() for p in [*paths, stats, report, settings["log_file"], config] if p]
        if len(set(files)) != len(files):
            parser.error("Укажите разные пути для конфигурации, данных, логов и отчётов")
        for path in (stats, report):
            if path:
                Path(path).parent.mkdir(parents=True, exist_ok=True)
        asyncio.run(run(settings, stats, report))
    except (OSError, ValueError, TypeError, re.error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
