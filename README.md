# Асинхронный веб-краулер · Дни 1–7

Краулер собирает страницы по ссылкам и картам сайта, соблюдает robots.txt,
ограничивает частоту запросов и сохраняет результаты в файлы или SQLite.
Для полной локальной демонстрации после установки запустите
`python -m examples.day7`. [CLI и конфигурация](#day7) описаны ниже.

Для запуска нужен Python 3.9 или новее. Команды для macOS и Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m examples.day1
python -m examples.day2
python -m examples.day3
python -m examples.day4
python -m examples.day5
python -m examples.day6
python -m examples.day7
python -m unittest -v
```

Демо первого дня запускает временный HTTP-сервер на 127.0.0.1. Шесть страниц отвечают
с задержкой 150 мс, седьмой адрес возвращает 404. Скрипт выводит статусы,
время двух проходов и ускорение. После установки зависимостей демо и тесты
работают без интернета.

## Пример использования

```python
import asyncio
from crawler import AsyncCrawler

async def main():
    async with AsyncCrawler(max_concurrent=5) as crawler:
        pages = await crawler.fetch_urls(["https://example.org/", "https://example.com/"])
        for url, text in pages.items():
            print(url, crawler.statuses[url], len(text))

asyncio.run(main())
```

Для одной страницы используйте `await crawler.fetch_url(url)`.
При ошибке возвращается пустая строка. Отличить её от пустого ответа
можно по последнему статусу в `crawler.statuses[url]`. Повторяющиеся URL
в одном списке загружаются один раз.

Семафор допускает до 10 одновременных загрузок по умолчанию.
Одна сессия переиспользует соединения. Таймаут подключения составляет
5 с, ожидания очередной порции данных — 10 с, всего запроса — 30 с.
Контекстный менеджер закрывает сессию автоматически. При ручном
управлении вызовите `await crawler.close()` в блоке `finally`.

## Структура проекта

```text
crawler/
    __init__.py     # Публичные классы AsyncCrawler и HTMLParser
    advanced.py     # Конфигурация и интеграция
    __main__.py     # CLI
    logging_config.py # Консоль и ротация логов
    sitemap.py      # Карты сайта и индексы
    stats.py        # Статистика и отчёты
    client.py       # HTTP-клиент
    parser.py       # Разбор HTML и нормализация ссылок
    rate_limiter.py # Интервалы и статистика запросов
    robots.py       # Кэш правил robots.txt
    storage/        # DataStorage, JSON, CSV и SQLite
    errors.py       # Классификация ошибок
    retry.py        # Повторы, интервалы и история ошибок
    filters.py      # Домены и регулярные выражения
    queue.py        # Очередь URL и статистика
    semaphores.py   # Общий лимит и лимит на домен
examples/
    day1.py         # Сравнение скорости загрузки
    day2.py         # Сводка по трём локальным страницам в JSON
    benchmark.py    # Время и память
    day7.py         # Полный локальный обход
    day6.py         # Сохранение и чтение в трёх форматах
    day5.py         # Ошибки HTTP, таймауты и отчёт JSON
    day4.py         # Ограничение скорости и robots.txt
    day3.py         # Обход локального сайта с сохранением JSON
tests/
    test_client.py  # HTTP и интеграция с парсером
    test_parser.py  # Проверка на HTML-фрагментах
    test_advanced.py # CLI, карты сайта и отчёты
    test_storage.py # Проверка записи и целостности данных
    test_retry.py   # Стратегии повторов и статистика
    test_politeness.py  # Задержки, повторы и robots.txt
    test_crawl.py   # Очередь, семафоры и обход
```

## День 2 · Извлечение данных

Внутри блока `async with AsyncCrawler() as crawler` вызовите
`page = await crawler.fetch_and_parse(url)`. Для уже загруженной разметки
можно вызвать `await HTMLParser().parse_html(html, url)` после импорта
`from crawler import HTMLParser`.

Результат содержит исходный URL, title, текст из main или body, метаданные,
заголовки h1–h3, изображения, таблицы и списки. Ссылки HTTP(S) приводятся
к абсолютным с учётом тега base. Внешние ссылки и повторы сохраняются.
У изображений src и alt сохраняются в исходном виде.

BeautifulSoup использует lxml для восстановления повреждённой разметки.
Разбор выполняется через asyncio.to_thread. При сбое отдельного метода
парсер записывает предупреждение и продолжает извлечение остальных полей.
Если загрузка не удалась, поля данных будут пустыми. Причину можно узнать
из `crawler.statuses[url]`.

## День 3 · Обход сайта

Запустите `python -m examples.day3` из корня проекта. Демо создаёт
локальный сайт и перезаписывает `data/day3.json` со страницами, ошибками,
глубинами и статистикой. Один маршрут специально возвращает HTTP 404.

```python
import asyncio
import logging
from crawler import AsyncCrawler

async def main():
    async with AsyncCrawler(max_concurrent=10, max_per_domain=3, max_depth=2) as crawler:
        pages = await crawler.crawl(
            start_urls=["https://example.org/"],
            max_pages=50,
            same_domain_only=True,
            exclude_patterns=[r"/login", r"\.pdf$"],
        )
        print(len(pages), crawler.queue.get_stats())

logging.basicConfig(level=logging.INFO)
asyncio.run(main())
```

- По умолчанию разрешены 10 запросов одновременно, до 5 на одно имя хоста.
  В `crawler.semaphores.active_tasks` доступно число активных запросов.
- Стартовые URL имеют глубину 0. Очередь сначала выдаёт меньший приоритет,
  при равных значениях сохраняет порядок добавления. Приоритет равен глубине.
  Следующий уровень начинается после завершения текущего.
- Фрагменты после # отбрасываются. Параметры запроса сохраняются.
  Лимит max_pages учитывает успешные и неудачные попытки обхода URL.
- По умолчанию разрешены только имена хостов стартовых URL.
  include_patterns и exclude_patterns принимают списки регулярных выражений
  для полного URL, включая стартовые адреса и цели перенаправлений.
  Если задан список включения, нужно хотя бы одно совпадение.
  Исключения имеют приоритет.
- После каждой страницы лог уровня INFO показывает прогресс и число завершённых страниц
  за последнюю секунду. В visited_urls хранятся адреса всех попыток,
  в processed_urls — результаты, в failed_urls — ошибки, в depths — глубины.
  Запускайте обходы на одном экземпляре последовательно. Каждый новый вызов
  crawl создаёт свою очередь и сбрасывает состояние обхода.

## День 4 · Скорость и правила сайта

После установки зависимостей запустите `python -m examples.day4`.
Локальный сайт разрешает три страницы и запрещает /private для MyBot.
Демонстрации дней 1–3 используют собственные локальные серверы с отключённой
проверкой robots.txt и высоким лимитом скорости для тестов конкурентности.

```python
async with AsyncCrawler(
    max_concurrent=5, requests_per_second=2, per_domain=True,
    respect_robots=True, user_agent="MyBot/1.0", min_delay=0.5,
    jitter=0.05, max_retries=2, backoff_factor=0.5,
) as crawler:
    pages = await crawler.crawl(["https://example.org/"])
    print(crawler.get_stats())
```

- По умолчанию клиент отправляет до одного запроса в секунду на хост.
  При `per_domain=False` все хосты делят один лимит. Интервал между стартами
  равен максимуму из `1 / requests_per_second`, `min_delay` и `Crawl-delay`
  плюс случайная добавка от 0 до `jitter` секунд. Обе настройки задержки
  по умолчанию равны нулю.
- Проверка robots.txt включена по умолчанию. Клиент передаёт User-Agent
  `AsyncCrawler/1.0` и использует его для выбора правил Protego.
  Правила кэшируются по схеме, хосту и порту на срок жизни экземпляра.
  При 404 или 410 ограничений сайта нет. При 401, 403 или перенаправлении
  самого robots.txt обход закрыт. Если загрузить правила не удалось после
  повторов, клиент пропускает страницу. Цели перенаправлений страниц
  проверяются отдельно.
- При таймаутах, ошибках соединения и HTTP 408, 429, 500, 502, 503, 504
  клиент по умолчанию делает до двух повторов. Интервалы описаны в разделе дня 5.
  Каждый повтор также проходит через ограничитель скорости.
- `crawler.get_stats()` показывает число начатых попыток за последнюю секунду,
  общее число попыток (включая robots.txt и повторы), средний интервал
  внутри лимитов и число уникальных заблокированных URL за время жизни
  клиента. При обходе заблокированные адреса также попадают в failed_urls.

## День 5 · Ошибки и повторы

Запустите `python -m examples.day5` для локального обхода с таймаутом и
ответами 403, 404, 429, 500 и 503. Демо перезапишет `data/day5.json`.
Для проверки только этого этапа выполните `python -m unittest tests.test_retry -v`.

```python
import asyncio
from crawler import AsyncCrawler, NetworkError, RetryStrategy, TransientError

async def main():
    strategy = RetryStrategy(
        max_retries=3, backoff_factor=2.0,
        retry_on=[TransientError, NetworkError],
        limits={NetworkError: 2}, factors={NetworkError: 1.0},
    )
    async with AsyncCrawler(
        retry_strategy=strategy, connect_timeout=5, read_timeout=10,
        total_timeout=30, timeout_multiplier=1.5,
    ) as crawler:
        await crawler.fetch_url("https://example.org/")
        print(strategy.get_stats())

asyncio.run(main())
```

Клиент применяет стратегию внутри каждого HTTP-запроса, включая robots.txt.
Переданная стратегия имеет приоритет над max_retries и backoff_factor клиента.
Для других асинхронных функций используйте
`await strategy.execute_with_retry(operation, url)`. Функция должна сообщать
о сбоях исключениями. Сам fetch_url уже обрабатывает их и возвращает пустую
строку при окончательной неудаче.

- Самостоятельный RetryStrategy по умолчанию допускает три повтора после
  первой попытки с паузами 2, 4 и 8 секунд. У AsyncCrawler сохранены
  настройки дня 4 с двумя повторами через 0,5 и 1 секунду.
- При NetworkError и HTTP 429 базовая пауза удваивается. Сервер может
  увеличить её через Retry-After. Для HTTP 500 действует предел в два
  повтора. Лимиты по типам не отменяют общего ограничения.
- При каждой следующей попытке таймауты подключения, чтения и всего
  запроса умножаются на timeout_multiplier. Пауза между попытками
  не расходует таймаут запроса.
- PermanentError (включая 401, 403, 404) и ParseError не вызывают повторов.
  При частичном разборе страницы поле parse_errors содержит причины ошибок.
- Статистика накапливается за время жизни стратегии. errors_by_type учитывает
  каждую ошибку, successful_retries — операции, завершившиеся успешно после
  повтора, average_retry_delay — среднее фактическое ожидание backoff
  в секундах. В history записаны URL, тип, сообщение, HTTP-статус, номер
  попытки и запланированная пауза. При окончательной ошибке delay равен null.

## День 6 · Хранение данных

Команда `python -m examples.day6` обходит локальный сайт, сохраняет три
страницы и читает их из каждого хранилища. Каждый запуск создаёт каталог
`data/day6/run-…` с файлами pages.json, pages.csv и pages.db.
Тесты запускаются командой `python -m unittest tests.test_storage -v`.

```python
import asyncio
from crawler import AsyncCrawler, CSVStorage, JSONStorage, SQLiteStorage

async def main():
    stores = [
        JSONStorage("pages.json", indent=2),
        CSVStorage("pages.csv", encoding="utf-8"),
        SQLiteStorage("pages.db"),
    ]
    async with AsyncCrawler(storage=stores, storage_retries=2) as crawler:
        await crawler.crawl(["https://example.org/"])
    print(crawler.storage_errors)

asyncio.run(main())
```

Можно передать одно хранилище или список. Создайте родительский каталог
заранее. Методы crawl и fetch_and_parse сохраняют каждую успешно загруженную
и разобранную страницу. К результату парсера при записи добавляются
crawled_at (UTC, ISO 8601), status_code и content_type. Формат возвращаемых
методами данных сохраняется. Повторный запуск добавляет новые записи.

- JSONStorage дописывает элементы массива. Для больших выгрузок используйте
  `JSONStorage("pages.jsonl")` с одной записью на строку без форматирования.
- CSVStorage берёт заголовки из первой записи или существующего файла.
  Вложенные поля записываются как JSON. Для чтения используйте csv.DictReader
  и json.loads для соответствующих столбцов.
- SQLiteStorage создаёт таблицу pages с индексами по url и crawled_at.
  Поля links, metadata и дополнительные данные extra содержат JSON.
  При прямой работе с базой `await store.save_many(pages)` записывает пакет
  одной транзакцией. Краулер сохраняет страницы по одной.
- При сбое save клиент по умолчанию делает два повтора с паузами 0,1 и 0,2 с
  только для затронутого хранилища. Окончательные ошибки записи и закрытия
  доступны в storage_errors. Ошибки сохранения не прерывают обход.
  Перед чтением закройте клиент через async with или await crawler.close().

<a id="day7"></a>
## День 7 · CLI, карты сайта и отчёты

```bash
python -m examples.day7
python -m crawler --help
python -m crawler --config config.json --stats data/stats.json --report data/report.html
python crawler.py --urls https://example.org/ --max-pages 100 --max-depth 2 --output results.json --respect-robots --rate-limit 1
```

Первый пример работает без интернета. В каталоге `data/day7/run-…` появятся
конфигурация локального запуска, страницы JSON и SQLite, журнал, stats.json
и report.html. Откройте report.html в браузере. Временный сервер примера
останавливается после обхода. Две последние команды обращаются к example.org.

### Настройки

[config.json](config.json) содержит пример настроек. Пути отсчитываются
от рабочего каталога. Параметры CLI имеют приоритет над файлом JSON.
Для данных, статистики и отчёта выбирайте разные файлы. Страницы дописываются,
отчёты заменяются.

| JSON | CLI | Назначение |
|---|---|---|
| start_urls | --urls | Массив адресов, в CLI через пробел |
| sitemaps | --sitemaps | Массив адресов XML-карт или индексов |
| max_pages | --max-pages | Лимит страниц, по умолчанию 100 |
| max_depth | --max-depth | Глубина от 0, по умолчанию 2 |
| rate_limit | --rate-limit | Запросы в секунду, по умолчанию 1 на хост |
| respect_robots | --respect-robots, --no-respect-robots | По умолчанию включено |
| output | --output | В JSON путь или список путей, в CLI один путь |
| log_file | --log-file | Журнал CLI, по умолчанию crawler.log |
| log_level | --log-level | DEBUG, INFO, WARNING или ERROR |

CLI принимает также `--stats` для JSON со статистикой и `--report` для
автономного HTML с таблицами и диаграммами. Журнал в файле содержит по
одному JSON-объекту на строку с временем, уровнем, модулем и сообщением.
После 1 000 000 байт сохраняется до трёх архивных файлов.

Для запуска нужен хотя бы один адрес в start_urls или sitemaps.
Карта добавляет URL на глубину 0. Повторные и циклические ссылки на карты
пропускаются. Сами карты не расходуют max_pages. В JSON также доступны
max_concurrent, max_per_domain, same_domain_only, include_patterns,
exclude_patterns и параметры клиента из предыдущих разделов.
Формат хранилища выбирается по расширению .json, .jsonl, .csv, .db или .sqlite.

### API

```python
import asyncio
from crawler import AdvancedCrawler

async def main():
    async with AdvancedCrawler.from_config("config.json") as crawler:
        pages = await crawler.crawl()
    print(len(pages), crawler.get_stats())
    crawler.export_to_json("stats.json")
    crawler.export_to_html_report("report.html")

asyncio.run(main())
```

- `await SitemapParser().fetch_sitemap(url)` возвращает уникальные адреса
  страниц. В AdvancedCrawler карты загружаются общей сессией с теми же
  ограничениями, что и страницы.
- `AdvancedCrawler` наследует AsyncCrawler. Метод crawl возвращает словарь
  успешных страниц по URL. Используйте async with или await crawler.close().
- `crawler.stats` содержит CrawlerStats последнего обхода. total_pages равно
  successful + failed. Запрет robots.txt считается неудачей страницы без
  отправки запроса. successful_requests и failed_requests учитывают попытки
  HTTP, в том числе карты, robots.txt и повторы. status_codes учитывает
  только полученные ответы. top_domains включает до десяти хостов.
- `crawler.get_stats()` дополняет сводку показателями ограничителя скорости,
  повторов и ошибок записи за время жизни клиента.
- Прогресс обновляется после каждой страницы. Процент и оставшееся время
  оцениваются по уже найденным адресам с учётом max_pages. При обнаружении
  новых ссылок оценка меняется. Текущая скорость охватывает последнюю секунду,
  средняя скорость в отчёте охватывает весь обход.

### Производительность

Запустите `python -m examples.benchmark`. Сервер на 127.0.0.1 отвечает
через 10 мс. Синхронный клиент http.client переиспользует соединение.
AsyncCrawler использует до 25 одновременных запросов. Оба клиента хранят
результаты в памяти и используют один HTML-парсер. Скрипт проверяет
равенство результатов. Для измерения пропускной способности в этом тесте
отключены robots.txt и запись на диск, лимит поднят до 100 000 запросов/с.

Память измеряется в отдельном асинхронном проходе через tracemalloc.
Это пик выделений Python в процессе с локальным сервером, без учёта полной
памяти нативных библиотек. Результаты зависят от задержки и размера страниц.

Контрольный запуск на Python 3.9.6

| Страниц | Синхронно, с | Асинхронно, с | Ускорение | Пик, МиБ |
|---:|---:|---:|---:|---:|
| 100 | 1,301 | 0,119 | 10,93× | 1,21 |
| 500 | 6,961 | 0,344 | 20,21× | 1,90 |
| 1000 | 13,733 | 0,743 | 18,49× | 2,48 |
