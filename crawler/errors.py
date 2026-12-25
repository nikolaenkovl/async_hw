import asyncio
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import aiohttp


class CrawlerError(Exception):
    status = None
    retry_after = 0


class TransientError(CrawlerError):
    pass


class PermanentError(CrawlerError):
    pass


class NetworkError(CrawlerError):
    pass


class ParseError(CrawlerError):
    pass


def retry_after_seconds(value):
    if not value:
        return 0
    try:
        if value.isdigit():
            return int(value)
        return max(0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return 0


def classify(exc):
    if isinstance(exc, CrawlerError):
        return exc
    if isinstance(exc, asyncio.TimeoutError):
        return TransientError(f"Таймаут ({type(exc).__name__})")
    if isinstance(exc, aiohttp.ClientResponseError):
        temporary = exc.status in (408, 429, 500, 502, 503, 504)
        error = (TransientError if temporary else PermanentError)(f"HTTP {exc.status}")
        error.status = exc.status
        error.retry_after = retry_after_seconds((exc.headers or {}).get("Retry-After"))
        return error
    message = f"{type(exc).__name__}: {exc}"
    if isinstance(exc, (aiohttp.InvalidURL, aiohttp.ClientSSLError)):
        return PermanentError(message)
    return NetworkError(message)
