## Запуск
```
python -m pip install -r requirements.txt
python server.py --create-editor
python server.py
```
Первый запуск создаёт content.sqlite3 и единожды загружает 18 синтетических записей. Команда создания редактора интерактивно запрашивает имя и пароль (не менее 12 символов), заменяет прежнюю учётную запись и отзывает её сессии. Не повторять при каждом запуске. Публичный сайт http://127.0.0.1:8000/ , вход http://127.0.0.1:8000/editor . Остановка Ctrl+C. Повторный запуск сохраняет записи. Переменная AXIOLOGY_DB (пример: content.sqlite3) задаёт путь к БД, --port 8000 задаёт порт. 
## Проверки
`python -m unittest -v test_public test_editor` — независимые временные БД, не изменяют рабочие данные. evidence/tests.log — фактический протокол. Проверены HTTP и процессный перезапуск.

## API
- GET /api/items?q=&kind=...&topic=...&page=1&page_size=10 — необязательные фильтры (пустой kind/topic не передавать), 200: total, public_total, items, page, page_size.
- GET /api/items/{slug} — 200 публичная проекция с body или 404.
- POST /api/login — JSON name,password; 200 csrf, Set-Cookie; 401 неверные данные.
- GET /api/editor — 200 csrf, items (полные записи).
- POST /api/editor/items — все 10 редактируемых полей: kind, slug, title, summary, body, author, topics, event_start, event_end, source_url; 201 объект с серверными полями.
- POST /api/editor/items/{id}/edit — expected_version и изменяемые поля; 200 объект.
- POST /api/editor/items/{id}/publish|archive|restore — только expected_version; 200 объект.
- POST /api/editor/logout — {}, 200 {"ok":true}.
Защищённые запросы требуют cookie; POST также X-CSRF-Token. 400 неверные поля/переход, 401 нет сессии, 403 CSRF, 404 нет записи/маршрута, 409 конфликт версии, 503 недоступность SQLite. Ошибка: {"error":"сообщение"}. GET /editor — публичная оболочка входа, не содержит закрытых данных. Cookie HttpOnly, SameSite=Strict, Path=/, TTL 3600 секунд. Secure не установлен для локального HTTP; при внешнем развёртывании обязательны HTTPS, Secure, ограничение попыток входа и промышленный сервер. JSON POST, проверка Origin входа и CSRF для изменений. Токены сессии случайные, в БД SHA-256 токена, при выходе запись удаляется. Пароль Argon2id. Тело выводится через textContent, CSP запрещает inline-скрипты. Полный набор только в серверной папке data/, HTTP отдаёт лишь разрешённые статические файлы. SQL с параметрами, BEGIN IMMEDIATE для изменений. Полный импорт реализован в работе 5.

## Импорт содержания

`python import_content.py data/content_seed.json --db import_test.sqlite3` — безопасная демонстрация на отдельной БД.

`python import_content.py data/content_invalid.json --db import_test.sqlite3` — диагностика (код выхода 1).

`python -m unittest -v test_import test_public test_editor` — 17 тестов, временные БД, evidence/import_protocol.json и снимки состояния.

ВАЖНО: без --db импорт заменяет ВСЕ записи содержания в рабочей БД (или AXIOLOGY_DB), но не редактора и сессии. Для реальных карточек используйте отдельную БД; content_real.json содержит черновики, требующие проверки источников. Не импортируйте его в рабочую БД без намерения заменить весь каталог. Пустой массив допустим и очищает содержание. Управляемый отказ доступен только параметром Python-функции в тестах, не из CLI/HTTP. Первичная инициализация новой БД создаёт исходный seed перед импортом. Валидация и диагностика общие для редактора и импорта.

Файлы evidence/*_before.json и *_after.json — снимки учебных данных из временной БД; протокол содержит SHA-256 канонического JSON и ответы. Права на локальную утилиту определяются правами ОС на файлы.

## версия 0.6.0
Исправлено сравнение CSRF-токена с произвольным текстовым заголовком (сравнение байтов вместо строк). Тесты выполняются в временных БД; рабочая база не используется.

`python -m unittest -v test_security test_import test_public test_editor`


## версия 0.7.0
A — действующий последовательный поиск public_read.py; B — экспериментальный индекс indexed_read.py. B не включён в HTTP-маршрут: требуется отдельная стратегия согласования снимка при записи/импорте. Измеряется чистая операция поиска в памяти, не HTTP и не SQLite. Для обновления индекса вызывается rebuild с новым снимком. Исходные наборы и метаданные в benchmark/. Повтор измерений: `python benchmark_run.py` (перезаписывает CSV и JSON протоколы). Повтор гонки: `python -m unittest -v test_concurrency`. Полная регрессия: `python -m unittest -v test_security test_import test_public test_editor test_concurrency`. 
