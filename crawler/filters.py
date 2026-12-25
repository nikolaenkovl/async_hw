import re
from urllib.parse import urldefrag, urlsplit

from .parser import absolute_url


class URLFilter:
    def __init__(self, start_urls, same_domain_only, include_patterns, exclude_patterns):
        self.domains = None
        if same_domain_only:
            self.domains = {urlsplit(url).hostname for url in start_urls
                            if absolute_url("", url)}
        self.include = [re.compile(p) for p in include_patterns or []]
        self.exclude = [re.compile(p) for p in exclude_patterns or []]

    def normalize(self, url: str) -> str:
        url = urldefrag(absolute_url("", url)).url
        if not url or (self.domains is not None and urlsplit(url).hostname not in self.domains):
            return ""
        if self.include and not any(p.search(url) for p in self.include):
            return ""
        if any(p.search(url) for p in self.exclude):
            return ""
        return url
