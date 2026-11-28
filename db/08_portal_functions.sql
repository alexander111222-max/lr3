-- =====================================================================
-- АИС «Гостиница». Скрипт 08: функции и триггеры итогового MVP
-- =====================================================================
SET ROLE hotel_owner;
SET search_path = hotel, public;

-- ---------------------------------------------------------------------
-- Служебные функции
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_setting(p_key text, p_default text DEFAULT NULL) RETURNS text
LANGUAGE sql STABLE AS $$
    SELECT coalesce((SELECT value FROM app_setting WHERE key = p_key), p_default)
$$;

CREATE OR REPLACE FUNCTION _notify(p_role employee_role, p_employee int, p_title text, p_body text, p_link text)
RETURNS void LANGUAGE sql AS $$
    INSERT INTO notification (role, employee_id, title, body, link) VALUES (p_role, p_employee, p_title, p_body, p_link)
$$;

CREATE OR REPLACE FUNCTION _mail(p_to text, p_subject text, p_body text) RETURNS void
LANGUAGE sql AS $$
    INSERT INTO email_outbox (recipient, subject, body)
    SELECT p_to, p_subject, p_body WHERE p_to IS NOT NULL
$$;

-- Защита от подбора пароля: не более N неудачных попыток за 15 минут
CREATE OR REPLACE FUNCTION _login_guard(p_login text, p_staff boolean) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    IF (SELECT count(*) FROM login_attempt
         WHERE login = p_login AND is_staff = p_staff AND NOT success
           AND attempted_at > now() - interval '15 minutes')
       >= fn_setting('max_failed_logins', '5')::int THEN
        RAISE 'Слишком много неудачных попыток входа. Повторите через 15 минут';
    END IF;
END
$$;

-- Вход сотрудника (замена версии из 03): журнал попыток и блокировка подбора
CREATE OR REPLACE FUNCTION fn_login(p_login text, p_password text, p_remote inet DEFAULT NULL, p_hours int DEFAULT 8)
RETURNS TABLE (token text, employee_id int, full_name varchar, role employee_role)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
#variable_conflict use_column
DECLARE
    e employee;
    v_token text;
    v_login text := lower(p_login);
BEGIN
    PERFORM _login_guard(v_login, true);
    SELECT * INTO e FROM employee WHERE login = v_login AND is_active;
    IF NOT FOUND OR e.password_hash <> crypt(p_password, e.password_hash) THEN
        INSERT INTO login_attempt (login, is_staff, success, remote_addr) VALUES (v_login, true, false, p_remote);
        RETURN;
    END IF;
    INSERT INTO login_attempt (login, is_staff, success, remote_addr) VALUES (v_login, true, true, p_remote);
    DELETE FROM app_session WHERE expires_at < now();
    v_token := encode(gen_random_bytes(32), 'hex');
    INSERT INTO app_session (token_hash, employee_id, expires_at, remote_addr)
    VALUES (encode(digest(v_token, 'sha256'), 'hex'), e.employee_id,
            now() + make_interval(hours => least(greatest(p_hours, 1), 24)), p_remote);
    token := v_token; employee_id := e.employee_id; full_name := e.full_name; role := e.role;
    RETURN NEXT;
END
$$;

-- ---------------------------------------------------------------------
-- Триггеры бронирования: основной гость, история, уведомления, баллы
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_booking_after_insert() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
BEGIN
    INSERT INTO booking_guest (booking_id, guest_id, is_main) VALUES (NEW.booking_id, NEW.guest_id, true);
    INSERT INTO booking_status_history (booking_id, old_status, new_status, changed_by)
    VALUES (NEW.booking_id, NULL, NEW.status, coalesce(nullif(current_setting('hotel.app_user', true), ''), session_user));
    IF NEW.channel = 'website' THEN
        PERFORM _notify('receptionist', NULL, 'Новая онлайн-бронь №' || NEW.booking_id,
                        'Заезд ' || to_char(NEW.check_in, 'DD.MM.YYYY') || ', ночей: ' || (NEW.check_out - NEW.check_in),
                        'booking.py?id=' || NEW.booking_id);
    END IF;
    RETURN NULL;
END
$$;
CREATE TRIGGER booking_after_insert AFTER INSERT ON booking FOR EACH ROW EXECUTE FUNCTION trg_booking_after_insert();

CREATE OR REPLACE FUNCTION trg_booking_after_status() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    g guest;
    v_mail text;
    v_points int;
BEGIN
    IF NEW.status = OLD.status THEN RETURN NULL; END IF;
    INSERT INTO booking_status_history (booking_id, old_status, new_status, changed_by)
    VALUES (NEW.booking_id, OLD.status, NEW.status,
            coalesce(nullif(current_setting('hotel.app_user', true), ''), session_user));
    SELECT * INTO g FROM guest WHERE guest_id = NEW.guest_id;
    v_mail := coalesce(g.email, (SELECT email FROM guest_account WHERE account_id = NEW.account_id));

    IF NEW.status = 'confirmed' THEN
        PERFORM _mail(v_mail, 'Бронирование ' || NEW.public_code || ' подтверждено',
                      'Здравствуйте, ' || g.first_name || '! Ждём вас ' || to_char(NEW.check_in, 'DD.MM.YYYY')
                      || ' после ' || fn_setting('checkin_time', '14:00') || '. Номер брони: ' || NEW.public_code);
    ELSIF NEW.status = 'cancelled' THEN
        PERFORM _mail(v_mail, 'Бронирование ' || NEW.public_code || ' отменено', 'Бронирование отменено.');
    ELSIF NEW.status = 'completed' THEN
        -- программа лояльности: 1 балл за каждые 100 руб. начислений
        v_points := floor(coalesce((SELECT sum(it.amount) FROM invoice i JOIN invoice_item it USING (invoice_id)
                                     WHERE i.booking_id = NEW.booking_id AND NOT it.is_void), 0) / 100);
        IF v_points > 0 THEN
            INSERT INTO loyalty_transaction (guest_id, booking_id, points, reason)
            VALUES (NEW.guest_id, NEW.booking_id, v_points, 'Проживание по брони ' || NEW.public_code);
        END IF;
        -- после трёх завершённых проживаний гость становится постоянным (БП-9)
        IF g.loyalty = 'regular' AND (SELECT count(*) FROM booking WHERE guest_id = NEW.guest_id
                                                                    AND status = 'completed') >= 3 THEN
            UPDATE guest SET loyalty = 'frequent' WHERE guest_id = NEW.guest_id;
        END IF;
        PERFORM _mail(v_mail, 'Спасибо, что выбрали нас!',
                      'Будем рады вашему отзыву. Номер брони для отзыва: ' || NEW.public_code);
    END IF;
    RETURN NULL;
END
$$;
CREATE TRIGGER booking_after_status AFTER UPDATE OF status ON booking
    FOR EACH ROW EXECUTE FUNCTION trg_booking_after_status();

-- ---------------------------------------------------------------------
-- Платежи: кассовая смена и фискальный чек
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_payment_before() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.method = 'cash' AND NEW.employee_id IS NOT NULL THEN
        NEW.cash_shift_id := (SELECT shift_id FROM cash_shift WHERE employee_id = NEW.employee_id AND closed_at IS NULL);
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER payment_before BEFORE INSERT ON payment FOR EACH ROW EXECUTE FUNCTION trg_payment_before();

CREATE OR REPLACE FUNCTION trg_payment_receipt() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
BEGIN
    INSERT INTO fiscal_receipt (payment_id, receipt_number, kind, total)
    VALUES (NEW.payment_id, 'ФЧ-' || to_char(now(), 'YYMMDD') || '-' || lpad(NEW.payment_id::text, 6, '0'),
            CASE WHEN NEW.amount > 0 THEN 'income' ELSE 'refund' END, abs(NEW.amount));
    RETURN NULL;
END
$$;
CREATE TRIGGER payment_receipt AFTER INSERT ON payment FOR EACH ROW EXECUTE FUNCTION trg_payment_receipt();

CREATE OR REPLACE FUNCTION fn_cash_shift_open(p_employee int, p_opening numeric) RETURNS int
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE v int;
BEGIN
    IF p_opening IS NULL OR p_opening < 0 THEN RAISE 'Остаток в кассе не может быть отрицательным'; END IF;
    IF EXISTS (SELECT 1 FROM cash_shift WHERE employee_id = p_employee AND closed_at IS NULL) THEN
        RAISE 'Кассовая смена уже открыта';
    END IF;
    INSERT INTO cash_shift (employee_id, opening_cash) VALUES (p_employee, p_opening) RETURNING shift_id INTO v;
    RETURN v;
END
$$;

CREATE OR REPLACE FUNCTION fn_cash_shift_close(p_employee int, p_closing numeric) RETURNS numeric
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    s cash_shift;
    v_expected numeric;
BEGIN
    SELECT * INTO s FROM cash_shift WHERE employee_id = p_employee AND closed_at IS NULL FOR UPDATE;
    IF NOT FOUND THEN RAISE 'Открытой кассовой смены нет'; END IF;
    IF p_closing IS NULL OR p_closing < 0 THEN RAISE 'Остаток в кассе не может быть отрицательным'; END IF;
    v_expected := s.opening_cash + coalesce((SELECT sum(amount) FROM payment WHERE cash_shift_id = s.shift_id), 0);
    UPDATE cash_shift SET closed_at = now(), closing_cash = p_closing, expected_cash = v_expected
     WHERE shift_id = s.shift_id;
    IF p_closing <> v_expected THEN
        PERFORM _notify('manager', NULL, 'Расхождение в кассе', 'Смена №' || s.shift_id || ': ожидалось '
                        || v_expected || ', фактически ' || p_closing, 'cash.py');
    END IF;
    RETURN p_closing - v_expected;
END
$$;

-- ---------------------------------------------------------------------
-- Мини-бар
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_minibar_charge(p_booking bigint, p_item smallint, p_qty int, p_employee int) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    b booking;
    m minibar_item;
    v_inv bigint;
    v_item bigint;
BEGIN
    SELECT * INTO b FROM booking WHERE booking_id = p_booking FOR UPDATE;
    IF NOT FOUND OR b.status <> 'checked_in' THEN RAISE 'Мини-бар начисляется только проживающему гостю'; END IF;
    SELECT * INTO m FROM minibar_item WHERE item_id = p_item AND is_active;
    IF NOT FOUND THEN RAISE 'Позиция мини-бара не найдена'; END IF;
    IF p_qty IS NULL OR p_qty NOT BETWEEN 1 AND 20 THEN RAISE 'Количество — от 1 до 20'; END IF;
    SELECT invoice_id INTO v_inv FROM invoice WHERE booking_id = p_booking;
    INSERT INTO invoice_item (invoice_id, kind, description, quantity, price, employee_id)
    VALUES (v_inv, 'minibar', 'Мини-бар: ' || m.name, p_qty, m.price, p_employee) RETURNING item_id INTO v_item;
    INSERT INTO minibar_consumption (booking_id, item_id, quantity, invoice_item_id, recorded_by)
    VALUES (p_booking, p_item, p_qty, v_item, p_employee);
    PERFORM _invoice_refresh(v_inv);
    RETURN v_item;
END
$$;

-- ---------------------------------------------------------------------
-- Проживающие по брони
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_booking_add_guest(p_booking bigint, p_guest int) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE b booking;
BEGIN
    SELECT * INTO b FROM booking WHERE booking_id = p_booking FOR UPDATE;
    IF NOT FOUND OR b.status NOT IN ('created', 'confirmed', 'checked_in') THEN
        RAISE 'Добавить проживающего можно только в действующую бронь';
    END IF;
    IF (SELECT count(*) FROM booking_guest WHERE booking_id = p_booking) >= b.guests_count THEN
        RAISE 'Все места по брони (%) уже заняты', b.guests_count;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM guest WHERE guest_id = p_guest AND NOT is_anonymized) THEN
        RAISE 'Гость не найден';
    END IF;
    INSERT INTO booking_guest (booking_id, guest_id) VALUES (p_booking, p_guest)
    ON CONFLICT DO NOTHING;
END
$$;

-- ---------------------------------------------------------------------
-- Уборка: чек-лист, расход материалов
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_cleaning_check(p_task bigint, p_items smallint[], p_employee int) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE t cleaning_task;
BEGIN
    SELECT * INTO t FROM cleaning_task WHERE task_id = p_task FOR UPDATE;
    IF NOT FOUND OR t.status <> 'in_progress' OR t.employee_id <> p_employee THEN
        RAISE 'Отмечать пункты чек-листа может только исполнитель задания в работе';
    END IF;
    DELETE FROM cleaning_task_check WHERE task_id = p_task;
    INSERT INTO cleaning_task_check (task_id, item_id)
    SELECT p_task, ci.item_id FROM cleaning_checklist_item ci
     WHERE ci.item_id = ANY (coalesce(p_items, '{}')) AND ci.type = t.type;
END
$$;

-- Завершение уборки (замена версии из 03): обязателен полностью выполненный чек-лист
CREATE OR REPLACE FUNCTION fn_cleaning_finish(p_task_id bigint, p_employee_id int) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    t cleaning_task;
    v_missing text;
BEGIN
    SELECT * INTO t FROM cleaning_task WHERE task_id = p_task_id FOR UPDATE;
    IF NOT FOUND THEN RAISE 'Задание не найдено'; END IF;
    IF t.status <> 'in_progress' THEN RAISE 'Завершить можно только задание, взятое в работу'; END IF;
    IF t.employee_id <> p_employee_id THEN RAISE 'Задание выполняет другой сотрудник'; END IF;
    SELECT string_agg(ci.name, ', ' ORDER BY ci.sort_order) INTO v_missing
      FROM cleaning_checklist_item ci
     WHERE ci.type = t.type
       AND NOT EXISTS (SELECT 1 FROM cleaning_task_check c WHERE c.task_id = t.task_id AND c.item_id = ci.item_id);
    IF v_missing IS NOT NULL THEN
        RAISE 'Не выполнены пункты чек-листа: %', v_missing;
    END IF;
    UPDATE cleaning_task SET status = 'done', finished_at = now() WHERE task_id = p_task_id;
    UPDATE room SET status = 'free' WHERE room_id = t.room_id AND status IN ('dirty', 'cleaning');
END
$$;

CREATE OR REPLACE FUNCTION trg_cleaning_done() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE i inventory_item;
BEGIN
    IF NEW.status = 'done' AND OLD.status <> 'done' AND NEW.type IN ('checkout', 'general') THEN
        FOR i IN SELECT * FROM inventory_item WHERE per_cleaning > 0 FOR UPDATE LOOP
            UPDATE inventory_item SET quantity = greatest(quantity - i.per_cleaning, 0) WHERE item_id = i.item_id;
            INSERT INTO inventory_movement (item_id, delta, reason, task_id, employee_id)
            VALUES (i.item_id, -i.per_cleaning, 'Расход на уборку', NEW.task_id, NEW.employee_id);
            IF i.quantity - i.per_cleaning < i.min_quantity AND i.quantity >= i.min_quantity THEN
                PERFORM _notify('manager', NULL, 'Заканчивается: ' || i.name,
                                'Остаток ниже минимального (' || i.min_quantity || ' ' || i.unit || ')', 'inventory.py');
            END IF;
        END LOOP;
    END IF;
    RETURN NULL;
END
$$;
CREATE TRIGGER cleaning_done AFTER UPDATE OF status ON cleaning_task FOR EACH ROW EXECUTE FUNCTION trg_cleaning_done();

CREATE OR REPLACE FUNCTION fn_inventory_move(p_item smallint, p_delta numeric, p_reason text, p_employee int) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
BEGIN
    IF p_delta IS NULL OR p_delta = 0 THEN RAISE 'Количество не может быть нулевым'; END IF;
    UPDATE inventory_item SET quantity = quantity + p_delta WHERE item_id = p_item;
    IF NOT FOUND THEN RAISE 'Позиция склада не найдена'; END IF;
    INSERT INTO inventory_movement (item_id, delta, reason, employee_id) VALUES (p_item, p_delta, p_reason, p_employee);
EXCEPTION WHEN check_violation THEN
    RAISE 'Недостаточно остатка на складе';
END
$$;

-- ---------------------------------------------------------------------
-- Заявки на ремонт
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_maintenance_create(p_room int, p_location text, p_description text,
                                                 p_priority priority_level, p_reporter int, p_block boolean)
RETURNS int
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE v int;
BEGIN
    IF p_block THEN
        IF p_room IS NULL THEN RAISE 'Для блокировки укажите номер'; END IF;
        PERFORM fn_room_out_of_order(p_room, 'Ремонт: ' || left(p_description, 180), NULL);
    END IF;
    INSERT INTO maintenance_request (room_id, location, description, priority, reported_by, room_blocked)
    VALUES (p_room, nullif(p_location, ''), p_description, p_priority, p_reporter, coalesce(p_block, false))
    RETURNING request_id INTO v;
    PERFORM _notify('engineer', NULL,
                    'Заявка №' || v || CASE WHEN p_priority IN ('high', 'urgent') THEN ' (срочно)' ELSE '' END,
                    left(p_description, 200), 'maintenance.py');
    RETURN v;
END
$$;

CREATE OR REPLACE FUNCTION fn_maintenance_update(p_request int, p_status request_status, p_assignee int,
                                                 p_resolution text)
RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE r maintenance_request;
BEGIN
    SELECT * INTO r FROM maintenance_request WHERE request_id = p_request FOR UPDATE;
    IF NOT FOUND THEN RAISE 'Заявка не найдена'; END IF;
    IF r.status IN ('done', 'rejected') THEN RAISE 'Заявка уже закрыта'; END IF;
    IF p_status IN ('done', 'rejected') AND coalesce(trim(p_resolution), '') = '' THEN
        RAISE 'Укажите результат выполнения заявки';
    END IF;
    UPDATE maintenance_request
       SET status = p_status, assigned_to = coalesce(p_assignee, assigned_to),
           resolution = coalesce(nullif(p_resolution, ''), resolution),
           resolved_at = CASE WHEN p_status IN ('done', 'rejected') THEN now() END
     WHERE request_id = p_request;
    IF p_status IN ('done', 'rejected') AND r.room_blocked
       AND EXISTS (SELECT 1 FROM room WHERE room_id = r.room_id AND status = 'out_of_order') THEN
        PERFORM fn_room_return(r.room_id);
    END IF;
END
$$;

-- ---------------------------------------------------------------------
-- Администрирование: сотрудники, отзывы, обращения, уведомления
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_employee_save(p_id int, p_full_name text, p_role employee_role, p_login text,
                                            p_password text, p_floors smallint[], p_position smallint,
                                            p_phone text, p_active boolean)
RETURNS int
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE v int;
BEGIN
    IF p_password IS NOT NULL AND (length(p_password) < 8 OR p_password !~ '[0-9]' OR p_password !~ '[A-Za-zА-Яа-я]') THEN
        RAISE 'Пароль: не менее 8 символов, буквы и цифры';
    END IF;
    IF p_id IS NULL THEN
        IF p_password IS NULL THEN RAISE 'Для нового сотрудника задайте пароль'; END IF;
        INSERT INTO employee (full_name, role, login, password_hash, floors, position_id, phone, is_active)
        VALUES (p_full_name, p_role, lower(p_login), crypt(p_password, gen_salt('bf', 8)),
                CASE WHEN p_role = 'maid' THEN p_floors END, p_position, nullif(p_phone, ''), p_active)
        RETURNING employee_id INTO v;
    ELSE
        UPDATE employee SET full_name = p_full_name, role = p_role, login = lower(p_login),
                            password_hash = CASE WHEN p_password IS NULL THEN password_hash
                                                 ELSE crypt(p_password, gen_salt('bf', 8)) END,
                            floors = CASE WHEN p_role = 'maid' THEN p_floors END,
                            position_id = p_position, phone = nullif(p_phone, ''), is_active = p_active
         WHERE employee_id = p_id RETURNING employee_id INTO v;
        IF v IS NULL THEN RAISE 'Сотрудник не найден'; END IF;
        IF NOT p_active THEN DELETE FROM app_session WHERE employee_id = p_id; END IF;
    END IF;
    RETURN v;
EXCEPTION WHEN unique_violation THEN
    RAISE 'Логин «%» уже занят', p_login;
END
$$;

CREATE OR REPLACE FUNCTION fn_review_moderate(p_review int, p_status review_status, p_reply text, p_employee int)
RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
BEGIN
    UPDATE review SET status = p_status,
                      reply = coalesce(nullif(trim(p_reply), ''), reply),
                      replied_by = CASE WHEN nullif(trim(p_reply), '') IS NOT NULL THEN p_employee ELSE replied_by END,
                      replied_at = CASE WHEN nullif(trim(p_reply), '') IS NOT NULL THEN now() ELSE replied_at END
     WHERE review_id = p_review;
    IF NOT FOUND THEN RAISE 'Отзыв не найден'; END IF;
END
$$;

CREATE OR REPLACE FUNCTION fn_contact_answer(p_message int, p_answer text, p_employee int) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE m contact_message;
BEGIN
    IF coalesce(length(trim(p_answer)), 0) < 5 THEN RAISE 'Введите текст ответа'; END IF;
    UPDATE contact_message SET status = 'done', answer = p_answer, handled_by = p_employee, handled_at = now()
     WHERE message_id = p_message AND status <> 'done' RETURNING * INTO m;
    IF m.message_id IS NULL THEN RAISE 'Обращение не найдено или уже обработано'; END IF;
    PERFORM _mail(m.email, 'Ответ на обращение: ' || m.subject, p_answer);
END
$$;

CREATE OR REPLACE FUNCTION fn_notifications_read(p_employee int) RETURNS int
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE v int;
BEGIN
    UPDATE notification n SET read_at = now()
     WHERE read_at IS NULL
       AND (n.employee_id = p_employee OR n.role = (SELECT role FROM employee WHERE employee_id = p_employee));
    GET DIAGNOSTICS v = ROW_COUNT;
    RETURN v;
END
$$;

-- Уведомления об обращениях и отзывах
CREATE OR REPLACE FUNCTION trg_inbox_notify() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
BEGIN
    IF TG_TABLE_NAME = 'contact_message' THEN
        PERFORM _notify('manager', NULL, 'Новое обращение: ' || left(NEW.subject, 100), NEW.name, 'content.py?tab=messages');
    ELSE
        PERFORM _notify('manager', NULL, 'Новый отзыв (' || NEW.rating || '★)', left(NEW.title, 150), 'content.py?tab=reviews');
    END IF;
    RETURN NULL;
END
$$;
CREATE TRIGGER contact_notify AFTER INSERT ON contact_message FOR EACH ROW EXECUTE FUNCTION trg_inbox_notify();
CREATE TRIGGER review_notify  AFTER INSERT ON review          FOR EACH ROW EXECUTE FUNCTION trg_inbox_notify();

-- ---------------------------------------------------------------------
-- Гостевой портал (роль hotel_public)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_account_from_token(p_token text) RETURNS guest_account
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = hotel, public AS $$
    SELECT a.* FROM guest_session s JOIN guest_account a USING (account_id)
     WHERE p_token IS NOT NULL AND s.token_hash = encode(digest(p_token, 'sha256'), 'hex')
       AND s.expires_at > now() AND a.is_active
$$;

CREATE OR REPLACE FUNCTION _account_session(p_account int) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE v text := encode(gen_random_bytes(32), 'hex');
BEGIN
    DELETE FROM guest_session WHERE expires_at < now();
    INSERT INTO guest_session (token_hash, account_id, expires_at)
    VALUES (encode(digest(v, 'sha256'), 'hex'), p_account, now() + interval '7 days');
    UPDATE guest_account SET last_login_at = now() WHERE account_id = p_account;
    RETURN v;
END
$$;

CREATE OR REPLACE FUNCTION fn_account_register(p_email text, p_password text, p_full_name text, p_phone text)
RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE v int;
BEGIN
    IF length(p_password) < 8 OR p_password !~ '[0-9]' OR p_password !~ '[A-Za-zА-Яа-я]' THEN
        RAISE 'Пароль: не менее 8 символов, буквы и цифры';
    END IF;
    IF EXISTS (SELECT 1 FROM guest_account WHERE email = lower(p_email)) THEN
        RAISE 'Пользователь с таким e-mail уже зарегистрирован';
    END IF;
    INSERT INTO guest_account (email, password_hash, full_name, phone, guest_id)
    VALUES (lower(p_email), crypt(p_password, gen_salt('bf', 8)), p_full_name, nullif(p_phone, ''),
            (SELECT guest_id FROM guest WHERE lower(email) = lower(p_email) AND NOT is_anonymized
                AND NOT EXISTS (SELECT 1 FROM guest_account ga WHERE ga.guest_id = guest.guest_id) LIMIT 1))
    RETURNING account_id INTO v;
    PERFORM _mail(lower(p_email), 'Добро пожаловать!', 'Учётная запись на сайте гостиницы создана.');
    RETURN _account_session(v);
END
$$;

CREATE OR REPLACE FUNCTION fn_account_login(p_email text, p_password text, p_remote inet) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    a guest_account;
    v_login text := lower(p_email);
BEGIN
    PERFORM _login_guard(v_login, false);
    SELECT * INTO a FROM guest_account WHERE email = v_login AND is_active;
    IF NOT FOUND OR a.password_hash <> crypt(p_password, a.password_hash) THEN
        INSERT INTO login_attempt (login, is_staff, success, remote_addr) VALUES (v_login, false, false, p_remote);
        RETURN NULL;
    END IF;
    INSERT INTO login_attempt (login, is_staff, success, remote_addr) VALUES (v_login, false, true, p_remote);
    RETURN _account_session(a.account_id);
END
$$;

-- Изменение профиля гостя. Смена e-mail или пароля требует текущий пароль;
-- телефон и e-mail синхронизируются с карточкой гостя, о смене e-mail уведомляется старый адрес.
CREATE OR REPLACE FUNCTION fn_account_update(p_token text, p_full_name text, p_phone text, p_email text,
                                             p_current_password text, p_new_password text)
RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    a guest_account := fn_account_from_token(p_token);
    v_email text := lower(trim(p_email));
    v_email_changed boolean;
BEGIN
    IF a.account_id IS NULL THEN RAISE 'Войдите в личный кабинет'; END IF;
    v_email_changed := v_email IS DISTINCT FROM a.email;
    IF (v_email_changed OR p_new_password IS NOT NULL)
       AND (p_current_password IS NULL OR a.password_hash <> crypt(p_current_password, a.password_hash)) THEN
        RAISE 'Для смены e-mail или пароля введите верный текущий пароль';
    END IF;
    IF p_new_password IS NOT NULL
       AND (length(p_new_password) < 8 OR p_new_password !~ '[0-9]' OR p_new_password !~ '[A-Za-zА-Яа-я]') THEN
        RAISE 'Новый пароль: не менее 8 символов, буквы и цифры';
    END IF;
    IF v_email_changed AND EXISTS (SELECT 1 FROM guest_account WHERE email = v_email AND account_id <> a.account_id) THEN
        RAISE 'Пользователь с таким e-mail уже зарегистрирован';
    END IF;

    UPDATE guest_account
       SET full_name = p_full_name, phone = nullif(p_phone, ''), email = v_email,
           password_hash = CASE WHEN p_new_password IS NULL THEN password_hash
                                ELSE crypt(p_new_password, gen_salt('bf', 8)) END
     WHERE account_id = a.account_id;
    -- контакты в карточке гостя (используются службой приёма)
    UPDATE guest SET phone = coalesce(nullif(p_phone, ''), phone), email = v_email
     WHERE guest_id = a.guest_id AND NOT is_anonymized;

    IF v_email_changed THEN
        PERFORM _mail(a.email, 'E-mail учётной записи изменён',
                      'Адрес входа в личный кабинет изменён на ' || v_email || '. Если это были не вы — свяжитесь с гостиницей.');
        PERFORM _mail(v_email, 'Новый e-mail подтверждён', 'Теперь вы входите в личный кабинет с этим адресом.');
    END IF;
    IF p_new_password IS NOT NULL THEN
        -- после смены пароля завершаются все другие сеансы
        DELETE FROM guest_session WHERE account_id = a.account_id
           AND token_hash <> encode(digest(p_token, 'sha256'), 'hex');
        PERFORM _mail(v_email, 'Пароль изменён', 'Пароль от личного кабинета изменён.');
    END IF;
END
$$;

CREATE OR REPLACE FUNCTION fn_account_logout(p_token text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = hotel, public AS $$
    DELETE FROM guest_session WHERE token_hash = encode(digest(p_token, 'sha256'), 'hex')
$$;

CREATE OR REPLACE FUNCTION fn_account_me(p_token text)
RETURNS TABLE (account_id int, email varchar, full_name varchar, phone varchar, loyalty loyalty_status, points bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = hotel, public AS $$
    SELECT a.account_id, a.email, a.full_name, a.phone, coalesce(g.loyalty, 'regular'),
           coalesce((SELECT sum(points) FROM loyalty_transaction t WHERE t.guest_id = a.guest_id), 0)
      FROM fn_account_from_token(p_token) a LEFT JOIN guest g ON g.guest_id = a.guest_id
     WHERE a.account_id IS NOT NULL
$$;

-- Промокод: проверка применимости
CREATE OR REPLACE FUNCTION _promo_find(p_code text, p_check_in date) RETURNS promo_code
LANGUAGE plpgsql STABLE AS $$
DECLARE p promo_code;
BEGIN
    IF coalesce(trim(p_code), '') = '' THEN RETURN NULL; END IF;
    SELECT * INTO p FROM promo_code WHERE code = upper(trim(p_code));
    IF NOT FOUND OR NOT p.is_active THEN RAISE 'Промокод не найден'; END IF;
    IF current_date > p.valid_to OR p_check_in < p.valid_from OR p_check_in > p.valid_to THEN
        RAISE 'Промокод действует для заездов с % по %', to_char(p.valid_from, 'DD.MM.YYYY'), to_char(p.valid_to, 'DD.MM.YYYY');
    END IF;
    IF p.used_count >= p.max_uses THEN RAISE 'Лимит использования промокода исчерпан'; END IF;
    RETURN p;
END
$$;

-- Скидка гостя по программе лояльности, %, по сеансу сайта (0, если гость не вошёл или не связан с карточкой)
CREATE OR REPLACE FUNCTION _account_loyalty_pct(p_token text) RETURNS numeric
LANGUAGE sql STABLE AS $$
    SELECT coalesce((SELECT fn_loyalty_discount(g.loyalty) * 100 FROM guest g
                      WHERE g.guest_id = (fn_account_from_token(p_token)).guest_id AND NOT g.is_anonymized), 0)
$$;

-- Поиск для сайта: доступность по категориям (без раскрытия конкретных номеров).
-- БП-9: скидки не суммируются — применяется наибольшая из скидки лояльности и промокода;
-- сумма в поиске рассчитывается так же, как при создании брони (fn_public_book).
CREATE OR REPLACE FUNCTION fn_public_search(p_check_in date, p_check_out date, p_guests smallint,
                                            p_promo text DEFAULT NULL, p_token text DEFAULT NULL)
RETURNS TABLE (category_id smallint, category_name varchar, available int, nights int,
               total numeric, discount numeric, total_after numeric, promo_pct numeric, discount_source text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = hotel, public AS $$
#variable_conflict use_column
DECLARE
    p promo_code;
    v_loyal numeric := _account_loyalty_pct(p_token);
    v_promo numeric;
    v_pct numeric;
    v_src text;
BEGIN
    p := _promo_find(p_promo, p_check_in);
    v_promo := coalesce(p.discount_pct, 0);
    v_pct := greatest(v_loyal, v_promo);
    v_src := CASE WHEN v_pct = 0 THEN NULL WHEN v_promo > v_loyal THEN 'promo' ELSE 'loyalty' END;
    RETURN QUERY
    SELECT f.category_id, f.category_name, count(*)::int, (p_check_out - p_check_in)::int,
           min(f.total_cost),
           min(f.total_cost) - (SELECT sum(round(s.price * (1 - v_pct / 100), 2))
                                  FROM fn_calc_stay_cost(f.category_id, p_check_in, p_check_out) s),
           (SELECT sum(round(s.price * (1 - v_pct / 100), 2))
              FROM fn_calc_stay_cost(f.category_id, p_check_in, p_check_out) s),
           v_pct, v_src
      FROM fn_find_free_rooms(p_check_in, p_check_out, NULL, p_guests) f
     WHERE NOT EXISTS (                                -- квота канала «Сайт» (если задана)
             SELECT 1 FROM channel_quota q
              WHERE q.channel = 'website' AND q.category_id = f.category_id
                AND q.quota_date >= p_check_in AND q.quota_date < p_check_out
                AND q.rooms <= (SELECT count(*) FROM booking b JOIN room r USING (room_id)
                                 WHERE b.channel = 'website' AND r.category_id = f.category_id
                                   AND b.status IN ('created', 'confirmed', 'checked_in')
                                   AND q.quota_date >= b.check_in AND q.quota_date < b.check_out))
     GROUP BY f.category_id, f.category_name
     ORDER BY f.category_id;
END
$$;

CREATE OR REPLACE FUNCTION fn_public_book(
    p_check_in date, p_check_out date, p_guests smallint, p_category smallint,
    p_last_name text, p_first_name text, p_middle_name text, p_birth_date date,
    p_doc_type doc_type, p_doc_number text, p_phone text, p_email text,
    p_promo text, p_wishes text, p_token text)
RETURNS TABLE (booking_id bigint, public_code char(8), total numeric, first_night numeric)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
#variable_conflict use_variable
DECLARE
    v_guest int;
    v_room int;
    v_cat smallint;
    v_id bigint;
    v_inv bigint;
    p promo_code;
    a guest_account;
    v_loyal numeric;
    v_base numeric;
    v_after numeric;
BEGIN
    -- бронировать на сайте может только зарегистрированный гость, вошедший в личный кабинет
    a := fn_account_from_token(p_token);
    IF a.account_id IS NULL THEN
        RAISE 'Для бронирования войдите в личный кабинет или зарегистрируйтесь';
    END IF;
    p := _promo_find(p_promo, p_check_in);
    SELECT f.room_id, f.category_id INTO v_room, v_cat FROM fn_public_search(p_check_in, p_check_out, p_guests) s
      JOIN fn_find_free_rooms(p_check_in, p_check_out, p_category, p_guests) f ON f.category_id = s.category_id
     WHERE s.category_id = p_category ORDER BY f.room_number LIMIT 1;
    IF v_room IS NULL THEN RAISE 'К сожалению, номера этой категории на выбранные даты закончились'; END IF;

    SELECT g.guest_id INTO v_guest FROM guest g
     WHERE g.doc_type = p_doc_type AND g.doc_number = p_doc_number AND NOT g.is_anonymized;
    IF v_guest IS NULL THEN
        v_guest := fn_guest_save(NULL, p_last_name, p_first_name, p_middle_name, p_birth_date, p_doc_type,
                                 p_doc_number, NULL, NULL, p_phone, p_email, 'regular');
    ELSE
        UPDATE guest g SET phone = p_phone, email = coalesce(nullif(p_email, ''), g.email) WHERE g.guest_id = v_guest;
    END IF;

    -- _booking_create начисляет проживание по тарифу со скидкой лояльности гостя (если она есть)
    v_id := _booking_create(v_guest, v_room, p_check_in, p_check_out, p_guests, 'website', p_wishes, NULL, false);

    -- БП-9: промокод применяется вместо скидки лояльности, только если он больше; скидки не суммируются
    SELECT fn_loyalty_discount(g.loyalty) * 100 INTO v_loyal FROM guest g WHERE g.guest_id = v_guest;
    IF p.promo_id IS NOT NULL AND p.discount_pct > v_loyal THEN
        SELECT i.invoice_id INTO v_inv FROM invoice i WHERE i.booking_id = v_id;
        UPDATE invoice_item it
           SET price = round(fn_tariff_price(v_cat, it.stay_date) * (1 - p.discount_pct / 100), 2),
               description = replace(it.description, ' (скидка по программе лояльности)', '')
                             || ' (промокод ' || p.code || ', −' || p.discount_pct || '%)'
         WHERE it.invoice_id = v_inv AND it.kind = 'accommodation';
        SELECT sum(fn_tariff_price(v_cat, it.stay_date)), sum(it.amount) INTO v_base, v_after
          FROM invoice_item it WHERE it.invoice_id = v_inv AND it.kind = 'accommodation';
        UPDATE booking b
           SET total_cost = v_after,
               first_night_cost = (SELECT it.price FROM invoice_item it
                                    WHERE it.invoice_id = v_inv AND it.kind = 'accommodation'
                                    ORDER BY it.stay_date LIMIT 1)
         WHERE b.booking_id = v_id;
        INSERT INTO promo_redemption (promo_id, booking_id, discount_amount) VALUES (p.promo_id, v_id, v_base - v_after);
        UPDATE promo_code SET used_count = used_count + 1 WHERE promo_id = p.promo_id;
    END IF;

    UPDATE booking b SET account_id = a.account_id WHERE b.booking_id = v_id;
    UPDATE guest_account ga SET guest_id = v_guest WHERE ga.account_id = a.account_id AND ga.guest_id IS NULL
       AND NOT EXISTS (SELECT 1 FROM guest_account x WHERE x.guest_id = v_guest);

    RETURN QUERY SELECT b.booking_id, b.public_code, b.total_cost, b.first_night_cost FROM booking b WHERE b.booking_id = v_id;
END
$$;

-- Доступ гостя к брони: только из личного кабинета и только к своим броням
-- (созданным из этой учётной записи или оформленным на гостя, связанного с ней).
-- Параметр p_contact сохранён для совместимости сигнатуры и не используется.
CREATE OR REPLACE FUNCTION _public_booking_id(p_code text, p_contact text, p_token text) RETURNS bigint
LANGUAGE plpgsql STABLE AS $$
DECLARE
    v bigint;
    a guest_account := fn_account_from_token(p_token);
BEGIN
    IF a.account_id IS NULL THEN
        RAISE 'Войдите в личный кабинет, чтобы управлять бронированием';
    END IF;
    SELECT b.booking_id INTO v FROM booking b
     WHERE b.public_code = upper(trim(p_code))
       AND (b.account_id = a.account_id OR (a.guest_id IS NOT NULL AND b.guest_id = a.guest_id));
    IF v IS NULL THEN RAISE 'Бронь не найдена в вашем личном кабинете'; END IF;
    RETURN v;
END
$$;

DROP FUNCTION IF EXISTS fn_public_booking(text, text, text);
CREATE FUNCTION fn_public_booking(p_code text, p_contact text, p_token text)
RETURNS TABLE (public_code char(8), status booking_status, status_ru text, check_in date, check_out date,
               nights int, guests_count smallint, category_name varchar, guest_name text, total numeric,
               paid numeric, balance numeric, first_night numeric, can_pay boolean, can_cancel boolean,
               free_cancel_until timestamp, can_review boolean, has_review boolean, refunded numeric)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = hotel, public AS $$
    SELECT b.public_code, b.status, fn_booking_status_ru(b.status), b.check_in, b.check_out,
           b.check_out - b.check_in, b.guests_count, c.name, g.first_name || ' ' || g.last_name,
           ib.total, ib.paid, ib.balance, b.first_night_cost,
           ib.balance > 0 AND b.status IN ('created', 'confirmed'),
           b.status IN ('created', 'confirmed'),
           (b.check_in + time '12:00') - interval '24 hours',
           b.status = 'completed' AND NOT EXISTS (SELECT 1 FROM review r WHERE r.booking_id = b.booking_id),
           EXISTS (SELECT 1 FROM review r WHERE r.booking_id = b.booking_id),
           (SELECT coalesce(-sum(p.amount), 0) FROM payment p WHERE p.invoice_id = ib.invoice_id AND p.amount < 0)
      FROM booking b
      JOIN guest g USING (guest_id)
      JOIN room rm USING (room_id)
      JOIN room_category c ON c.category_id = rm.category_id
      JOIN v_invoice_balance ib ON ib.booking_id = b.booking_id
     WHERE b.booking_id = _public_booking_id(p_code, p_contact, p_token)
$$;

CREATE OR REPLACE FUNCTION fn_account_bookings(p_token text)
RETURNS TABLE (public_code char(8), status booking_status, status_ru text, check_in date, check_out date,
               category_name varchar, total numeric, balance numeric)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = hotel, public AS $$
    SELECT b.public_code, b.status, fn_booking_status_ru(b.status), b.check_in, b.check_out, c.name, ib.total, ib.balance
      FROM booking b
      JOIN room r USING (room_id) JOIN room_category c ON c.category_id = r.category_id
      JOIN v_invoice_balance ib ON ib.booking_id = b.booking_id
      JOIN fn_account_from_token(p_token) a ON a.account_id IS NOT NULL
     WHERE b.account_id = a.account_id OR (a.guest_id IS NOT NULL AND b.guest_id = a.guest_id)
     ORDER BY b.check_in DESC
$$;

-- Онлайн-оплата (демонстрационный платёжный шлюз: реквизиты карты не принимаются и не хранятся)
CREATE OR REPLACE FUNCTION fn_public_pay(p_code text, p_contact text, p_token text) RETURNS numeric
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    v_id bigint := _public_booking_id(p_code, p_contact, p_token);
    v_balance numeric;
BEGIN
    SELECT balance INTO v_balance FROM v_invoice_balance WHERE booking_id = v_id;
    IF NOT EXISTS (SELECT 1 FROM booking WHERE booking_id = v_id AND status IN ('created', 'confirmed')) THEN
        RAISE 'Оплата этой брони онлайн недоступна';
    END IF;
    PERFORM fn_payment_register(v_id, v_balance, 'online', NULL);
    RETURN v_balance;
END
$$;

-- Отмена брони гостем в личном кабинете (БП-7). Переплата, внесённая онлайн, сразу возвращается
-- тем же способом (демонстрационный возврат); оплату на стойке возвращает администратор.
DROP FUNCTION IF EXISTS fn_public_cancel(text, text, text);
CREATE FUNCTION fn_public_cancel(p_code text, p_contact text, p_token text)
RETURNS TABLE (penalty numeric, refunded numeric)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    v_id bigint := _public_booking_id(p_code, p_contact, p_token);
    v_inv bigint;
    v_online numeric;
BEGIN
    penalty := fn_booking_cancel(v_id, NULL);
    SELECT invoice_id INTO v_inv FROM invoice WHERE booking_id = v_id;
    SELECT coalesce(sum(amount), 0) INTO v_online FROM payment WHERE invoice_id = v_inv AND method = 'online';
    refunded := least(greatest(-fn_invoice_balance(v_inv), 0), v_online);
    IF refunded > 0 THEN
        INSERT INTO payment (invoice_id, amount, method) VALUES (v_inv, -refunded, 'online');
        PERFORM _invoice_refresh(v_inv);
    END IF;
    RETURN NEXT;
END
$$;

CREATE OR REPLACE FUNCTION fn_review_add(p_code text, p_contact text, p_token text, p_rating smallint,
                                         p_title text, p_body text)
RETURNS int
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE
    v_id bigint := _public_booking_id(p_code, p_contact, p_token);
    v int;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM booking WHERE booking_id = v_id AND status = 'completed') THEN
        RAISE 'Отзыв можно оставить после завершения проживания';
    END IF;
    IF EXISTS (SELECT 1 FROM review WHERE booking_id = v_id) THEN RAISE 'Отзыв по этой брони уже оставлен'; END IF;
    INSERT INTO review (booking_id, rating, title, body) VALUES (v_id, p_rating, p_title, p_body) RETURNING review_id INTO v;
    RETURN v;
END
$$;

CREATE OR REPLACE FUNCTION fn_contact_add(p_name text, p_email text, p_phone text, p_subject text, p_body text)
RETURNS int
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hotel, public AS $$
DECLARE v int;
BEGIN
    IF (SELECT count(*) FROM contact_message WHERE lower(email) = lower(p_email)
                                               AND created_at > now() - interval '1 hour') >= 5 THEN
        RAISE 'Слишком много обращений. Попробуйте позже';
    END IF;
    INSERT INTO contact_message (name, email, phone, subject, body)
    VALUES (p_name, lower(p_email), nullif(p_phone, ''), p_subject, p_body) RETURNING message_id INTO v;
    RETURN v;
END
$$;

CREATE OR REPLACE FUNCTION fn_subscribe(p_email text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = hotel, public AS $$
    INSERT INTO newsletter_subscription (email) VALUES (lower(p_email))
    ON CONFLICT (email) DO UPDATE SET is_active = true
$$;

-- ---------------------------------------------------------------------
-- Представления для сайта (без персональных данных)
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_public_catalog AS
SELECT c.category_id, c.name, c.capacity, c.extra_beds, c.capacity + c.extra_beds AS max_guests, c.area_m2,
       c.description,
       (SELECT min(t.price_per_night) FROM tariff t
         WHERE t.category_id = c.category_id AND t.valid_to >= current_date) AS price_from,
       (SELECT json_agg(json_build_object('name', a.name, 'icon', a.icon, 'group', a.group_name)
                        ORDER BY a.group_name, a.name)
          FROM category_amenity ca JOIN amenity a USING (amenity_id) WHERE ca.category_id = c.category_id) AS amenities,
       (SELECT json_agg(json_build_object('url', p.url, 'caption', p.caption) ORDER BY p.sort_order)
          FROM category_photo p WHERE p.category_id = c.category_id) AS photos,
       (SELECT round(avg(r.rating), 1) FROM review r JOIN booking b USING (booking_id) JOIN room rm USING (room_id)
         WHERE rm.category_id = c.category_id AND r.status = 'published') AS rating,
       cp.name AS policy_name, cp.description AS policy_text,
       c.long_description, c.bed_type, c.view_type, c.floors_text,
       (SELECT count(*) FROM review r JOIN booking b USING (booking_id) JOIN room rm USING (room_id)
         WHERE rm.category_id = c.category_id AND r.status = 'published')::int AS reviews_count,
       (SELECT count(*) FROM room rm WHERE rm.category_id = c.category_id AND rm.is_sellable)::int AS rooms_count
  FROM room_category c LEFT JOIN cancellation_policy cp USING (policy_id);

CREATE OR REPLACE VIEW v_public_reviews AS
SELECT r.review_id, r.rating, r.title, r.body, r.created_at::date AS created, r.reply,
       g.first_name || ' ' || left(g.last_name, 1) || '.' AS author, c.name AS category_name,
       c.category_id, b.check_out - b.check_in AS nights
  FROM review r JOIN booking b USING (booking_id) JOIN guest g USING (guest_id)
  JOIN room rm USING (room_id) JOIN room_category c ON c.category_id = rm.category_id
 WHERE r.status = 'published';

CREATE OR REPLACE VIEW v_public_news AS
SELECT news_id, title, body, published_at::date AS published FROM news WHERE is_published AND published_at <= now();

CREATE OR REPLACE VIEW v_public_faq AS
SELECT faq_id, question, answer, sort_order FROM faq WHERE is_published;

CREATE OR REPLACE VIEW v_public_info AS
SELECT key, value FROM app_setting WHERE key LIKE 'hotel\_%' OR key IN ('checkin_time', 'checkout_time');

-- реестр броней дополняется номером брони для гостя
CREATE OR REPLACE VIEW v_booking_list AS
SELECT b.booking_id, b.status, b.channel, b.check_in, b.check_out, b.check_out - b.check_in AS nights,
       b.guests_count, b.total_cost, b.first_night_cost, b.created_at, b.wishes,
       g.guest_id, g.last_name || ' ' || g.first_name || coalesce(' ' || g.middle_name, '') AS guest_name,
       g.phone, g.loyalty,
       r.room_id, r.room_number, c.name AS category_name,
       e.full_name AS employee_name,
       ib.invoice_id, ib.status AS invoice_status, ib.total, ib.paid, ib.balance,
       b.public_code, b.account_id
  FROM booking b
  JOIN guest g USING (guest_id)
  JOIN room r USING (room_id)
  JOIN room_category c ON c.category_id = r.category_id
  LEFT JOIN employee e ON e.employee_id = b.employee_id
  LEFT JOIN v_invoice_balance ib ON ib.booking_id = b.booking_id;

RESET ROLE;
