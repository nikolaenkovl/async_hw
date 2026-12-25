import asyncio
from collections import defaultdict

import aiohttp
from protego import Protego
from yarl import URL


class RobotsParser:
    def __init__(self, loader=None):
        self._loader = loader or self._load
        self._cache = {}
        self._locks = defaultdict(asyncio.Lock)
        self._last_origin = None

    @staticmethod
    async def _load(url):
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
            async with session.get(url, allow_redirects=False) as response:
                if response.status not in (401, 403, 404, 410):
                    response.raise_for_status()
                return response.status, await response.text(errors="replace")

    async def fetch_robots(self, base_url: str) -> dict:
        origin = str(URL(base_url).origin())
        async with self._locks[origin]:
            if origin not in self._cache:
                status, text = await self._loader(origin + "/robots.txt")
                if status in (404, 410):
                    text = ""
                elif not 200 <= status < 300:
                    text = "User-agent: *\nDisallow: /"
                self._cache[origin] = {
                    "status": status, "rules": Protego.parse(text.lstrip("\ufeff")),
                }
            self._last_origin = origin
            return self._cache[origin]

    def can_fetch(self, url: str, user_agent: str = "*") -> bool:
        entry = self._cache.get(str(URL(url).origin()))
        return bool(entry and entry["rules"].can_fetch(url, user_agent))

    def get_crawl_delay(self, user_agent: str = "*", *, url: str = None) -> float:
        origin = str(URL(url).origin()) if url else self._last_origin
        entry = self._cache.get(origin)
        return float(entry["rules"].crawl_delay(user_agent) or 0) if entry else 0.0
