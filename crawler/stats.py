import json
from collections import Counter, deque
from html import escape
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit


class CrawlerStats:
    """Сводка одного обхода. HTTP-ответы учитываются до проверки статуса."""

    def __init__(self):
        self.started = perf_counter()
        self.finished = None
        self.status_codes = Counter()
        self.domains = Counter()
        self.requests = 0
        self.successful_requests = 0
        self.recent = deque()
        self.successful = self.failed = 0

    def record(self, url, success):
        now = perf_counter()
        self.recent.append(now)
        while self.recent[0] <= now - 1:
            self.recent.popleft()
        self.domains[urlsplit(url).hostname] += 1
        if success:
            self.successful += 1
        else:
            self.failed += 1

    def finish(self):
        self.finished = perf_counter()

    def get_stats(self):
        elapsed = (self.finished or perf_counter()) - self.started
        count = self.successful + self.failed
        return dict(total_pages=count, successful=self.successful, failed=self.failed,
                    successful_requests=self.successful_requests,
                    failed_requests=self.requests - self.successful_requests,
                    duration_seconds=round(elapsed, 4),
                    pages_per_second=round(count / elapsed, 3) if elapsed else 0,
                    status_codes=dict(self.status_codes), top_domains=dict(self.domains.most_common(10)))

    def export_to_json(self, filename):
        Path(filename).write_text(json.dumps(self.get_stats(), indent=2, ensure_ascii=False),
                                  encoding="utf-8")

    def export_to_html_report(self, filename):
        data = self.get_stats()

        def chart(title, values):
            maximum = max(values.values(), default=1)
            rows = "".join(
                f'<tr><th>{escape(str(label))}</th><td><meter max="{maximum}" value="{n}"></meter>'
                f'</td><td>{n}</td></tr>' for label, n in values.items())
            return f"<h2>{title}</h2><table>{rows}</table>" if rows else f"<h2>{title}</h2>Нет данных"

        html = f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Отчёт об обходе</title><style>
body{{font:16px system-ui;background:#f1f5f9;color:#16324a;margin:5% auto;padding:1rem;max-width:850px}}
section{{display:flex;flex-wrap:wrap;gap:12px}}article,table{{background:white;border-radius:12px}}
article{{padding:18px;flex:1}}b{{display:block;font-size:2rem;color:#08776b}}
table,meter{{width:100%}}td,th{{text-align:left;padding:10px;overflow-wrap:anywhere}}
td:nth-child(2){{width:55%}}h2{{margin-top:2rem;font-size:1.2rem}}</style>
<h1>Отчёт об обходе</h1><p>Время {data['duration_seconds']} с · {data['pages_per_second']} стр/с</p>
<p>HTTP-запросы · успешно {self.successful_requests} · ошибок {self.requests - self.successful_requests}</p>
<section><article>Всего страниц<b>{data['total_pages']}</b></article>
<article>Успешно<b>{self.successful}</b></article><article>Ошибки<b>{self.failed}</b></article></section>
{chart('HTTP-ответы, включая служебные запросы и повторы', data['status_codes'])}
{chart('Домены по числу страниц', data['top_domains'])}</html>"""
        Path(filename).write_text(html, encoding="utf-8")
