# АИС «Гостиница „Невский берег“» — ЛР №3, итоговый MVP (вариант 19)

Трёхзвенное клиент-серверное приложение:
**браузер (сайт для гостей + портал сотрудников) → web-сервер (Apache / отладочный CGI-сервер) → CGI-сервис на Python → PostgreSQL 17**.

| Роль | Что сделано | Где |
|---|---|---|
| Специалист по дизайну GUI | публичный сайт (поиск, онлайн-бронь с промокодом, оплата, личный кабинет, отзывы, новости, FAQ, контакты) и портал сотрудников (5 ролей) — HTML/CSS/JS | `www/` |
| Разработчик Web и мультимедийных приложений | 26 CGI-сценариев: проверка данных, вывод данных сервера, чтение/запись БД, JSON-API, SVG, CSV | `cgi-bin/`, `app/`, `server/` |
| Администратор баз данных | 49 таблиц, 9 представлений, 75 функций + процедура, 18 триггеров, 158 ограничений, 5 ролей СУБД, аудит | `db/` |

## Быстрый запуск (Windows)

```powershell
pip install "psycopg[binary]"
copy config.example.ini config.ini          # при необходимости поменять пароли ролей
python db/deploy.py --drop                  # создаст роли, БД hotel и демо-данные (спросит пароль postgres)
# если пароль не принимается во встроенном терминале IDE:  .\db\deploy.ps1
python main.py                              # сайт: http://127.0.0.1:8080/   портал: http://127.0.0.1:8080/cgi-bin/login.py
python -m unittest tests.test_e2e -v        # 7 сквозных испытаний
python docs/make_screenshots.py             # скриншоты для отчёта -> docs/img
```

## Запуск в Docker (без установки PostgreSQL и Python)

Нужен Docker Desktop (запущенный). Из корня проекта:

```powershell
docker compose up --build -d      # собрать и запустить; сайт: http://localhost:8080/
docker logs -f hotel_web           # журнал Apache и CGI
docker compose down               # остановить (БД сохраняется в томе pgdata)
docker compose down -v            # остановить и удалить БД (при следующем запуске создастся заново)
```

Контейнеры: `hotel_db` — PostgreSQL 17 (с компьютера доступен на localhost:5433, суперпользователь postgres / `Postgres#Hotel2026`),
`hotel_web` — Apache 2.4 + mod_cgid + Python 3.13 (`Dockerfile`, `docker/`); пароль и часовой пояс — в `.env-docker`. При первом старте `hotel_web` сам создаёт БД hotel
сценарием `db/deploy.py` с демо-данными. Порт 8080 не должен быть занят (`python main.py` в это время не запускать).

## Учётные записи

Портал сотрудников (`/cgi-bin/login.py`):

| Логин | Пароль | Роль | Рабочее место |
|---|---|---|---|
| reception, reception2 | Reception2026 | администратор приёма | шахматка, брони, гости, касса, уборка, находки, заявки |
| maid1 / maid2 / maid3 | Maid2026 | горничная (этажи 1–3 / 4–6 / 7–9) | уборка с чек-листом, находки, склад, заявки |
| engineer | Engineer2026 | инженер | заявки на ремонт |
| manager | Manager2026 | менеджер | всё + отчёты, тарифы и акции, сайт и отзывы, персонал |
| admin | Admin2026 | администратор системы | всё + учётные записи, журналы, настройки, данные сервера |

Сайт для гостей: личный кабинет `guest@example.com / Guest2026`, промокод `WELCOME10` (−10%).
Без входа на сайте можно только смотреть номера и искать свободные даты; бронирование, оплата, отмена и отзыв — только после входа в личный кабинет и только по своим броням (проверяется и в СУБД).
Онлайн-оплата демонстрационная — реквизиты карты не запрашиваются и не хранятся.

## Роли СУБД

| Роль | Группа | Права |
|---|---|---|
| hotel_dba | hotel_admins → hotel_owner | всё, включая DDL и журналы |
| hotel_web | hotel_operators | портал: SELECT; деньги/брони/уборка — **только** функции; справочники и контент — DML под CHECK/FK |
| hotel_analyst | hotel_readers | только чтение отчётов, без ПДн |
| hotel_public | hotel_guests | сайт: только 14 функций гостевого портала и представления `v_public_*` |

Ограничение подключений — `db/pg_hba.conf.sample` (все 4 роли входа, включая `hotel_public`; строки `trust` из стандартного `pg_hba.conf` нужно удалить, иначе прикладные роли пускают даже в служебную БД `postgres`), параметры сервера — `db/postgresql.conf.sample`. Проверено на PostgreSQL 17 и 18.

**Перед показом или снятием скриншотов пересоздайте БД** (`python db/deploy.py --drop` или `.\db\deploy.ps1`): тесты добавляют брони, платежи и черновики новостей.

## Структура

```
db/        01–10 *.sql, deploy.py, образцы pg_hba.conf / postgresql.conf
app/       cgi_io (CGI/1.1), validate, db, web, html, crud, forms, labels, config
cgi-bin/   26 CGI-сценариев (портал сотрудников, public_api.py для сайта)
www/       index.html, account.html, static/ (site.css/js, style.css, app.js, img/*.svg)
server/    run_server.py (отладочный CGI-сервер), apache-hotel.conf
tests/     test_e2e.py
docs/      отчёт .docx/.pdf, img/, make_screenshots.py, make_images.py
```
