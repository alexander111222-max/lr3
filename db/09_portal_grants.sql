-- =====================================================================
-- АИС «Гостиница». Скрипт 09: права на объекты итогового MVP
--
-- Принципы:
--  * операции с бронями, деньгами, номерным фондом, уборкой — только хранимые функции;
--  * справочники и контент (новости, FAQ, промокоды, сезоны, склад, графики смен,
--    бюро находок) — прямой DML для hotel_operators под контролем ограничений CHECK/FK;
--  * hotel_guests (публичный сайт) — только функции гостевого портала и обезличенные
--    представления v_public_*; прямого доступа к таблицам нет;
--  * журналы (аудит, входы, письма), сеансы — только администраторы БД.
-- =====================================================================
SET search_path = hotel, public;

DO $$
BEGIN
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO hotel_guests', current_database());
END
$$;
GRANT USAGE ON SCHEMA hotel TO hotel_guests;

REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA hotel FROM PUBLIC;
GRANT ALL ON ALL TABLES IN SCHEMA hotel TO hotel_admins;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA hotel TO hotel_admins;

-- ---------------------------------------------------------------------
-- Операторы (CGI-сервис персонала)
-- ---------------------------------------------------------------------
GRANT SELECT ON country, amenity, category_amenity, category_photo, cancellation_policy, season,
                promo_code, promo_redemption, channel_quota, guest_account, review, contact_message,
                newsletter_subscription, news, faq, booking_guest, booking_status_history,
                department, job_position, work_shift, notification, maintenance_request, lost_found_item,
                cleaning_checklist_item, cleaning_task_check, inventory_item, inventory_movement,
                minibar_item, minibar_consumption, cash_shift, fiscal_receipt, loyalty_transaction,
                app_setting, v_public_catalog, v_public_reviews
   TO hotel_operators;
GRANT SELECT (employee_id, full_name, role, login, is_active, floors, position_id, phone, hired_at) ON employee
   TO hotel_operators;

-- справочники и контент: прямое изменение
GRANT INSERT, UPDATE ON amenity, category_photo, cancellation_policy, season, tariff, promo_code,
                        news, faq, lost_found_item, department, job_position, work_shift,
                        minibar_item, inventory_item, cleaning_checklist_item, service
   TO hotel_operators;
GRANT INSERT, DELETE ON category_amenity, channel_quota TO hotel_operators;
GRANT DELETE ON work_shift, faq TO hotel_operators;
GRANT UPDATE (description, policy_id) ON room_category TO hotel_operators;

GRANT EXECUTE ON FUNCTION
    fn_setting(text, text),
    fn_cash_shift_open(int, numeric), fn_cash_shift_close(int, numeric),
    fn_minibar_charge(bigint, smallint, int, int),
    fn_booking_add_guest(bigint, int),
    fn_cleaning_check(bigint, smallint[], int),
    fn_inventory_move(smallint, numeric, text, int),
    fn_maintenance_create(int, text, text, priority_level, int, boolean),
    fn_maintenance_update(int, request_status, int, text),
    fn_employee_save(int, text, employee_role, text, text, smallint[], smallint, text, boolean),
    fn_review_moderate(int, review_status, text, int),
    fn_contact_answer(int, text, int),
    fn_notifications_read(int)
  TO hotel_operators;

-- ---------------------------------------------------------------------
-- Аналитики: обезличенные данные для отчётов
-- ---------------------------------------------------------------------
GRANT SELECT ON season, promo_code, promo_redemption, channel_quota, review, maintenance_request,
                inventory_item, inventory_movement, minibar_item, minibar_consumption, fiscal_receipt,
                loyalty_transaction, cash_shift
   TO hotel_readers;

-- ---------------------------------------------------------------------
-- Публичный сайт
-- ---------------------------------------------------------------------
GRANT SELECT ON v_public_catalog, v_public_reviews, v_public_news, v_public_faq, v_public_info TO hotel_guests;
GRANT EXECUTE ON FUNCTION
    fn_booking_status_ru(booking_status),
    fn_public_search(date, date, smallint, text, text),
    fn_public_book(date, date, smallint, smallint, text, text, text, date, doc_type, text, text, text, text, text, text),
    fn_public_booking(text, text, text),
    fn_public_pay(text, text, text),
    fn_public_cancel(text, text, text),
    fn_account_register(text, text, text, text),
    fn_account_login(text, text, inet),
    fn_account_logout(text),
    fn_account_update(text, text, text, text, text, text),
    fn_account_me(text),
    fn_account_bookings(text),
    fn_review_add(text, text, text, smallint, text, text),
    fn_contact_add(text, text, text, text, text),
    fn_subscribe(text)
  TO hotel_guests;
