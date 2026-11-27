-- =====================================================================
-- АИС «Гостиница». Скрипт 03: хранимые функции, процедуры и триггеры
--
-- Принцип: прикладная роль hotel_web НЕ имеет прав INSERT/UPDATE/DELETE на
-- таблицы. Все изменения выполняются только через функции SECURITY DEFINER,
-- которые проверяют бизнес-правила БП-1..БП-13 и выполняются атомарно
-- (одна функция = одна транзакция, при ошибке всё откатывается, БТ-17).
-- Ошибки бизнес-правил возвращаются как RAISE EXCEPTION (SQLSTATE P0001)
-- с текстом для пользователя.
-- =====================================================================
SET ROLE hotel_owner;
SET search_path = hotel, public;

-- ---------------------------------------------------------------------
-- Справочные функции
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_booking_status_ru(p booking_status) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE p WHEN 'created' THEN 'Создана' WHEN 'confirmed' THEN 'Подтверждена'
                  WHEN 'checked_in' THEN 'Заселено' WHEN 'completed' THEN 'Завершена'
                  WHEN 'cancelled' THEN 'Отменена' WHEN 'annulled' THEN 'Аннулирована' END
$$;

CREATE OR REPLACE FUNCTION fn_room_status_ru(p room_status) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE p WHEN 'free' THEN 'Свободен' WHEN 'occupied' THEN 'Занят'
                  WHEN 'dirty' THEN 'Требует уборки' WHEN 'cleaning' THEN 'Уборка'
                  WHEN 'out_of_order' THEN 'Вне эксплуатации' END
$$;

-- Цена суток по тарифу, действующему на дату (БП-11)
CREATE OR REPLACE FUNCTION fn_tariff_price(p_category smallint, p_date date) RETURNS numeric
LANGUAGE sql STABLE AS $$
    SELECT price_per_night FROM tariff
     WHERE category_id = p_category AND p_date BETWEEN valid_from AND valid_to
$$;

-- Скидка по статусу лояльности (БП-9: скидки не суммируются, применяется наибольшая)
CREATE OR REPLACE FUNCTION fn_loyalty_discount(p loyalty_status) RETURNS numeric
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE p WHEN 'frequent' THEN 0.10 WHEN 'corporate' THEN 0.05 ELSE 0 END
$$;

-- Посуточный расчёт стоимости проживания (БП-3, БП-9, БП-11)
CREATE OR REPLACE FUNCTION fn_calc_stay_cost(p_category smallint, p_check_in date, p_check_out date,
                                             p_loyalty loyalty_status DEFAULT 'regular')
RETURNS TABLE (stay_date date, price numeric)
LANGUAGE plpgsql STABLE AS $$
DECLARE
    d date;
    v numeric;
    k numeric := 1 - fn_loyalty_discount(p_loyalty);
BEGIN
    IF p_check_in IS NULL OR p_check_out IS NULL OR p_check_out <= p_check_in THEN
        RAISE 'Дата выезда должна быть позже даты заезда (БП-3)';
    END IF;
    FOR d IN SELECT g::date FROM generate_series(p_check_in, p_check_out - 1, interval '1 day') g LOOP
        v := fn_tariff_price(p_category, d);
        IF v IS NULL THEN
            RAISE 'Нет действующего тарифа на % для выбранной категории номера', to_char(d, 'DD.MM.YYYY');
        END IF;
        stay_date := d;
        price := round(v * k, 2);
        RETURN NEXT;
    END LOOP;
END
$$;

-- Остаток задолженности по счёту: начисления (без сторнированных) минус платежи
CREATE OR REPLACE FUNCTION fn_invoice_balance(p_invoice_id bigint) RETURNS numeric
LANGUAGE sql STABLE AS $$
    SELECT coalesce((SELECT sum(amount) FROM invoice_item WHERE invoice_id = p_invoice_id AND NOT is_void), 0)
         - coalesce((SELECT sum(amount) FROM payment WHERE invoice_id = p_invoice_id), 0)
$$;

-- Пересчёт статуса счёта после любой операции
CREATE OR REPLACE FUNCTION _invoice_refresh(p_invoice_id bigint) RETURNS invoice_status
LANGUAGE plpgsql AS $$
DECLARE
    v_total numeric;
    v_paid numeric;
    v_bstatus booking_status;
    v_new invoice_status;
BEGIN
    SELECT b.status INTO v_bstatus FROM invoice i JOIN booking b USING (booking_id) WHERE i.invoice_id = p_invoice_id;
    v_total := coalesce((SELECT sum(amount) FROM invoice_item WHERE invoice_id = p_invoice_id AND NOT is_void), 0);
    v_paid  := coalesce((SELECT sum(amount) FROM payment WHERE invoice_id = p_invoice_id), 0);
    v_new := CASE
        WHEN v_total = 0 AND v_paid = 0 AND v_bstatus IN ('cancelled', 'annulled') THEN 'annulled'
        WHEN v_total = v_paid AND v_bstatus IN ('completed', 'cancelled', 'annulled') THEN 'closed'
        ELSE 'open' END;
    UPDATE invoice SET status = v_new,
                       closed_at = CASE WHEN v_new = 'open' THEN NULL ELSE coalesce(closed_at, now()) END
     WHERE invoice_id = p_invoice_id AND status IS DISTINCT FROM v_new;
    RETURN v_new;
END
$$;

-- ---------------------------------------------------------------------
-- Аутентификация пользователей приложения (ФТ-32)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_login(p_login text, p_password text, p_remote inet DEFAULT NULL, p_hours int DEFAULT 8)
RETURNS TABLE (token text, employee_id int, full_name varchar, role employee_role)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
#variable_conflict use_column
DECLARE
    e employee;
    v_token text;
BEGIN
    SELECT * INTO e FROM employee WHERE login = lower(p_login) AND is_active;
    IF NOT FOUND OR e.password_hash <> crypt(p_password, e.password_hash) THEN
        RETURN;                                   -- пустой результат = неверный логин/пароль
    END IF;
    DELETE FROM app_session WHERE expires_at < now();
    v_token := encode(gen_random_bytes(32), 'hex');
    INSERT INTO app_session (token_hash, employee_id, expires_at, remote_addr)
    VALUES (encode(digest(v_token, 'sha256'), 'hex'), e.employee_id,
            now() + make_interval(hours => least(greatest(p_hours, 1), 24)), p_remote);
    token := v_token; employee_id := e.employee_id; full_name := e.full_name; role := e.role;
    RETURN NEXT;
END
$$;

CREATE OR REPLACE FUNCTION fn_session_user(p_token text)
RETURNS TABLE (employee_id int, login varchar, full_name varchar, role employee_role, floors smallint[])
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = hotel, public AS $$
    SELECT e.employee_id, e.login, e.full_name, e.role, e.floors
      FROM app_session s JOIN employee e USING (employee_id)
     WHERE s.token_hash = encode(digest(p_token, 'sha256'), 'hex')
       AND s.expires_at > now() AND e.is_active
$$;

CREATE OR REPLACE FUNCTION fn_logout(p_token text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = hotel, public AS $$
    DELETE FROM app_session WHERE token_hash = encode(digest(p_token, 'sha256'), 'hex')
$$;

-- ---------------------------------------------------------------------
-- Ф3. Карточка гостя (ФТ-13, ФТ-17)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_guest_save(
    p_guest_id int, p_last_name text, p_first_name text, p_middle_name text, p_birth_date date,
    p_doc_type doc_type, p_doc_number text, p_doc_issued_by text, p_doc_issue_date date,
    p_phone text, p_email text, p_loyalty loyalty_status)
RETURNS int
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    v_id int;
    v_dup int;
BEGIN
    IF p_birth_date > current_date - interval '14 years' THEN
        RAISE 'Гостю должно быть не менее 14 лет (наличие паспорта)';
    END IF;
    IF p_doc_issue_date IS NOT NULL AND p_doc_issue_date > current_date THEN
        RAISE 'Дата выдачи документа не может быть в будущем';
    END IF;
    SELECT guest_id INTO v_dup FROM guest
     WHERE doc_type = p_doc_type AND doc_number = p_doc_number AND NOT is_anonymized
       AND guest_id IS DISTINCT FROM p_guest_id;
    IF FOUND THEN
        RAISE 'Гость с таким документом уже зарегистрирован (карточка №%)', v_dup;
    END IF;

    IF p_guest_id IS NULL THEN
        INSERT INTO guest (last_name, first_name, middle_name, birth_date, doc_type, doc_number,
                           doc_issued_by, doc_issue_date, phone, email, loyalty)
        VALUES (p_last_name, p_first_name, nullif(p_middle_name, ''), p_birth_date, p_doc_type, p_doc_number,
                nullif(p_doc_issued_by, ''), p_doc_issue_date, p_phone, nullif(p_email, ''), p_loyalty)
        RETURNING guest_id INTO v_id;
    ELSE
        UPDATE guest SET last_name = p_last_name, first_name = p_first_name,
                         middle_name = nullif(p_middle_name, ''), birth_date = p_birth_date,
                         doc_type = p_doc_type, doc_number = p_doc_number,
                         doc_issued_by = nullif(p_doc_issued_by, ''), doc_issue_date = p_doc_issue_date,
                         phone = p_phone, email = nullif(p_email, ''), loyalty = p_loyalty
         WHERE guest_id = p_guest_id AND NOT is_anonymized
        RETURNING guest_id INTO v_id;
        IF v_id IS NULL THEN
            RAISE 'Карточка гостя не найдена или обезличена';
        END IF;
    END IF;
    RETURN v_id;
END
$$;

-- Обезличивание персональных данных (ФТ-17, БП-12)
CREATE OR REPLACE FUNCTION fn_guest_anonymize(p_guest_id int) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM booking WHERE guest_id = p_guest_id
                                       AND status IN ('created', 'confirmed', 'checked_in')) THEN
        RAISE 'У гостя есть действующие бронирования — обезличивание невозможно';
    END IF;
    UPDATE guest SET last_name = 'Обезличен', first_name = '№' || guest_id, middle_name = NULL,
                     birth_date = NULL, doc_type = NULL, doc_number = NULL, doc_issued_by = NULL,
                     doc_issue_date = NULL, phone = NULL, email = NULL, is_anonymized = true
     WHERE guest_id = p_guest_id AND NOT is_anonymized;
    IF NOT FOUND THEN
        RAISE 'Карточка гостя не найдена или уже обезличена';
    END IF;
END
$$;

-- ---------------------------------------------------------------------
-- Ф2. Поиск свободных номеров (ФТ-6, БП-1..БП-3)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_find_free_rooms(p_check_in date, p_check_out date,
                                              p_category smallint DEFAULT NULL, p_guests smallint DEFAULT 1)
RETURNS TABLE (room_id int, room_number smallint, floor smallint, category_id smallint,
               category_name varchar, max_guests int, total_cost numeric)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = hotel, public AS $$
#variable_conflict use_column
BEGIN
    IF p_check_out <= p_check_in THEN
        RAISE 'Дата выезда должна быть позже даты заезда (БП-3)';
    END IF;
    IF p_check_in < current_date THEN
        RAISE 'Дата заезда не может быть в прошлом';
    END IF;
    IF p_check_out - p_check_in > 30 THEN
        RAISE 'Максимальный срок проживания по одной брони — 30 суток';
    END IF;
    RETURN QUERY
    WITH cat AS (
        SELECT c.category_id, c.name, (c.capacity + c.extra_beds)::int AS max_guests,
               (SELECT sum(s.price) FROM fn_calc_stay_cost(c.category_id, p_check_in, p_check_out) s) AS cost
          FROM room_category c
         WHERE (p_category IS NULL OR c.category_id = p_category)
           AND c.capacity + c.extra_beds >= coalesce(p_guests, 1)
    )
    SELECT r.room_id, r.room_number, r.floor, cat.category_id, cat.name, cat.max_guests, cat.cost
      FROM room r JOIN cat USING (category_id)
     WHERE r.is_sellable
       AND NOT (r.status = 'out_of_order' AND (r.ooo_until IS NULL OR r.ooo_until >= p_check_in))
       AND NOT EXISTS (SELECT 1 FROM booking b
                        WHERE b.room_id = r.room_id
                          AND b.status IN ('created', 'confirmed', 'checked_in')
                          AND daterange(b.check_in, b.check_out) && daterange(p_check_in, p_check_out))
     ORDER BY cat.category_id, r.room_number;
END
$$;

-- ---------------------------------------------------------------------
-- Ф2. Создание бронирования (ФТ-7) с выставлением счёта
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION _booking_create(p_guest_id int, p_room_id int, p_check_in date, p_check_out date,
                                           p_guests smallint, p_channel sales_channel, p_wishes text,
                                           p_employee_id int, p_allow_past boolean)
RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    g guest;
    v_room record;
    v_id bigint;
    v_inv bigint;
    v_total numeric;
    v_first numeric;
BEGIN
    SELECT * INTO g FROM guest WHERE guest_id = p_guest_id;
    IF NOT FOUND THEN RAISE 'Гость не найден'; END IF;
    IF g.is_anonymized THEN RAISE 'Карточка гостя обезличена — оформление брони невозможно'; END IF;

    -- блокировка строки номера сериализует параллельные попытки забронировать один номер
    SELECT r.*, c.name AS category_name, c.capacity + c.extra_beds AS max_guests
      INTO v_room
      FROM room r JOIN room_category c USING (category_id)
     WHERE r.room_id = p_room_id
       FOR UPDATE OF r;
    IF NOT FOUND THEN RAISE 'Номер не найден'; END IF;

    IF p_check_out <= p_check_in THEN RAISE 'Дата выезда должна быть позже даты заезда (БП-3)'; END IF;
    IF NOT p_allow_past AND p_check_in < current_date THEN RAISE 'Дата заезда не может быть в прошлом'; END IF;
    IF p_check_out - p_check_in > 30 THEN RAISE 'Максимальный срок проживания по одной брони — 30 суток'; END IF;
    IF p_guests > v_room.max_guests THEN
        RAISE 'Число гостей (%) превышает вместимость номера % (%) — БП-2', p_guests, v_room.room_number, v_room.max_guests;
    END IF;
    IF NOT v_room.is_sellable
       OR (v_room.status = 'out_of_order' AND (v_room.ooo_until IS NULL OR v_room.ooo_until >= p_check_in)) THEN
        RAISE 'Номер % недоступен для продажи', v_room.room_number;
    END IF;
    IF EXISTS (SELECT 1 FROM booking b
                WHERE b.room_id = p_room_id AND b.status IN ('created', 'confirmed', 'checked_in')
                  AND daterange(b.check_in, b.check_out) && daterange(p_check_in, p_check_out)) THEN
        RAISE 'Номер % уже забронирован на пересекающиеся даты (БП-1)', v_room.room_number;
    END IF;

    SELECT sum(s.price), (array_agg(s.price ORDER BY s.stay_date))[1]
      INTO v_total, v_first
      FROM fn_calc_stay_cost(v_room.category_id, p_check_in, p_check_out, g.loyalty) s;

    INSERT INTO booking (guest_id, room_id, check_in, check_out, guests_count, channel, employee_id,
                         wishes, total_cost, first_night_cost)
    VALUES (p_guest_id, p_room_id, p_check_in, p_check_out, p_guests, p_channel, p_employee_id,
            nullif(p_wishes, ''), v_total, v_first)
    RETURNING booking_id INTO v_id;

    INSERT INTO invoice (booking_id) VALUES (v_id) RETURNING invoice_id INTO v_inv;

    INSERT INTO invoice_item (invoice_id, kind, description, stay_date, quantity, price, employee_id)
    SELECT v_inv, 'accommodation',
           'Проживание: ' || v_room.category_name || ', номер ' || v_room.room_number
               || CASE WHEN g.loyalty <> 'regular' THEN ' (скидка по программе лояльности)' ELSE '' END,
           s.stay_date, 1, s.price, p_employee_id
      FROM fn_calc_stay_cost(v_room.category_id, p_check_in, p_check_out, g.loyalty) s;

    RETURN v_id;
END
$$;

CREATE OR REPLACE FUNCTION fn_booking_create(p_guest_id int, p_room_id int, p_check_in date, p_check_out date,
                                             p_guests smallint, p_channel sales_channel, p_wishes text,
                                             p_employee_id int)
RETURNS bigint
LANGUAGE sql SECURITY DEFINER SET search_path = hotel, public AS $$
    SELECT _booking_create(p_guest_id, p_room_id, p_check_in, p_check_out, p_guests, p_channel,
                           p_wishes, p_employee_id, false)
$$;

-- ---------------------------------------------------------------------
-- Ф5. Приём платежа (ФТ-27). БП-5: подтверждение брони после оплаты первых суток
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_payment_register(p_booking_id bigint, p_amount numeric,
                                               p_method payment_method, p_employee_id int)
RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    b booking;
    v_inv bigint;
    v_balance numeric;
    v_paid numeric;
    v_id bigint;
BEGIN
    SELECT * INTO b FROM booking WHERE booking_id = p_booking_id FOR UPDATE;
    IF NOT FOUND THEN RAISE 'Бронирование не найдено'; END IF;
    SELECT invoice_id INTO v_inv FROM invoice WHERE booking_id = p_booking_id FOR UPDATE;

    v_balance := fn_invoice_balance(v_inv);
    IF p_amount IS NULL OR p_amount <= 0 THEN RAISE 'Сумма платежа должна быть положительной'; END IF;
    IF v_balance <= 0 THEN RAISE 'По счёту нет задолженности'; END IF;
    IF p_amount > v_balance THEN
        RAISE 'Сумма платежа (% руб.) превышает задолженность по счёту (% руб.)', p_amount, v_balance;
    END IF;

    INSERT INTO payment (invoice_id, amount, method, employee_id)
    VALUES (v_inv, p_amount, p_method, p_employee_id)
    RETURNING payment_id INTO v_id;

    v_paid := coalesce((SELECT sum(amount) FROM payment WHERE invoice_id = v_inv), 0);
    IF b.status = 'created' AND v_paid >= b.first_night_cost THEN
        UPDATE booking SET status = 'confirmed', confirmed_at = now() WHERE booking_id = p_booking_id;
    END IF;
    PERFORM _invoice_refresh(v_inv);
    RETURN v_id;
END
$$;

-- Возврат переплаты (отрицательный остаток по счёту)
CREATE OR REPLACE FUNCTION fn_payment_refund(p_booking_id bigint, p_method payment_method, p_employee_id int)
RETURNS numeric
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    v_inv bigint;
    v_balance numeric;
BEGIN
    SELECT i.invoice_id INTO v_inv FROM invoice i JOIN booking b USING (booking_id)
     WHERE i.booking_id = p_booking_id AND b.status IN ('completed', 'cancelled', 'annulled')
       FOR UPDATE OF i;
    IF NOT FOUND THEN RAISE 'Возврат возможен только по завершённой, отменённой или аннулированной брони'; END IF;
    v_balance := fn_invoice_balance(v_inv);
    IF v_balance >= 0 THEN RAISE 'По счёту нет переплаты'; END IF;
    INSERT INTO payment (invoice_id, amount, method, employee_id) VALUES (v_inv, v_balance, p_method, p_employee_id);
    PERFORM _invoice_refresh(v_inv);
    RETURN -v_balance;
END
$$;

-- ---------------------------------------------------------------------
-- Ф2. Отмена бронирования (ФТ-9, БП-7)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_booking_cancel(p_booking_id bigint, p_employee_id int) RETURNS numeric
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    b booking;
    v_inv bigint;
    v_penalty numeric := 0;
BEGIN
    SELECT * INTO b FROM booking WHERE booking_id = p_booking_id FOR UPDATE;
    IF NOT FOUND THEN RAISE 'Бронирование не найдено'; END IF;
    IF b.status NOT IN ('created', 'confirmed') THEN
        RAISE 'Отмена невозможна: бронь в статусе «%»', fn_booking_status_ru(b.status);
    END IF;
    SELECT invoice_id INTO v_inv FROM invoice WHERE booking_id = p_booking_id;

    -- БП-7: без удержания не позднее чем за 24 часа до расчётного часа (12:00) даты заезда
    IF b.status = 'confirmed' AND localtimestamp > (b.check_in + time '12:00') - interval '24 hours' THEN
        v_penalty := b.first_night_cost;
    END IF;

    UPDATE invoice_item SET is_void = true
     WHERE invoice_id = v_inv AND kind = 'accommodation' AND NOT is_void;
    IF v_penalty > 0 THEN
        INSERT INTO invoice_item (invoice_id, kind, description, quantity, price, employee_id)
        VALUES (v_inv, 'penalty', 'Удержание за отмену менее чем за 24 часа до заезда (БП-7)', 1, v_penalty, p_employee_id);
    END IF;
    UPDATE booking SET status = 'cancelled', cancelled_at = now() WHERE booking_id = p_booking_id;
    PERFORM _invoice_refresh(v_inv);
    RETURN v_penalty;
END
$$;

-- ---------------------------------------------------------------------
-- Ф3. Заселение (ФТ-14, БП-4, БП-5, БП-8)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_check_in(p_booking_id bigint, p_employee_id int) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    b booking;
    r room;
    v_inv bigint;
BEGIN
    SELECT * INTO b FROM booking WHERE booking_id = p_booking_id FOR UPDATE;
    IF NOT FOUND THEN RAISE 'Бронирование не найдено'; END IF;
    IF b.status <> 'confirmed' THEN
        RAISE 'Заселение возможно только по подтверждённой (оплаченной) брони; текущий статус «%» (БП-5)',
              fn_booking_status_ru(b.status);
    END IF;
    IF current_date < b.check_in THEN
        RAISE 'Заселение раньше даты заезда (%) невозможно', to_char(b.check_in, 'DD.MM.YYYY');
    END IF;
    IF current_date >= b.check_out THEN
        RAISE 'Период проживания по брони уже истёк';
    END IF;

    SELECT * INTO r FROM room WHERE room_id = b.room_id FOR UPDATE;
    IF r.status <> 'free' THEN
        RAISE 'Номер % в состоянии «%» — заселение невозможно (БП-8)', r.room_number, fn_room_status_ru(r.status);
    END IF;

    -- БП-4: заселение ранее 14:00 тарифицируется как полусутки
    IF current_date = b.check_in AND localtime < time '14:00' THEN
        SELECT invoice_id INTO v_inv FROM invoice WHERE booking_id = p_booking_id;
        INSERT INTO invoice_item (invoice_id, kind, description, quantity, price, employee_id)
        VALUES (v_inv, 'surcharge', 'Ранний заезд до 14:00 — полсуток (БП-4)', 0.5, b.first_night_cost, p_employee_id);
        PERFORM _invoice_refresh(v_inv);
    END IF;

    UPDATE booking SET status = 'checked_in', checked_in_at = now() WHERE booking_id = p_booking_id;
    UPDATE room SET status = 'occupied' WHERE room_id = b.room_id;
END
$$;

-- ---------------------------------------------------------------------
-- Ф4. Дополнительные услуги (ФТ-19)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_service_add(p_booking_id bigint, p_service_id smallint, p_quantity numeric,
                                          p_employee_id int)
RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    b booking;
    s service;
    v_inv bigint;
    v_id bigint;
BEGIN
    SELECT * INTO b FROM booking WHERE booking_id = p_booking_id FOR UPDATE;
    IF NOT FOUND THEN RAISE 'Бронирование не найдено'; END IF;
    IF b.status <> 'checked_in' THEN RAISE 'Услуги начисляются только проживающим гостям'; END IF;
    SELECT * INTO s FROM service WHERE service_id = p_service_id AND is_active;
    IF NOT FOUND THEN RAISE 'Услуга не найдена или не оказывается'; END IF;
    IF p_quantity IS NULL OR p_quantity <= 0 OR p_quantity > 100 THEN
        RAISE 'Количество должно быть от 1 до 100';
    END IF;
    SELECT invoice_id INTO v_inv FROM invoice WHERE booking_id = p_booking_id;
    INSERT INTO invoice_item (invoice_id, kind, service_id, description, quantity, price, employee_id)
    VALUES (v_inv, 'service', s.service_id,
            s.name || CASE WHEN s.included_in_tariff THEN ' (включено в тариф)' ELSE '' END,
            p_quantity, CASE WHEN s.included_in_tariff THEN 0 ELSE s.price END, p_employee_id)
    RETURNING item_id INTO v_id;
    PERFORM _invoice_refresh(v_inv);
    RETURN v_id;
END
$$;

-- ---------------------------------------------------------------------
-- Ф4.1. Задания на уборку (ФТ-20..ФТ-22)
-- ---------------------------------------------------------------------
-- Автоназначение: горничная, закреплённая за этажом, с наименьшим числом незавершённых заданий
CREATE OR REPLACE FUNCTION fn_cleaning_auto_assign(p_task_id bigint) RETURNS int
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    v_floor smallint;
    v_emp int;
BEGIN
    SELECT r.floor INTO v_floor FROM cleaning_task t JOIN room r USING (room_id) WHERE t.task_id = p_task_id;
    SELECT e.employee_id INTO v_emp
      FROM employee e
     WHERE e.role = 'maid' AND e.is_active AND v_floor = ANY (e.floors)
     ORDER BY (SELECT count(*) FROM cleaning_task t WHERE t.employee_id = e.employee_id AND t.status <> 'done'),
              e.employee_id
     LIMIT 1;
    IF v_emp IS NOT NULL THEN
        UPDATE cleaning_task SET employee_id = v_emp WHERE task_id = p_task_id AND employee_id IS NULL;
    END IF;
    RETURN v_emp;
END
$$;

-- Постановка задания (используется при выселении и вводе номера в эксплуатацию)
CREATE OR REPLACE FUNCTION _cleaning_create(p_room_id int, p_type cleaning_type) RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
    v_id bigint;
BEGIN
    INSERT INTO cleaning_task (room_id, type) VALUES (p_room_id, p_type)
    ON CONFLICT (room_id) WHERE status <> 'done' DO UPDATE SET type = EXCLUDED.type
    RETURNING task_id INTO v_id;
    PERFORM fn_cleaning_auto_assign(v_id);
    RETURN v_id;
END
$$;

CREATE OR REPLACE FUNCTION fn_cleaning_assign(p_task_id bigint, p_maid_id int) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM employee WHERE employee_id = p_maid_id AND role = 'maid' AND is_active) THEN
        RAISE 'Сотрудник не является горничной';
    END IF;
    UPDATE cleaning_task SET employee_id = p_maid_id WHERE task_id = p_task_id AND status <> 'done';
    IF NOT FOUND THEN RAISE 'Задание не найдено или уже выполнено'; END IF;
END
$$;

CREATE OR REPLACE FUNCTION fn_cleaning_start(p_task_id bigint, p_employee_id int) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    t cleaning_task;
BEGIN
    SELECT * INTO t FROM cleaning_task WHERE task_id = p_task_id FOR UPDATE;
    IF NOT FOUND THEN RAISE 'Задание не найдено'; END IF;
    IF t.status <> 'new' THEN RAISE 'Задание уже взято в работу или выполнено'; END IF;
    IF t.employee_id IS NOT NULL AND t.employee_id <> p_employee_id THEN
        RAISE 'Задание назначено другому сотруднику';
    END IF;
    UPDATE cleaning_task SET status = 'in_progress', started_at = now(), employee_id = p_employee_id
     WHERE task_id = p_task_id;
    UPDATE room SET status = 'cleaning' WHERE room_id = t.room_id AND status = 'dirty';
END
$$;

CREATE OR REPLACE FUNCTION fn_cleaning_finish(p_task_id bigint, p_employee_id int) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    t cleaning_task;
BEGIN
    SELECT * INTO t FROM cleaning_task WHERE task_id = p_task_id FOR UPDATE;
    IF NOT FOUND THEN RAISE 'Задание не найдено'; END IF;
    IF t.status <> 'in_progress' THEN RAISE 'Завершить можно только задание, взятое в работу'; END IF;
    IF t.employee_id <> p_employee_id THEN RAISE 'Задание выполняет другой сотрудник'; END IF;
    UPDATE cleaning_task SET status = 'done', finished_at = now() WHERE task_id = p_task_id;
    UPDATE room SET status = 'free' WHERE room_id = t.room_id AND status IN ('dirty', 'cleaning');
END
$$;

-- ---------------------------------------------------------------------
-- Ф3. Выселение (ФТ-16, ФТ-20, БП-4, БП-10)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_check_out(p_booking_id bigint, p_employee_id int) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    b booking;
    v_inv bigint;
    v_qty numeric := 0;
    v_balance numeric;
BEGIN
    SELECT * INTO b FROM booking WHERE booking_id = p_booking_id FOR UPDATE;
    IF NOT FOUND THEN RAISE 'Бронирование не найдено'; END IF;
    IF b.status <> 'checked_in' THEN
        RAISE 'Выселение возможно только для заселённого гостя; текущий статус «%»', fn_booking_status_ru(b.status);
    END IF;
    SELECT invoice_id INTO v_inv FROM invoice WHERE booking_id = p_booking_id FOR UPDATE;

    IF current_date < b.check_out THEN
        -- досрочный выезд: неиспользованные сутки сторнируются (первые сутки начисляются всегда)
        UPDATE invoice_item SET is_void = true
         WHERE invoice_id = v_inv AND kind = 'accommodation' AND NOT is_void
           AND stay_date >= greatest(current_date, b.check_in + 1);
    ELSE
        -- БП-4: выезд позднее 12:00 — полсуток, позднее 18:00 — полные сутки (+ сутки за каждый просроченный день)
        v_qty := (current_date - b.check_out)
               + CASE WHEN localtime > time '18:00' THEN 1 WHEN localtime > time '12:00' THEN 0.5 ELSE 0 END;
        IF v_qty > 0 THEN
            INSERT INTO invoice_item (invoice_id, kind, description, quantity, price, employee_id)
            VALUES (v_inv, 'surcharge', 'Поздний выезд после расчётного часа (БП-4)', v_qty,
                    coalesce((SELECT price FROM invoice_item WHERE invoice_id = v_inv AND kind = 'accommodation'
                               ORDER BY stay_date DESC LIMIT 1), b.first_night_cost),
                    p_employee_id);
        END IF;
    END IF;

    v_balance := fn_invoice_balance(v_inv);
    IF v_balance > 0 THEN
        -- исключение откатывает всю транзакцию, включая начисление за поздний выезд
        RAISE 'Выселение невозможно: задолженность по счёту % руб. (БП-10)', to_char(v_balance, 'FM999G999G990D00');
    END IF;

    UPDATE booking SET status = 'completed', checked_out_at = now() WHERE booking_id = p_booking_id;
    UPDATE room SET status = 'dirty' WHERE room_id = b.room_id;
    PERFORM _invoice_refresh(v_inv);
    RETURN _cleaning_create(b.room_id, 'checkout');
END
$$;

-- ---------------------------------------------------------------------
-- Ф1. Вывод номера из эксплуатации и возврат (ФТ-5)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_room_out_of_order(p_room_id int, p_reason text, p_until date) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    r room;
    v_conflicts text;
BEGIN
    SELECT * INTO r FROM room WHERE room_id = p_room_id FOR UPDATE;
    IF NOT FOUND THEN RAISE 'Номер не найден'; END IF;
    IF r.status = 'occupied' THEN RAISE 'Номер % занят гостем', r.room_number; END IF;
    IF coalesce(trim(p_reason), '') = '' THEN RAISE 'Укажите причину вывода из эксплуатации'; END IF;
    IF p_until IS NOT NULL AND p_until < current_date THEN RAISE 'Дата возврата не может быть в прошлом'; END IF;
    SELECT string_agg('№' || booking_id || ' (' || to_char(check_in, 'DD.MM') || '–' || to_char(check_out, 'DD.MM') || ')', ', ')
      INTO v_conflicts
      FROM booking
     WHERE room_id = p_room_id AND status IN ('created', 'confirmed')
       AND daterange(check_in, check_out) && daterange(current_date, coalesce(p_until, 'infinity'::date), '[]');
    IF v_conflicts IS NOT NULL THEN
        RAISE 'На номер есть бронирования в этот период: %. Сначала переселите гостей', v_conflicts;
    END IF;
    UPDATE room SET status = 'out_of_order', ooo_reason = p_reason, ooo_until = p_until WHERE room_id = p_room_id;
END
$$;

CREATE OR REPLACE FUNCTION fn_room_return(p_room_id int) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
BEGIN
    UPDATE room SET status = 'dirty', ooo_reason = NULL, ooo_until = NULL
     WHERE room_id = p_room_id AND status = 'out_of_order';
    IF NOT FOUND THEN RAISE 'Номер не находится в состоянии «Вне эксплуатации»'; END IF;
    RETURN _cleaning_create(p_room_id, 'general');     -- после ремонта — генеральная уборка
END
$$;

-- ---------------------------------------------------------------------
-- Регламентная процедура (ФТ-10, ФТ-20, ФТ-33, БП-6, БП-12, БП-13)
-- Вызывается CGI-сервисом при открытии главной страницы и может
-- запускаться по расписанию (pgAgent / cron): CALL hotel.sp_housekeeping();
-- ---------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_housekeeping()
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    bk booking;
    v_inv bigint;
    v_task bigint;
BEGIN
    -- БП-6: неоплаченная бронь аннулируется через 60 минут
    FOR bk IN SELECT * FROM booking WHERE status = 'created' AND created_at < now() - interval '60 minutes'
             FOR UPDATE SKIP LOCKED LOOP
        SELECT invoice_id INTO v_inv FROM invoice WHERE booking_id = bk.booking_id;
        UPDATE invoice_item SET is_void = true WHERE invoice_id = v_inv AND NOT is_void;
        UPDATE booking SET status = 'annulled', cancelled_at = now() WHERE booking_id = bk.booking_id;
        PERFORM _invoice_refresh(v_inv);
    END LOOP;

    -- БП-13: неприбытие (no-show) — удержание стоимости первых суток
    FOR bk IN SELECT * FROM booking WHERE status = 'confirmed' AND check_in < current_date
             FOR UPDATE SKIP LOCKED LOOP
        SELECT invoice_id INTO v_inv FROM invoice WHERE booking_id = bk.booking_id;
        UPDATE invoice_item SET is_void = true WHERE invoice_id = v_inv AND kind = 'accommodation' AND NOT is_void;
        INSERT INTO invoice_item (invoice_id, kind, description, quantity, price)
        VALUES (v_inv, 'penalty', 'Неприбытие гостя (no-show) — стоимость первых суток (БП-13)', 1, bk.first_night_cost);
        UPDATE booking SET status = 'annulled', cancelled_at = now() WHERE booking_id = bk.booking_id;
        PERFORM _invoice_refresh(v_inv);
    END LOOP;

    -- ФТ-20: текущая уборка занятых номеров после 10:00 (одно задание в сутки)
    IF localtime >= time '10:00' THEN
        FOR v_task IN
            INSERT INTO cleaning_task (room_id, type)
            SELECT r.room_id, 'daily' FROM room r
             WHERE r.status = 'occupied'
               AND NOT EXISTS (SELECT 1 FROM cleaning_task t
                                WHERE t.room_id = r.room_id
                                  AND (t.status <> 'done' OR t.created_at >= current_date))
            RETURNING task_id
        LOOP
            PERFORM fn_cleaning_auto_assign(v_task);
        END LOOP;
    END IF;

    -- БП-12: обезличивание гостей, выехавших более года назад и не имеющих иных броней
    UPDATE guest g SET last_name = 'Обезличен', first_name = '№' || g.guest_id, middle_name = NULL,
                       birth_date = NULL, doc_type = NULL, doc_number = NULL, doc_issued_by = NULL,
                       doc_issue_date = NULL, phone = NULL, email = NULL, is_anonymized = true
     WHERE NOT g.is_anonymized
       AND EXISTS (SELECT 1 FROM booking b WHERE b.guest_id = g.guest_id)
       AND NOT EXISTS (SELECT 1 FROM booking b WHERE b.guest_id = g.guest_id
                          AND (b.status IN ('created', 'confirmed', 'checked_in')
                               OR b.check_out > current_date - interval '1 year'));

    DELETE FROM app_session WHERE expires_at < now();
END
$$;

-- ---------------------------------------------------------------------
-- Ф6. Отчёты (ФТ-29). SECURITY INVOKER: выполняются с правами вызывающего
-- (роль hotel_analyst читает только необходимые таблицы, без персональных данных)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_report_occupancy(p_from date, p_to date)
RETURNS TABLE (category_name varchar, rooms_count int, nights_available int, nights_sold int,
               occupancy_pct numeric, adr numeric, revenue_accommodation numeric, revenue_other numeric)
LANGUAGE sql STABLE AS $$
    WITH rooms AS (
        SELECT category_id, count(*)::int AS cnt FROM room WHERE is_sellable GROUP BY category_id
    ), items AS (
        SELECT r.category_id, it.kind, it.amount, coalesce(it.stay_date, it.created_at::date) AS d
          FROM invoice_item it
          JOIN invoice i USING (invoice_id)
          JOIN booking b USING (booking_id)
          JOIN room r ON r.room_id = b.room_id
         WHERE NOT it.is_void
    ), agg AS (
        SELECT category_id,
               count(*) FILTER (WHERE kind = 'accommodation')::int AS sold,
               coalesce(sum(amount) FILTER (WHERE kind = 'accommodation'), 0) AS rev_acc,
               coalesce(sum(amount) FILTER (WHERE kind <> 'accommodation'), 0) AS rev_other
          FROM items WHERE d BETWEEN p_from AND p_to GROUP BY category_id
    )
    SELECT c.name, coalesce(rooms.cnt, 0), coalesce(rooms.cnt, 0) * (p_to - p_from + 1),
           coalesce(agg.sold, 0),
           round(100.0 * coalesce(agg.sold, 0) / nullif(coalesce(rooms.cnt, 0) * (p_to - p_from + 1), 0), 1),
           round(coalesce(agg.rev_acc, 0) / nullif(agg.sold, 0), 2),
           coalesce(agg.rev_acc, 0), coalesce(agg.rev_other, 0)
      FROM room_category c
      LEFT JOIN rooms USING (category_id)
      LEFT JOIN agg USING (category_id)
     ORDER BY c.category_id
$$;

CREATE OR REPLACE FUNCTION fn_report_channels(p_from date, p_to date)
RETURNS TABLE (channel sales_channel, bookings int, cancelled int, nights int, revenue numeric)
LANGUAGE sql STABLE AS $$
    SELECT b.channel,
           count(*)::int,
           count(*) FILTER (WHERE b.status IN ('cancelled', 'annulled'))::int,
           sum(b.check_out - b.check_in) FILTER (WHERE b.status NOT IN ('cancelled', 'annulled'))::int,
           coalesce(sum((SELECT sum(it.amount) FROM invoice i JOIN invoice_item it USING (invoice_id)
                          WHERE i.booking_id = b.booking_id AND NOT it.is_void)), 0)
      FROM booking b
     WHERE b.created_at::date BETWEEN p_from AND p_to
     GROUP BY b.channel
     ORDER BY b.channel
$$;

CREATE OR REPLACE FUNCTION fn_report_daily(p_from date, p_to date)
RETURNS TABLE (day date, rooms_sold int, occupancy_pct numeric)
LANGUAGE sql STABLE AS $$
    SELECT d::date,
           count(it.item_id)::int,
           round(100.0 * count(it.item_id) / nullif((SELECT count(*) FROM room WHERE is_sellable), 0), 1)
      FROM generate_series(p_from, p_to, interval '1 day') d
      LEFT JOIN invoice_item it ON it.stay_date = d::date AND it.kind = 'accommodation' AND NOT it.is_void
     GROUP BY d
     ORDER BY d
$$;

-- ---------------------------------------------------------------------
-- Триггеры целостности
-- ---------------------------------------------------------------------
-- БП-2: число гостей не превышает вместимость категории (+ доп. места)
CREATE OR REPLACE FUNCTION trg_booking_capacity() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_max int;
BEGIN
    SELECT c.capacity + c.extra_beds INTO v_max
      FROM room r JOIN room_category c USING (category_id) WHERE r.room_id = NEW.room_id;
    IF NEW.guests_count > v_max THEN
        RAISE 'Число гостей (%) превышает вместимость номера (%) — БП-2', NEW.guests_count, v_max;
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER booking_capacity BEFORE INSERT OR UPDATE OF room_id, guests_count ON booking
    FOR EACH ROW EXECUTE FUNCTION trg_booking_capacity();

-- Диаграмма состояний брони (ЛР1, п. 3.4): допустимые переходы
CREATE OR REPLACE FUNCTION trg_booking_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status = OLD.status THEN
        RETURN NEW;
    END IF;
    IF NOT ((OLD.status = 'created'    AND NEW.status IN ('confirmed', 'cancelled', 'annulled'))
         OR (OLD.status = 'confirmed'  AND NEW.status IN ('checked_in', 'cancelled', 'annulled'))
         OR (OLD.status = 'checked_in' AND NEW.status = 'completed')) THEN
        RAISE 'Недопустимый переход состояния брони: «%» → «%»',
              fn_booking_status_ru(OLD.status), fn_booking_status_ru(NEW.status);
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER booking_transition BEFORE UPDATE OF status ON booking
    FOR EACH ROW EXECUTE FUNCTION trg_booking_transition();

-- Словарь данных: счёт содержит от 1 до 50 позиций
CREATE OR REPLACE FUNCTION trg_invoice_item_limit() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF (SELECT count(*) FROM invoice_item WHERE invoice_id = NEW.invoice_id) >= 50 THEN
        RAISE 'Счёт не может содержать более 50 позиций';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER invoice_item_limit BEFORE INSERT ON invoice_item
    FOR EACH ROW EXECUTE FUNCTION trg_invoice_item_limit();

-- Финансовые документы не удаляются (счёт аннулируется, позиция сторнируется)
CREATE OR REPLACE FUNCTION trg_forbid_delete() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE 'Удаление записей таблицы % запрещено: используйте аннулирование/сторнирование', TG_TABLE_NAME;
END
$$;
CREATE TRIGGER invoice_no_delete      BEFORE DELETE ON invoice      FOR EACH ROW EXECUTE FUNCTION trg_forbid_delete();
CREATE TRIGGER invoice_item_no_delete BEFORE DELETE ON invoice_item FOR EACH ROW EXECUTE FUNCTION trg_forbid_delete();
CREATE TRIGGER payment_no_delete      BEFORE DELETE ON payment      FOR EACH ROW EXECUTE FUNCTION trg_forbid_delete();

-- БТ-15: журнал аудита изменений брони, счёта, платежей и номерного фонда.
-- app_user передаётся CGI-сервисом через set_config('hotel.app_user', login, true)
CREATE OR REPLACE FUNCTION trg_audit() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    v_old jsonb := CASE WHEN TG_OP <> 'INSERT' THEN to_jsonb(OLD) END;
    v_new jsonb := CASE WHEN TG_OP <> 'DELETE' THEN to_jsonb(NEW) END;
BEGIN
    IF TG_OP = 'UPDATE' AND v_old = v_new THEN
        RETURN NULL;
    END IF;
    INSERT INTO audit_log (table_name, record_id, action, old_data, new_data, db_user, app_user)
    VALUES (TG_TABLE_NAME, (coalesce(v_new, v_old) ->> TG_ARGV[0])::bigint, left(TG_OP, 1),
            v_old, v_new, session_user, nullif(current_setting('hotel.app_user', true), ''));
    RETURN NULL;
END
$$;
CREATE TRIGGER audit_booking      AFTER INSERT OR UPDATE OR DELETE ON booking      FOR EACH ROW EXECUTE FUNCTION trg_audit('booking_id');
CREATE TRIGGER audit_invoice      AFTER INSERT OR UPDATE OR DELETE ON invoice      FOR EACH ROW EXECUTE FUNCTION trg_audit('invoice_id');
CREATE TRIGGER audit_invoice_item AFTER INSERT OR UPDATE OR DELETE ON invoice_item FOR EACH ROW EXECUTE FUNCTION trg_audit('item_id');
CREATE TRIGGER audit_payment      AFTER INSERT OR UPDATE OR DELETE ON payment      FOR EACH ROW EXECUTE FUNCTION trg_audit('payment_id');
CREATE TRIGGER audit_room         AFTER INSERT OR UPDATE OR DELETE ON room         FOR EACH ROW EXECUTE FUNCTION trg_audit('room_id');

RESET ROLE;
