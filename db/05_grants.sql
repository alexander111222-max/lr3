-- =====================================================================
-- АИС «Гостиница». Скрипт 05: разграничение прав доступа
-- Выполняется суперпользователем в БД hotel.
--
--                       | hotel_admins | hotel_operators (CGI) | hotel_readers
-- ----------------------+--------------+-----------------------+---------------
-- CONNECT к БД hotel    |      да      |          да           |      да
-- DDL в схеме hotel     |      да      |          нет          |      нет
-- SELECT справочников   |      да      |          да           |      да
-- SELECT гостей (ПДн)   |      да      |          да           |      НЕТ
-- INSERT/UPDATE/DELETE  |      да      |  НЕТ (только функции) |      нет
-- Бизнес-функции        |      да      |          да           |      нет
-- Отчётные функции      |      да      |          да           |      да
-- audit_log, сессии     |      да      |          нет          |      нет
-- =====================================================================
SET search_path = hotel, public;

-- База данных: подключение только участникам групп
DO $$
BEGIN
    EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
    EXECUTE format('GRANT CONNECT, TEMPORARY ON DATABASE %I TO hotel_admins, hotel_operators, hotel_readers',
                   current_database());
END
$$;

-- Схемы
REVOKE ALL ON SCHEMA hotel FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA hotel TO hotel_admins;
GRANT USAGE ON SCHEMA hotel TO hotel_operators, hotel_readers;

-- По умолчанию функции в PostgreSQL исполняемы для PUBLIC — отзываем
REVOKE EXECUTE ON ALL FUNCTIONS  IN SCHEMA hotel FROM PUBLIC;
REVOKE EXECUTE ON ALL PROCEDURES IN SCHEMA hotel FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE hotel_owner IN SCHEMA hotel REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

-- ---------------------------------------------------------------------
-- Администраторы БД: полный доступ
-- ---------------------------------------------------------------------
GRANT ALL ON ALL TABLES    IN SCHEMA hotel TO hotel_admins;
GRANT ALL ON ALL SEQUENCES IN SCHEMA hotel TO hotel_admins;
GRANT EXECUTE ON ALL FUNCTIONS  IN SCHEMA hotel TO hotel_admins;
GRANT EXECUTE ON ALL PROCEDURES IN SCHEMA hotel TO hotel_admins;
ALTER DEFAULT PRIVILEGES FOR ROLE hotel_owner IN SCHEMA hotel GRANT ALL ON TABLES TO hotel_admins;
ALTER DEFAULT PRIVILEGES FOR ROLE hotel_owner IN SCHEMA hotel GRANT EXECUTE ON FUNCTIONS TO hotel_admins;

-- ---------------------------------------------------------------------
-- Операторы (учётная запись CGI-сервиса hotel_web)
-- ---------------------------------------------------------------------
GRANT SELECT ON room_category, room, tariff, service, guest, booking, invoice, invoice_item,
                payment, cleaning_task,
                v_invoice_balance, v_room_board, v_booking_list, v_cleaning_tasks
   TO hotel_operators;
-- хеш пароля сотрудника не выдаётся (права на уровне столбцов)
GRANT SELECT (employee_id, full_name, role, login, is_active, floors) ON employee TO hotel_operators;

GRANT EXECUTE ON FUNCTION
    fn_booking_status_ru(booking_status), fn_room_status_ru(room_status),
    fn_tariff_price(smallint, date), fn_loyalty_discount(loyalty_status),
    fn_calc_stay_cost(smallint, date, date, loyalty_status), fn_invoice_balance(bigint),
    fn_login(text, text, inet, int), fn_session_user(text), fn_logout(text),
    fn_guest_save(int, text, text, text, date, doc_type, text, text, date, text, text, loyalty_status),
    fn_guest_anonymize(int),
    fn_find_free_rooms(date, date, smallint, smallint),
    fn_booking_create(int, int, date, date, smallint, sales_channel, text, int),
    fn_booking_cancel(bigint, int),
    fn_payment_register(bigint, numeric, payment_method, int),
    fn_payment_refund(bigint, payment_method, int),
    fn_check_in(bigint, int), fn_check_out(bigint, int),
    fn_service_add(bigint, smallint, numeric, int),
    fn_cleaning_assign(bigint, int), fn_cleaning_start(bigint, int), fn_cleaning_finish(bigint, int),
    fn_room_out_of_order(int, text, date), fn_room_return(int),
    fn_report_occupancy(date, date), fn_report_channels(date, date), fn_report_daily(date, date)
  TO hotel_operators;
GRANT EXECUTE ON PROCEDURE sp_housekeeping() TO hotel_operators;

-- ---------------------------------------------------------------------
-- Аналитики (hotel_analyst): только чтение, без персональных данных гостей
-- ---------------------------------------------------------------------
GRANT SELECT ON room_category, room, tariff, service, booking, invoice, invoice_item, payment
   TO hotel_readers;
GRANT EXECUTE ON FUNCTION
    fn_booking_status_ru(booking_status), fn_room_status_ru(room_status),
    fn_tariff_price(smallint, date), fn_loyalty_discount(loyalty_status),
    fn_calc_stay_cost(smallint, date, date, loyalty_status),
    fn_report_occupancy(date, date), fn_report_channels(date, date), fn_report_daily(date, date)
  TO hotel_readers;
