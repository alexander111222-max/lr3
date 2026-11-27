-- =====================================================================
-- АИС «Гостиница». Скрипт 06: справочники и демонстрационные данные
-- Даты демонстрационных броней рассчитываются от текущей даты.
-- Учётные записи сотрудников (логин / пароль) — см. README.md
-- =====================================================================
SET ROLE hotel_owner;
SET search_path = hotel, public;
SELECT set_config('hotel.app_user', 'seed', false);

-- Категории номеров (ЛР1, п. 1.1)
INSERT INTO room_category (name, capacity, extra_beds, area_m2, description) VALUES
    ('Стандарт',   2, 1, 22, 'Двухместный номер, душ, ТВ, рабочий стол'),
    ('Улучшенный', 2, 1, 28, 'Увеличенная площадь, вид на город, кофемашина'),
    ('Полулюкс',   2, 2, 40, 'Гостиная зона, ванна, мини-бар'),
    ('Люкс',       2, 2, 60, 'Спальня и гостиная, панорамные окна, джакузи');

-- Номерной фонд: 120 номеров (78 / 26 / 12 / 4)
INSERT INTO room (room_number, floor, category_id)
SELECT f * 100 + n, f, 1 FROM generate_series(1, 6) f, generate_series(1, 13) n;          -- Стандарт 78
INSERT INTO room (room_number, floor, category_id)
SELECT f * 100 + n, f, 2 FROM generate_series(7, 8) f, generate_series(1, 13) n;          -- Улучшенный 26
INSERT INTO room (room_number, floor, category_id)
SELECT n, n / 100, 3 FROM (SELECT generate_series(814, 817) UNION ALL SELECT generate_series(905, 912)) s(n);  -- Полулюкс 12
INSERT INTO room (room_number, floor, category_id)
SELECT n, 9, 4 FROM generate_series(901, 904) n;                                          -- Люкс 4

-- Сезонные тарифы 2026–2027 (без пересечений периодов)
INSERT INTO tariff (category_id, name, price_per_night, valid_from, valid_to, cancel_terms)
SELECT c.category_id, p.name || ' — ' || c.name, round(b.base * p.k / 100) * 100, p.f, p.t,
       'Бесплатная отмена не позднее чем за 24 часа до 12:00 дня заезда'
  FROM room_category c
  JOIN (VALUES ('Стандарт', 4500), ('Улучшенный', 6500), ('Полулюкс', 9500), ('Люкс', 16000)) b(name, base)
       ON b.name = c.name
 CROSS JOIN (VALUES
        ('Базовый',      1.00, DATE '2026-01-11', DATE '2026-05-31'),
        ('Летний',       1.20, DATE '2026-06-01', DATE '2026-08-31'),
        ('Базовый',      1.00, DATE '2026-09-01', DATE '2026-12-24'),
        ('Новогодний',   1.35, DATE '2026-12-25', DATE '2027-01-10'),
        ('Базовый',      1.00, DATE '2027-01-11', DATE '2027-05-31'),
        ('Летний',       1.20, DATE '2027-06-01', DATE '2027-08-31'),
        ('Базовый',      1.00, DATE '2027-09-01', DATE '2027-12-24'),
        ('Новогодний',   1.35, DATE '2027-12-25', DATE '2028-01-10')) p(name, k, f, t);

-- Дополнительные услуги
INSERT INTO service (name, price, included_in_tariff) VALUES
    ('Завтрак «шведский стол»', 0, true),
    ('Питание в номер',       1200, false),
    ('Трансфер аэропорт — отель', 2500, false),
    ('Прачечная (комплект)',   700, false),
    ('Парковка (сутки)',       500, false),
    ('Бизнес-зал (час)',      1500, false);

-- Сотрудники (пароли хранятся только в виде bcrypt-хеша)
INSERT INTO employee (full_name, role, login, password_hash, floors) VALUES
    ('Смирнова Анна Сергеевна',   'receptionist', 'reception', crypt('Reception2026', gen_salt('bf', 8)), NULL),
    ('Козлова Мария Ивановна',    'maid',         'maid1',     crypt('Maid2026',      gen_salt('bf', 8)), '{1,2,3}'),
    ('Петрова Ольга Николаевна',  'maid',         'maid2',     crypt('Maid2026',      gen_salt('bf', 8)), '{4,5,6}'),
    ('Иванова Елена Петровна',    'maid',         'maid3',     crypt('Maid2026',      gen_salt('bf', 8)), '{7,8,9}'),
    ('Волков Дмитрий Андреевич',  'manager',      'manager',   crypt('Manager2026',   gen_salt('bf', 8)), NULL),
    ('Кузнецов Алексей Олегович', 'sysadmin',     'admin',     crypt('Admin2026',     gen_salt('bf', 8)), NULL);

-- Гости
INSERT INTO guest (last_name, first_name, middle_name, birth_date, doc_type, doc_number, doc_issued_by,
                   doc_issue_date, phone, email, loyalty) VALUES
    ('Соколов',  'Игорь',     'Викторович',  '1985-03-14', 'passport_rf', '4010 123456', 'ГУ МВД России по г. Санкт-Петербургу', '2015-04-02', '+79111234567', 'sokolov@mail.ru',  'frequent'),
    ('Морозова', 'Татьяна',   'Алексеевна',  '1992-07-21', 'passport_rf', '4512 654321', 'ОУФМС России по г. Москве',            '2012-08-10', '+79217654321', 'morozova@yandex.ru', 'regular'),
    ('Новиков',  'Сергей',    'Павлович',    '1978-11-02', 'passport_rf', '4003 112233', 'ТП УФМС по Ленинградской обл.',        '2003-12-01', '+79052223344', NULL,                 'corporate'),
    ('Лебедева', 'Ксения',    'Игоревна',    '1999-01-30', 'passport_rf', '4019 445566', 'ГУ МВД России по г. Санкт-Петербургу', '2019-02-15', '+79533334455', 'lebedeva@gmail.com', 'regular'),
    ('Müller',   'Hans',      NULL,          '1970-05-09', 'foreign_passport', 'C01X00T47', 'Stadt Berlin',                      '2018-06-20', '+4915112345678', 'h.mueller@web.de', 'regular'),
    ('Егоров',   'Павел',     'Сергеевич',   '1988-09-17', 'passport_rf', '4114 778899', 'ОУФМС России по Псковской обл.',       '2008-10-05', '+79814445566', NULL,                 'regular'),
    ('Васильева','Наталья',   'Олеговна',    '1983-12-25', 'passport_rf', '4007 990011', 'ГУ МВД России по г. Санкт-Петербургу', '2007-01-20', '+79215556677', 'nvas@mail.ru',       'frequent'),
    ('Фёдоров',  'Андрей',    'Михайлович',  '1995-04-04', 'passport_rf', '4615 220033', 'ГУ МВД России по Московской обл.',     '2015-05-12', '+79166667788', NULL,                 'regular'),
    ('Орлова',   'Виктория',  'Денисовна',   '2001-08-08', 'passport_rf', '4021 330044', 'ГУ МВД России по г. Санкт-Петербургу', '2021-09-01', '+79627778899', 'orlova@ya.ru',       'regular'),
    ('Ким',      'Роман',     'Евгеньевич',  '1990-02-12', 'passport_rf', '4110 440055', 'ОУФМС России по Новгородской обл.',    '2010-03-03', '+79098889900', NULL,                 'corporate');

-- Дополнительные гости (сгенерированные) для объёма истории проживаний
INSERT INTO guest (last_name, first_name, middle_name, birth_date, doc_type, doc_number, phone, loyalty)
SELECT (ARRAY['Иванов','Петров','Сидоров','Кузьмин','Попов','Зайцев','Павлов','Семенов','Голубев','Виноградов'])[1 + i % 10]
           || CASE WHEN i % 2 = 0 THEN 'а' ELSE '' END,
       CASE WHEN i % 2 = 0 THEN (ARRAY['Анна','Мария','Елена','Ольга','Ирина'])[1 + i % 5]
            ELSE (ARRAY['Иван','Олег','Денис','Максим','Артём'])[1 + i % 5] END,
       NULL, DATE '1960-01-01' + (i * 211) % 15000, 'passport_rf',
       lpad((4000 + i)::text, 4, '0') || ' ' || lpad((500000 + i * 37)::text, 6, '0'),
       '+7900' || lpad((1000000 + i * 7919)::text, 7, '0'),
       (ARRAY['regular','regular','regular','frequent','corporate']::loyalty_status[])[1 + i % 5]
  FROM generate_series(1, 50) i;

-- ---------------------------------------------------------------------
-- Демонстрационные бронирования (через хранимые функции — счета формируются автоматически)
-- ---------------------------------------------------------------------
DO $$
DECLARE
    d date := current_date;
    v_b bigint;
    v_room int;
    v_guests int := (SELECT count(*) FROM guest);
    v_in date;
    v_nights int;
    v_channels sales_channel[] := '{phone,front_desk,website,aggregator,website,aggregator}';
    v_rec int := (SELECT employee_id FROM employee WHERE login = 'reception');
BEGIN
    PERFORM setseed(0.42);

    -- история за последние 30 дней: завершённые проживания (для отчётов), без пересечений по номеру
    FOR v_room IN SELECT room_id FROM room
                   WHERE room_number NOT IN (105, 110, 204, 207, 301, 612, 702, 711, 815, 901)
                   ORDER BY room_number LOOP
        v_in := d - 30 + floor(random() * 3)::int;
        LOOP
            v_nights := 1 + floor(random() * 4)::int;
            EXIT WHEN v_in + v_nights > d - 1;
            v_b := _booking_create(1 + floor(random() * v_guests)::int, v_room, v_in, v_in + v_nights,
                                   1::smallint, v_channels[1 + floor(random() * 6)::int], NULL, v_rec, true);
            PERFORM fn_payment_register(v_b, fn_invoice_balance((SELECT invoice_id FROM invoice WHERE booking_id = v_b)),
                                        (ARRAY['cash','card','online']::payment_method[])[1 + floor(random() * 3)::int], v_rec);
            UPDATE booking SET status = 'checked_in', checked_in_at = v_in + time '15:00' WHERE booking_id = v_b;
            UPDATE booking SET status = 'completed', checked_out_at = v_in + v_nights + time '11:00' WHERE booking_id = v_b;
            PERFORM _invoice_refresh((SELECT invoice_id FROM invoice WHERE booking_id = v_b));
            v_in := v_in + v_nights + floor(random() * 2.2)::int;
        END LOOP;
    END LOOP;

    -- две отменённые брони в истории (одна с удержанием)
    v_b := _booking_create(2, (SELECT room_id FROM room WHERE room_number = 711), d + 3, d + 5, 2::smallint,
                           'website', NULL, NULL, false);
    PERFORM fn_booking_cancel(v_b, v_rec);

    -- текущие проживания
    v_b := _booking_create(1, (SELECT room_id FROM room WHERE room_number = 105), d - 2, d + 2, 2::smallint,
                           'phone', 'Номер для некурящих', v_rec, true);
    PERFORM fn_payment_register(v_b, fn_invoice_balance((SELECT invoice_id FROM invoice WHERE booking_id = v_b)), 'card', v_rec);
    UPDATE booking SET status = 'checked_in', checked_in_at = (d - 2) + time '15:10' WHERE booking_id = v_b;
    UPDATE room SET status = 'occupied' WHERE room_number = 105;
    PERFORM fn_service_add(v_b, 2::smallint, 1, v_rec);

    v_b := _booking_create(3, (SELECT room_id FROM room WHERE room_number = 901), d - 1, d + 1, 2::smallint,
                           'aggregator', NULL, v_rec, true);
    PERFORM fn_payment_register(v_b, (SELECT first_night_cost FROM booking WHERE booking_id = v_b), 'online', v_rec);
    UPDATE booking SET status = 'checked_in', checked_in_at = (d - 1) + time '16:30' WHERE booking_id = v_b;
    UPDATE room SET status = 'occupied' WHERE room_number = 901;
    PERFORM fn_service_add(v_b, 3::smallint, 1, v_rec);    -- трансфер: остаётся задолженность (БП-10)

    v_b := _booking_create(4, (SELECT room_id FROM room WHERE room_number = 204), d - 3, d, 1::smallint,
                           'website', NULL, v_rec, true);
    PERFORM fn_payment_register(v_b, fn_invoice_balance((SELECT invoice_id FROM invoice WHERE booking_id = v_b)), 'online', v_rec);
    UPDATE booking SET status = 'checked_in', checked_in_at = (d - 3) + time '14:20' WHERE booking_id = v_b;
    UPDATE room SET status = 'occupied' WHERE room_number = 204;

    -- заезд сегодня (подтверждена, первые сутки оплачены)
    v_b := _booking_create(6, (SELECT room_id FROM room WHERE room_number = 110), d, d + 3, 2::smallint,
                           'phone', 'Поздний заезд около 22:00', v_rec, false);
    PERFORM fn_payment_register(v_b, (SELECT first_night_cost FROM booking WHERE booking_id = v_b), 'card', v_rec);

    -- будущие брони
    v_b := _booking_create(7, (SELECT room_id FROM room WHERE room_number = 815), d + 5, d + 8, 3::smallint,
                           'aggregator', NULL, NULL, false);
    PERFORM fn_payment_register(v_b, (SELECT first_night_cost FROM booking WHERE booking_id = v_b), 'online', NULL);
    v_b := _booking_create(5, (SELECT room_id FROM room WHERE room_number = 702), d + 1, d + 4, 1::smallint,
                           'website', 'Trinkgeld', NULL, false);
    PERFORM fn_payment_register(v_b, (SELECT total_cost FROM booking WHERE booking_id = v_b), 'online', NULL);
    -- неоплаченная бронь (будет аннулирована через 60 минут, БП-6)
    PERFORM _booking_create(8, (SELECT room_id FROM room WHERE room_number = 301), d + 10, d + 12, 2::smallint,
                            'phone', NULL, v_rec, false);
END
$$;

-- Номер вне эксплуатации и номер, требующий уборки
SELECT fn_room_out_of_order((SELECT room_id FROM room WHERE room_number = 612), 'Замена сантехники', current_date + 7);
UPDATE room SET status = 'dirty' WHERE room_number = 207;
SELECT _cleaning_create((SELECT room_id FROM room WHERE room_number = 207), 'checkout');

RESET ROLE;
