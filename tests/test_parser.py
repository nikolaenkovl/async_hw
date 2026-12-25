import unittest
from unittest.mock import patch

from bs4 import BeautifulSoup

from crawler import HTMLParser

URL = "https://example.org/news/item"
HTML = """
<title>Новости</title>
<meta name="Description" content="За день">
<meta name="keywords" content="город, спорт">
<main><h1>Спорт</h1><h2>Матч</h2><h3>Счёт</h3>
<p>Один</p><p>Два</p><script>hidden()</script>
<img src="ball.png" alt="Мяч">
<table><tr><th>Голы</th></tr><tr><td>2</td></tr></table>
<ul><li>А</li></ul><ol><li>Б</li></ol></main>
"""


class ParserTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.parser = HTMLParser()

    async def test_fields(self):
        data = await self.parser.parse_html(HTML, URL)
        self.assertEqual(data["url"], URL)
        self.assertEqual(data["title"], "Новости")
        self.assertEqual(data["metadata"], {
            "title": "Новости", "description": "За день", "keywords": "город, спорт",
        })
        self.assertIn("Один Два", data["text"])
        self.assertNotIn("hidden", data["text"])
        self.assertEqual(data["images"], [{"src": "ball.png", "alt": "Мяч"}])
        self.assertEqual([h["tag"] for h in data["headings"]], ["h1", "h2", "h3"])
        self.assertEqual(data["tables"], [[["Голы"], ["2"]]])
        self.assertEqual(data["lists"], [
            {"type": "ul", "items": ["А"]}, {"type": "ol", "items": ["Б"]},
        ])

    def test_selector(self):
        soup = BeautifulSoup(HTML, "lxml")
        self.assertEqual(self.parser.extract_text(soup, "main p"), "Один Два")

    async def test_links(self):
        hrefs = ["next", "../home", "/index", "//other.org/a", "https://site.org",
                 "mailto:a@b.org", "javascript:void(0)", "http://[", "https://bad:abc", ""]
        html = "".join(f'<a href="{href}">link</a>' for href in hrefs)
        data = await self.parser.parse_html(html, URL)
        self.assertEqual(data["links"], [
            "https://example.org/news/next", "https://example.org/home",
            "https://example.org/index", "https://other.org/a", "https://site.org",
        ])

    async def test_broken_html(self):
        data = await self.parser.parse_html('<h1>Тема<p><a href="/a">Текст', URL)
        self.assertIn("Тема", data["text"])
        self.assertEqual(data["links"], ["https://example.org/a"])

    async def test_partial_result(self):
        with patch.object(self.parser, "extract_tables", side_effect=ValueError):
            with self.assertLogs("crawler.parser", level="WARNING"):
                data = await self.parser.parse_html(HTML, URL)
        self.assertEqual(data["tables"], [])
        self.assertEqual(data["title"], "Новости")
