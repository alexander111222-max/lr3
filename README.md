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
python main.py                              # сайт: http://127.0.0.1:8080/   портал: http://127.0.0.1:8080/cgi-bin/login.py
python -m unittest tests.test_e2e -v        # 7 сквозных испытаний
python docs/make_screenshots.py             # скриншоты для отчёта -> docs/img
```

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
Онлайн-оплата демонстрационная — реквизиты карты не запрашиваются и не хранятся.

## Роли СУБД

| Роль | Группа | Права |
|---|---|---|
| hotel_dba | hotel_admins → hotel_owner | всё, включая DDL и журналы |
| hotel_web | hotel_operators | портал: SELECT; деньги/брони/уборка — **только** функции; справочники и контент — DML под CHECK/FK |
| hotel_analyst | hotel_readers | только чтение отчётов, без ПДн |
| hotel_public | hotel_guests | сайт: только 14 функций гостевого портала и представления `v_public_*` |

Ограничение подключений — `db/pg_hba.conf.sample`, параметры сервера — `db/postgresql.conf.sample`.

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
