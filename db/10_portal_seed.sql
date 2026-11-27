-- =====================================================================
-- АИС «Гостиница». Скрипт 10: справочники и демонстрационные данные итогового MVP
-- =====================================================================
SET ROLE hotel_owner;
SET search_path = hotel, public;
SELECT set_config('hotel.app_user', 'seed', false);

-- уведомления и письма, порождённые историческими данными, считаются обработанными
UPDATE notification SET read_at = now();
UPDATE email_outbox SET status = 'sent', sent_at = created_at;

INSERT INTO app_setting (key, value, description) VALUES
    ('hotel_name', 'Гостиница «Невский берег»', 'Название для сайта и документов'),
    ('hotel_stars', '4', 'Категория (звёзд)'),
    ('hotel_phone', '+7 (812) 555-01-01', 'Телефон службы бронирования'),
    ('hotel_email', 'booking@nevsky-bereg.example', 'E-mail службы бронирования'),
    ('hotel_address', 'Санкт-Петербург, наб. реки Мойки, 1', 'Адрес'),
    ('hotel_about', 'Гостиница в историческом центре в пяти минутах от Невского проспекта: 120 номеров четырёх категорий, ресторан, бизнес-зал и круглосуточная служба приёма.', 'Описание для сайта'),
    ('checkin_time', '14:00', 'Расчётное время заезда (БП-4)'),
    ('checkout_time', '12:00', 'Расчётный час выезда (БП-4)'),
    ('max_failed_logins', '5', 'Неудачных попыток входа за 15 минут до блокировки');

UPDATE guest SET citizenship = 'DE' WHERE last_name = 'Müller';

-- Политика отмены (БП-7) и описание категорий
INSERT INTO cancellation_policy (name, free_hours, penalty_nights, description) VALUES
    ('Стандартная', 24, 1, 'Бесплатная отмена не позднее чем за 24 часа до 12:00 дня заезда. При более поздней отмене или неприбытии удерживается стоимость первых суток.');
UPDATE room_category SET policy_id = 1;

-- Удобства
INSERT INTO amenity (name, icon, group_name) VALUES
    ('Wi-Fi', 'wifi', 'Интернет и техника'), ('Телевизор', 'tv', 'Интернет и техника'),
    ('Кондиционер', 'snow', 'Комфорт'), ('Сейф', 'lock', 'Комфорт'), ('Рабочий стол', 'desk', 'Комфорт'),
    ('Гостиная зона', 'sofa', 'Комфорт'), ('Вид на реку', 'view', 'Комфорт'),
    ('Мини-бар', 'bottle', 'Еда и напитки'), ('Кофемашина', 'coffee', 'Еда и напитки'),
    ('Ванна', 'bath', 'Ванная комната'), ('Душ', 'shower', 'Ванная комната'),
    ('Халаты и тапочки', 'robe', 'Ванная комната'), ('Джакузи', 'spa', 'Ванная комната'),
    ('Фен', 'dryer', 'Ванная комната'), ('Косметические принадлежности', 'soap', 'Ванная комната'),
    ('Чайник', 'kettle', 'Еда и напитки'), ('Шумоизоляция', 'quiet', 'Комфорт'), ('Утюг', 'iron', 'Комфорт');
INSERT INTO category_amenity (category_id, amenity_id)
SELECT c.category_id, a.amenity_id FROM room_category c JOIN amenity a ON
    (c.name = 'Стандарт'   AND a.name IN ('Wi-Fi', 'Кондиционер', 'Телевизор', 'Душ', 'Рабочий стол', 'Сейф', 'Фен',
                                           'Косметические принадлежности', 'Чайник', 'Шумоизоляция')) OR
    (c.name = 'Улучшенный' AND a.name IN ('Wi-Fi', 'Кондиционер', 'Телевизор', 'Душ', 'Рабочий стол', 'Сейф', 'Кофемашина',
                                           'Мини-бар', 'Фен', 'Косметические принадлежности', 'Чайник', 'Шумоизоляция', 'Утюг')) OR
    (c.name = 'Полулюкс'   AND a.name IN ('Wi-Fi', 'Кондиционер', 'Телевизор', 'Ванна', 'Сейф', 'Кофемашина', 'Мини-бар',
                                           'Халаты и тапочки', 'Гостиная зона', 'Фен', 'Косметические принадлежности',
                                           'Чайник', 'Шумоизоляция', 'Утюг')) OR
    (c.name = 'Люкс'       AND a.name NOT IN ('Душ', 'Рабочий стол'));
INSERT INTO category_photo (category_id, url, caption, sort_order)
SELECT category_id, '/static/img/rooms/' || slug || '-' || n || '.svg',
       (ARRAY['Спальная зона', 'Зона отдыха', 'Ванная комната', 'Вид из окна', 'Рабочее место'])[n], n
  FROM (VALUES (1, 'standard'), (2, 'superior'), (3, 'junior'), (4, 'suite')) v(category_id, slug),
       generate_series(1, 5) n;

UPDATE room_category SET
    bed_type = CASE name WHEN 'Стандарт' THEN 'Двуспальная кровать 160×200 или две односпальные'
                         WHEN 'Улучшенный' THEN 'Двуспальная кровать 180×200'
                         WHEN 'Полулюкс' THEN 'Двуспальная кровать 180×200 + диван-кровать'
                         ELSE 'Кровать king-size 200×200 + диван-кровать' END,
    view_type = CASE name WHEN 'Стандарт' THEN 'Во двор или на улицу'
                          WHEN 'Улучшенный' THEN 'На город'
                          WHEN 'Полулюкс' THEN 'На набережную Мойки'
                          ELSE 'Панорамный вид на Мойку и исторический центр' END,
    floors_text = CASE name WHEN 'Стандарт' THEN '1–6 этажи' WHEN 'Улучшенный' THEN '7–8 этажи'
                            WHEN 'Полулюкс' THEN '8–9 этажи' ELSE '9 этаж' END,
    long_description = CASE name
        WHEN 'Стандарт' THEN 'Уютный номер площадью 22 м² для одного или двух гостей. Ортопедический матрас, светонепроницаемые шторы и шумоизоляция обеспечат спокойный сон после прогулок по центру города. В номере есть рабочий стол с удобным креслом и розетками у кровати, душевая кабина с тропическим душем и набор косметики. По запросу ставится дополнительная кровать для третьего гостя.'
        WHEN 'Улучшенный' THEN 'Номер площадью 28 м² на верхних этажах с видом на исторический центр. Просторная кровать 180×200, кофемашина с капсулами и мини-бар позволяют начать утро без спешки. Большой рабочий стол и быстрый Wi-Fi подойдут для деловой поездки. Ванная комната с душем, феном и косметикой премиум-класса.'
        WHEN 'Полулюкс' THEN 'Номер площадью 40 м² с отдельной гостиной зоной и окнами на набережную Мойки. В спальне — кровать 180×200, в гостиной — диван-кровать для третьего и четвёртого гостя. Ванная комната с ванной, халаты и тапочки, кофемашина, мини-бар и утюг. Идеален для семейного отдыха или длительного проживания.'
        ELSE 'Самый просторный номер гостиницы — 60 м² на девятом этаже: спальня с кроватью king-size и гостиная с панорамными окнами на Мойку и исторический центр. В ванной комнате — джакузи, халаты и косметика премиум-класса. Для гостей люкса — приоритетное заселение, поздний выезд по запросу и бесплатный трансфер из аэропорта Пулково.' END;

-- Сезоны и привязка тарифов
INSERT INTO season (name, date_from, date_to, coefficient) VALUES
    ('Базовый 2026 (весна)', '2026-01-11', '2026-05-31', 1.00), ('Лето 2026', '2026-06-01', '2026-08-31', 1.20),
    ('Базовый 2026 (осень)', '2026-09-01', '2026-12-24', 1.00), ('Новогодний 2026/27', '2026-12-25', '2027-01-10', 1.35),
    ('Базовый 2027 (весна)', '2027-01-11', '2027-05-31', 1.00), ('Лето 2027', '2027-06-01', '2027-08-31', 1.20),
    ('Базовый 2027 (осень)', '2027-09-01', '2027-12-24', 1.00), ('Новогодний 2027/28', '2027-12-25', '2028-01-10', 1.35);
UPDATE tariff t SET season_id = s.season_id FROM season s WHERE s.date_from = t.valid_from;

-- Промокоды и квоты агрегаторов
INSERT INTO promo_code (code, discount_pct, valid_from, valid_to, max_uses, description) VALUES
    ('WELCOME10', 10, current_date - 30, current_date + 365, 500, 'Скидка 10% на первое бронирование на сайте'),
    ('WINTER15', 15, '2026-12-01', '2027-02-28', 100, 'Зимняя акция'),
    ('SPRING5', 5, '2026-03-01', '2026-05-31', 50, 'Весенняя акция (завершена)');
INSERT INTO channel_quota (channel, category_id, quota_date, rooms)
SELECT 'aggregator', c.category_id, d::date, CASE c.category_id WHEN 1 THEN 20 WHEN 2 THEN 6 ELSE 2 END
  FROM room_category c, generate_series(current_date, current_date + 13, interval '1 day') d;

-- Персонал
INSERT INTO department (name) VALUES ('Служба приёма и размещения'), ('Хозяйственная служба'),
                                     ('Инженерная служба'), ('Администрация');
INSERT INTO job_position (department_id, name) VALUES
    (1, 'Администратор службы приёма'), (2, 'Горничная'), (2, 'Супервайзер хозяйственной службы'),
    (3, 'Инженер по эксплуатации'), (4, 'Менеджер гостиницы'), (4, 'Администратор информационной системы');
INSERT INTO employee (full_name, role, login, password_hash, phone) VALUES
    ('Соловьёв Николай Петрович', 'engineer', 'engineer', crypt('Engineer2026', gen_salt('bf', 8)), '+79210001122'),
    ('Белова Ирина Андреевна', 'receptionist', 'reception2', crypt('Reception2026', gen_salt('bf', 8)), '+79210003344');
UPDATE employee e SET position_id = p.position_id, hired_at = current_date - (e.employee_id * 97 % 1500)
  FROM job_position p
 WHERE p.name = CASE e.role WHEN 'receptionist' THEN 'Администратор службы приёма' WHEN 'maid' THEN 'Горничная'
                             WHEN 'engineer' THEN 'Инженер по эксплуатации' WHEN 'manager' THEN 'Менеджер гостиницы'
                             ELSE 'Администратор информационной системы' END;
UPDATE employee SET phone = '+7921' || lpad((1000000 + employee_id * 1373)::text, 7, '0') WHERE phone IS NULL;

-- График смен на две недели
INSERT INTO work_shift (employee_id, shift_date, starts_at, ends_at, note)
SELECT e.employee_id, d::date,
       CASE WHEN e.role = 'receptionist' AND (e.employee_id + extract(doy FROM d)::int) % 2 = 1 THEN time '20:00'
            WHEN e.role = 'receptionist' THEN time '08:00' WHEN e.role = 'maid' THEN time '09:00' ELSE time '09:00' END,
       CASE WHEN e.role = 'receptionist' AND (e.employee_id + extract(doy FROM d)::int) % 2 = 1 THEN time '08:00'
            WHEN e.role = 'receptionist' THEN time '20:00' WHEN e.role = 'maid' THEN time '18:00' ELSE time '18:00' END,
       NULL
  FROM employee e, generate_series(current_date - 3, current_date + 10, interval '1 day') d
 WHERE e.role <> 'sysadmin' AND (e.role = 'receptionist' OR extract(isodow FROM d) < 6
                                 OR (e.role = 'maid' AND e.employee_id % 2 = extract(isodow FROM d)::int % 2));

-- Чек-листы уборки
INSERT INTO cleaning_checklist_item (type, name, sort_order)
SELECT t.type::cleaning_type, i.name, i.ord FROM
  (VALUES ('daily'), ('checkout'), ('general')) t(type),
  LATERAL (VALUES ('Заправить кровать', 1), ('Убрать санузел', 2), ('Вынести мусор', 3), ('Пополнить косметику', 4)) i(name, ord)
UNION ALL
SELECT t.type::cleaning_type, i.name, i.ord FROM
  (VALUES ('checkout'), ('general')) t(type),
  LATERAL (VALUES ('Сменить постельное бельё и полотенца', 5), ('Влажная уборка пола', 6),
                  ('Проверить мини-бар', 7), ('Проверить забытые вещи', 8)) i(name, ord)
UNION ALL
SELECT 'general', i.name, i.ord FROM
  (VALUES ('Мытьё окон', 9), ('Чистка ковров и штор', 10), ('Проверка техники', 11)) i(name, ord);

-- Склад расходных материалов
INSERT INTO inventory_item (name, unit, quantity, min_quantity, per_cleaning) VALUES
    ('Шампунь (флакон 30 мл)', 'шт', 640, 150, 2), ('Гель для душа (флакон 30 мл)', 'шт', 610, 150, 2),
    ('Мыло (30 г)', 'шт', 480, 120, 2), ('Туалетная бумага', 'рул', 900, 200, 2),
    ('Пакеты для мусора', 'шт', 1500, 300, 3), ('Чистящее средство', 'л', 60, 15, 0.1),
    ('Тапочки одноразовые', 'пара', 230, 100, 1), ('Капсулы для кофемашины', 'шт', 160, 200, 0);
INSERT INTO inventory_movement (item_id, delta, reason, employee_id)
SELECT item_id, quantity, 'Начальный остаток', (SELECT employee_id FROM employee WHERE login = 'manager')
  FROM inventory_item;

INSERT INTO minibar_item (name, price) VALUES
    ('Вода минеральная 0,5 л', 150), ('Кола 0,33 л', 250), ('Сок 0,2 л', 220), ('Орешки 50 г', 300),
    ('Шоколад 100 г', 280), ('Пиво 0,33 л', 400);

-- Новости и FAQ
INSERT INTO news (title, body, published_at, author_id) VALUES
    ('Открыт обновлённый ресторан на крыше', 'С 1 ноября ресторан на девятом этаже работает после реконструкции: панорамный вид на Мойку и новое сезонное меню.', now() - interval '20 days', 5),
    ('Зимняя акция: −15% по промокоду WINTER15', 'Бронируйте проживание с 1 декабря по 28 февраля на сайте с промокодом WINTER15 и получите скидку 15% на проживание.', now() - interval '6 days', 5),
    ('Бесплатный трансфер для гостей «Люкса»', 'Гостям номеров категории «Люкс» трансфер из аэропорта Пулково предоставляется бесплатно — сообщите время прилёта при бронировании.', now() - interval '2 days', 5);
INSERT INTO faq (question, answer, sort_order) VALUES
    ('Во сколько заезд и выезд?', 'Заезд с 14:00, выезд до 12:00. Ранний заезд до 14:00 и поздний выезд до 18:00 оплачиваются как полсуток, после 18:00 — как полные сутки.', 1),
    ('Как подтвердить бронирование?', 'Бронирование подтверждается после оплаты первых суток. Неоплаченная бронь автоматически аннулируется через 60 минут.', 2),
    ('Можно ли отменить бронь бесплатно?', 'Да, не позднее чем за 24 часа до 12:00 дня заезда. При более поздней отмене удерживается стоимость первых суток.', 3),
    ('Какие документы нужны при заселении?', 'Паспорт гражданина РФ или иностранный паспорт для каждого гостя старше 14 лет.', 4),
    ('Есть ли парковка?', 'Да, охраняемая парковка во дворе — 500 ₽ в сутки. Количество мест ограничено.', 5),
    ('Входит ли завтрак в стоимость?', 'Да, завтрак «шведский стол» включён во все тарифы, с 7:00 до 11:00.', 6),
    ('Как получить скидку постоянного гостя?', 'После трёх проживаний вы автоматически получаете статус «Постоянный гость» и скидку 10% на проживание.', 7);

-- Отзывы по завершённым проживаниям
INSERT INTO review (booking_id, rating, title, body, status, created_at, reply, replied_by, replied_at)
SELECT b.booking_id, r.rating, r.title, r.body, 'published', b.checked_out_at + interval '1 day',
       CASE WHEN r.rating < 5 THEN 'Спасибо за отзыв! Учтём ваши замечания.' END,
       CASE WHEN r.rating < 5 THEN 5 END, CASE WHEN r.rating < 5 THEN b.checked_out_at + interval '2 days' END
  FROM (SELECT booking_id, checked_out_at, row_number() OVER (ORDER BY k, category_id) rn
          FROM (SELECT b.booking_id, b.checked_out_at, r.category_id,
                       row_number() OVER (PARTITION BY r.category_id ORDER BY b.booking_id) k
                  FROM booking b JOIN room r USING (room_id) WHERE b.status = 'completed') x
         WHERE k <= 3) b
  JOIN (VALUES
        (1, 5, 'Отличное расположение', 'Номер чистый, персонал очень вежливый, до Невского пять минут пешком.'),
        (2, 5, 'Вернёмся ещё', 'Прекрасный завтрак и тихий номер окнами во двор. Заселили быстро.'),
        (3, 4, 'Хорошо, но шумно', 'Всё понравилось, но вечером было слышно ресторан на крыше.'),
        (4, 5, 'Лучший сервис', 'Администратор помогла с билетами в театр, номер убирали каждый день.'),
        (5, 4, 'Уютно', 'Небольшой, но очень уютный стандартный номер, удобная кровать.'),
        (6, 5, 'Вид на Мойку', 'Из улучшенного номера потрясающий вид, кофемашина в номере — плюс.'),
        (7, 3, 'Нормально', 'Слабый Wi-Fi в номере на третьем этаже, в остальном без замечаний.'),
        (8, 5, 'Рекомендую', 'Гостиница для деловой поездки — бизнес-зал и тишина.'),
        (9, 5, 'Чисто и спокойно', 'Чистота идеальная, персонал внимательный.'),
        (10, 4, 'Хорошее соотношение цены и качества', 'За свои деньги отличный вариант в центре.'),
        (11, 5, 'Прекрасный люкс', 'Джакузи и гостиная зона — отдохнули отлично.'),
        (12, 5, 'Спасибо!', 'Всё было на высшем уровне.')) r(rn, rating, title, body) USING (rn);
-- один отзыв на модерации
INSERT INTO review (booking_id, rating, title, body)
SELECT booking_id, 2, 'Долго ждали заселения', 'Пришлось ждать номер 40 минут, хотя приехали после 14:00.'
  FROM booking WHERE status = 'completed' AND booking_id NOT IN (SELECT booking_id FROM review) ORDER BY booking_id DESC LIMIT 1;

-- Обращения, подписки
INSERT INTO contact_message (name, email, phone, subject, body) VALUES
    ('Анна Ковалёва', 'kovaleva@example.com', '+79112223344', 'Групповое бронирование', 'Здравствуйте! Нужно 8 номеров на конференцию 15–17 марта. Есть ли корпоративные условия?'),
    ('Peter Schmidt', 'p.schmidt@example.de', NULL, 'Late check-out', 'Is it possible to stay until 16:00 on my departure day?');
INSERT INTO newsletter_subscription (email) VALUES ('kovaleva@example.com'), ('ivanov.travel@example.com'), ('nvas@mail.ru');

-- Учётная запись гостя для демонстрации сайта (guest@example.com / Guest2026)
INSERT INTO guest_account (email, password_hash, full_name, phone, guest_id)
VALUES ('guest@example.com', crypt('Guest2026', gen_salt('bf', 8)), 'Соколов Игорь', '+79111234567', 1);

-- Заявки на ремонт и бюро находок
INSERT INTO maintenance_request (room_id, description, priority, status, reported_by, assigned_to, room_blocked, created_at)
VALUES ((SELECT room_id FROM room WHERE room_number = 612), 'Замена сантехники: течь под раковиной, требуется замена смесителя', 'high',
        'in_progress', 5, (SELECT employee_id FROM employee WHERE login = 'engineer'), true, now() - interval '1 day'),
       ((SELECT room_id FROM room WHERE room_number = 305), 'Не работает пульт телевизора', 'low', 'new', 2, NULL, false, now() - interval '3 hours');
INSERT INTO maintenance_request (room_id, location, description, priority, status, reported_by, assigned_to, created_at, resolved_at, resolution)
VALUES (NULL, 'Лифт №2', 'Скрип дверей лифта', 'normal', 'done', 1, (SELECT employee_id FROM employee WHERE login = 'engineer'),
        now() - interval '5 days', now() - interval '4 days', 'Смазаны направляющие, вызов сервисной организации не потребовался');
INSERT INTO lost_found_item (room_id, description, found_at, found_by, storage_place, status, guest_id, closed_at) VALUES
    ((SELECT room_id FROM room WHERE room_number = 411), 'Зарядное устройство для телефона, белое', now() - interval '6 days', 2, 'Сейф службы приёма', 'returned', 3, now() - interval '2 days'),
    ((SELECT room_id FROM room WHERE room_number = 207), 'Шарф шерстяной, серый', now() - interval '1 day', 2, 'Камера хранения', 'stored', NULL, NULL),
    ((SELECT room_id FROM room WHERE room_number = 803), 'Книга «Петербург» А. Белого', now() - interval '3 days', 4, 'Сейф службы приёма', 'stored', NULL, NULL);

-- Открытая кассовая смена администратора приёма
INSERT INTO cash_shift (employee_id, opening_cash, opened_at)
VALUES ((SELECT employee_id FROM employee WHERE login = 'reception'), 10000, date_trunc('day', now()) + interval '8 hours');

-- Актуальные уведомления (порождённые загрузкой данных считаются прочитанными)
UPDATE notification SET read_at = now() WHERE read_at IS NULL;
SELECT _notify('receptionist', NULL, 'Сегодня заезд VIP-гостя', 'Номер 110, поздний заезд около 22:00', 'index.py');
SELECT _notify('manager', NULL, 'Отзыв ожидает модерации', 'Оценка 2 из 5', 'content.py?tab=reviews');
SELECT _notify('engineer', NULL, 'Заявка: номер 305', 'Не работает пульт телевизора', 'maintenance.py');

RESET ROLE;
