import asyncio
import logging
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from bs4.exceptions import ParserRejectedMarkup

logger = logging.getLogger(__name__)


def absolute_url(base: str, value: str) -> str:
    value = value.strip()
    if not value or any(char.isspace() for char in value):
        return ""
    try:
        raw = urlsplit(value)
        if (raw.scheme or value.startswith("//")) and not raw.hostname:
            return ""
        url = urljoin(base, value)
        parts = urlsplit(url)
        if parts.scheme in ("http", "https") and parts.hostname and parts.port != 0:
            return url
    except ValueError:
        pass  # Некорректный порт или адрес IPv6.
    return ""


class HTMLParser:
    async def parse_html(self, html: str, url: str) -> dict:
        return await asyncio.to_thread(self._parse, html, url)

    def _parse(self, html: str, url: str) -> dict:
        result = {
            "url": url, "title": "", "text": "", "links": [],
            "metadata": {"title": "", "description": "", "keywords": ""},
            "images": [], "headings": [], "tables": [], "lists": [],
        }
        if not html.strip():
            logger.warning("Пустой HTML для %s", url)
            return result
        try:
            soup = BeautifulSoup(html, "lxml")
        except (ParserRejectedMarkup, ValueError) as exc:
            result["parse_errors"] = [str(exc)]
            logger.warning("Не удалось разобрать %s — %s", url, exc)
            return result

        base = soup.find("base", href=True)
        base_url = (absolute_url(url, base["href"]) if base else "") or url
        extractors = {
            "metadata": self.extract_metadata,
            "text": self.extract_text,
            "links": lambda doc: self.extract_links(doc, base_url),
            "images": self.extract_images,
            "headings": self.extract_headings,
            "tables": self.extract_tables,
            "lists": self.extract_lists,
        }
        for field, extract in extractors.items():
            try:
                result[field] = extract(soup)
            except Exception as exc:
                result.setdefault("parse_errors", []).append(f"{field}: {exc}")
                logger.warning("Ошибка извлечения %s из %s", field, url, exc_info=True)
        result["title"] = result["metadata"]["title"]
        return result

    def extract_links(self, soup: BeautifulSoup, base_url: str) -> list[str]:
        links = []
        for tag in soup.find_all("a", href=True):
            url = absolute_url(base_url, tag["href"])
            if url:
                links.append(url)
        return links

    def extract_text(self, soup: BeautifulSoup, selector: str = None) -> str:
        if selector:
            return " ".join(tag.get_text(" ", strip=True) for tag in soup.select(selector))
        root = soup.main or soup.body
        return root.get_text(" ", strip=True) if root else ""

    def extract_metadata(self, soup: BeautifulSoup) -> dict:
        data = {"title": soup.title.get_text(" ", strip=True) if soup.title else "",
                "description": "", "keywords": ""}
        for tag in soup.find_all("meta"):
            name = tag.get("name", "").lower()
            if name in ("description", "keywords"):
                data[name] = tag.get("content", "").strip()
        return data

    def extract_images(self, soup: BeautifulSoup) -> list[dict]:
        return [{"src": img.get("src", ""), "alt": img.get("alt", "")}
                for img in soup.find_all("img")]

    def extract_headings(self, soup: BeautifulSoup) -> list[dict]:
        return [{"tag": tag.name, "text": tag.get_text(" ", strip=True)}
                for tag in soup.find_all(["h1", "h2", "h3"])]

    def extract_tables(self, soup: BeautifulSoup) -> list:
        tables = []
        for table in soup.find_all("table"):
            rows = []
            for row in table.find_all("tr"):
                if row.find_parent("table") is table:
                    rows.append([cell.get_text(" ", strip=True)
                                 for cell in row.find_all(["th", "td"], recursive=False)])
            tables.append(rows)
        return tables

    def extract_lists(self, soup: BeautifulSoup) -> list[dict]:
        return [{"type": tag.name,
                 "items": [li.get_text(" ", strip=True)
                           for li in tag.find_all("li", recursive=False)]}
                for tag in soup.find_all(["ul", "ol"])]
