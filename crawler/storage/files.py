import asyncio
import csv
import io
from datetime import datetime
from pathlib import Path

import aiofiles

from .base import DataStorage, serialize


class FileStorage(DataStorage):
    def __init__(self, path):
        self.path = Path(path)
        self.lock = asyncio.Lock()
        self.file = None

    async def close(self):
        async with self.lock:
            if self.file is not None:
                await self.file.close()
                self.file = None


class JSONStorage(FileStorage):
    def __init__(self, path, *, indent=None, json_lines=None):
        super().__init__(path)
        self.lines = self.path.suffix == ".jsonl" if json_lines is None else json_lines
        self.indent = indent

    async def save(self, data: dict):
        text = await asyncio.to_thread(serialize, data, None if self.lines else self.indent)
        payload = text.encode("utf-8")
        async with self.lock:
            if self.file is None:
                exists = await asyncio.to_thread(self.path.exists)
                self.file = await aiofiles.open(self.path, "r+b" if exists else "w+b")
            file = self.file
            size = await file.seek(0, 2)
            if self.lines:
                if size:
                    await file.seek(size - 1)
                    if await file.read(1) != b"\n":
                        payload = b"\n" + payload
                await file.write(payload + b"\n")
                return

            # Меняем только закрывающую скобку массива и дописываем одну запись.
            pos = size
            prefix = b"["
            if size:
                await file.seek(0)
                if await file.read(1) != b"[":
                    raise ValueError("Ожидался JSON-массив")
                pos = size - 1
                while pos > 0:
                    await file.seek(pos)
                    last = await file.read(1)
                    if last.strip():
                        break
                    pos -= 1
                if pos == 0 or last != b"]":
                    raise ValueError("Нет закрывающей скобки JSON-массива")
                await file.seek(1)
                while await file.tell() < pos:
                    if (await file.read(1)).strip():
                        prefix = b","
                        break
                else:
                    prefix = b""
                await file.seek(pos)
            try:
                await file.write(prefix + b"\n" + payload + b"\n]")
                await file.truncate()
            except OSError:
                await file.seek(pos)
                if size:
                    await file.write(b"]")
                await file.truncate()
                raise


class CSVStorage(FileStorage):
    def __init__(self, path, *, encoding="utf-8"):
        super().__init__(path)
        self.encoding = encoding
        self.fields = None

    @staticmethod
    def _row(data, fields, header):
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=fields)
        if header:
            writer.writeheader()
        row = {}
        for key, value in data.items():
            if isinstance(value, (dict, list)):
                value = serialize(value)
            elif isinstance(value, datetime):
                value = value.isoformat()
            row[key] = value
        writer.writerow(row)
        return output.getvalue()

    async def save(self, data: dict):
        async with self.lock:
            if self.file is None:
                self.file = await aiofiles.open(self.path, "a+", encoding=self.encoding, newline="")
                await self.file.seek(0)
                line = await self.file.readline()
                self.fields = next(csv.reader([line])) if line else None
                await self.file.seek(0, 2)
            fields = self.fields or list(data)
            row = await asyncio.to_thread(self._row, data, fields, self.fields is None)
            await self.file.write(row)
            self.fields = fields
