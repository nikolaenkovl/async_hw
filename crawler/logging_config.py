import json
import logging
from logging.handlers import QueueHandler, QueueListener, RotatingFileHandler
from queue import SimpleQueue


class JSONFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps(dict(time=self.formatTime(record), level=record.levelname,
                               module=record.name, message=record.getMessage()), ensure_ascii=False)


class CrawlLog:
    """Вывод в консоль и файл из отдельного потока."""

    def __init__(self, filename, level="INFO", max_bytes=1000000, backups=3):
        self.logger = logging.getLogger("crawler")
        self.previous = self.logger.level, self.logger.propagate
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        file = RotatingFileHandler(filename, maxBytes=max_bytes, backupCount=backups, encoding="utf-8")
        file.setFormatter(JSONFormatter())
        queue = SimpleQueue()
        self.handler = QueueHandler(queue)
        self.listener = QueueListener(queue, console, file)
        self.logger.setLevel(level)
        self.logger.propagate = False
        self.logger.addHandler(self.handler)
        self.listener.start()

    def close(self):
        self.logger.removeHandler(self.handler)
        self.listener.stop()
        for handler in self.listener.handlers:
            handler.close()
        self.logger.setLevel(self.previous[0])
        self.logger.propagate = self.previous[1]
