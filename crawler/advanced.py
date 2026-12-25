import asyncio
import json
import logging
from pathlib import Path

from .client import AsyncCrawler
from .filters import URLFilter
from .logging_config import CrawlLog
from .sitemap import SitemapParser
from .stats import CrawlerStats
from .storage import CSVStorage, JSONStorage, SQLiteStorage

logger = logging.getLogger(__name__)


def make_storage(path):
    formats = {".json": JSONStorage, ".jsonl": JSONStorage, ".csv": CSVStorage,
               ".db": SQLiteStorage, ".sqlite": SQLiteStorage}
    target = Path(path)
    if target.suffix.lower() not in formats:
        raise ValueError(f"Неизвестный формат {path}")
    target.parent.mkdir(parents=True, exist_ok=True)
    return formats[target.suffix.lower()](target)


class AdvancedCrawler(AsyncCrawler):
    def __init__(self, start_urls=None, sitemaps=None, max_pages=100, same_domain_only=True,
                 include_patterns=None, exclude_patterns=None, output=None,
                 log_file=None, log_level="INFO", **options):
        for name, values in (("start_urls", start_urls), ("sitemaps", sitemaps),
                             ("include_patterns", include_patterns), ("exclude_patterns", exclude_patterns)):
            if values is not None and (not isinstance(values, list) or
                                       not all(isinstance(item, str) for item in values)):
                raise ValueError(f"{name} должен быть списком строк")
        self.start_urls = start_urls or []
        self.sitemaps = sitemaps or []
        self.max_pages = max_pages
        self.same_domain_only = same_domain_only
        self.include_patterns = include_patterns
        self.exclude_patterns = exclude_patterns
        if output:
            paths = output if isinstance(output, list) else [output]
            options["storage"] = [make_storage(path) for path in paths]
        super().__init__(**options)
        self.log = None
        if log_file:
            Path(log_file).parent.mkdir(parents=True, exist_ok=True)
            self.log = CrawlLog(log_file, log_level)

    @classmethod
    def read_config(cls, filename):
        config = json.loads(Path(filename).read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError("Конфигурация должна быть объектом JSON")
        if "rate_limit" in config:
            config["requests_per_second"] = config.pop("rate_limit")
        return config

    @classmethod
    def from_config(cls, filename, **overrides):
        config = cls.read_config(filename)
        config.update(overrides)
        return cls(**config)

    async def crawl(self, start_urls=None, max_pages=None, same_domain_only=None,
                    include_patterns=None, exclude_patterns=None):
        self.stats = CrawlerStats()
        seeds = list(self.start_urls if start_urls is None else start_urls)
        limit = self.max_pages if max_pages is None else max_pages
        same = self.same_domain_only if same_domain_only is None else same_domain_only
        if not seeds and not self.sitemaps:
            raise ValueError("Укажите стартовые URL или карты сайта")
        scope = URLFilter(seeds + self.sitemaps, same, None, None)

        async def load(url):
            if scope.normalize(url):
                body, _, _ = await self._download(url, scope)
                return body
            return None

        parser = SitemapParser(load)
        for sitemap in self.sitemaps:
            seeds.extend(url for url in await parser.fetch_sitemap(sitemap) if scope.normalize(url))
        logger.debug("Стартовых URL с учётом карт сайта %d", len(seeds))
        return await self._crawl(seeds, limit, same,
                                 self.include_patterns if include_patterns is None else include_patterns,
                                 self.exclude_patterns if exclude_patterns is None else exclude_patterns)

    def get_stats(self):
        return {**super().get_stats(), **self.stats.get_stats(),
                "storage_errors": len(self.storage_errors)}

    def export_to_json(self, filename):
        Path(filename).write_text(json.dumps(self.get_stats(), ensure_ascii=False, indent=2),
                                  encoding="utf-8")

    def export_to_html_report(self, filename):
        self.stats.export_to_html_report(filename)

    async def close(self):
        try:
            await super().close()
        finally:
            if self.log:
                await asyncio.to_thread(self.log.close)
                self.log = None
