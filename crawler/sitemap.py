import asyncio
import logging

from lxml import etree

from .parser import absolute_url

logger = logging.getLogger(__name__)


def parse_map(xml):
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    root = etree.fromstring(xml.encode("utf-8"), parser)
    kind = etree.QName(root).localname
    if kind not in ("sitemapindex", "urlset"):
        raise ValueError("Неизвестный формат карты сайта")
    tag = "sitemap" if kind == "sitemapindex" else "url"
    return kind, [node.text.strip() for node in root.findall(f"{{*}}{tag}/{{*}}loc")
                  if node.text and node.text.strip()]


class SitemapParser:
    def __init__(self, loader=None):
        self.loader = loader

    async def fetch_sitemap(self, sitemap_url: str) -> list[str]:
        if self.loader is None:
            from .client import AsyncCrawler
            async with AsyncCrawler() as client:
                return await SitemapParser(client.fetch_url).fetch_sitemap(sitemap_url)

        pending = [sitemap_url]
        seen = set()
        pages = {}
        while pending:
            url = pending.pop()
            if url in seen:
                continue
            seen.add(url)
            xml = await self.loader(url)
            if not xml:
                logger.warning("Карта недоступна %s", url)
                continue
            try:
                kind, entries = await asyncio.to_thread(parse_map, xml)
            except (ValueError, etree.XMLSyntaxError) as exc:
                logger.warning("Ошибка XML %s — %s", url, exc)
                continue
            links = [link for entry in entries if (link := absolute_url(url, entry))]
            if kind == "sitemapindex":
                pending.extend(reversed(links))
            else:
                pages.update(dict.fromkeys(links))
        return list(pages)
