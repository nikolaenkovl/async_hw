import json
from abc import ABC, abstractmethod
from datetime import datetime


def serialize(data, indent=None):
    def convert(value):
        if isinstance(value, datetime):
            return value.isoformat()
        raise TypeError(f"Неподдерживаемый тип {type(value).__name__}")

    return json.dumps(data, ensure_ascii=False, default=convert, indent=indent)


class DataStorage(ABC):
    @abstractmethod
    async def save(self, data: dict):
        pass

    @abstractmethod
    async def close(self):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self.close()
