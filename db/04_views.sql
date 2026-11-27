-- =====================================================================
-- АИС «Гостиница». Скрипт 04: представления
-- =====================================================================
SET ROLE hotel_owner;
SET search_path = hotel, public;

-- Баланс счёта
CREATE OR REPLACE VIEW v_invoice_balance AS
SELECT i.invoice_id, i.booking_id, i.status,
       coalesce(t.total, 0)                      AS total,
       coalesce(p.paid, 0)                       AS paid,
       coalesce(t.total, 0) - coalesce(p.paid, 0) AS balance
  FROM invoice i
  LEFT JOIN (SELECT invoice_id, sum(amount) AS total FROM invoice_item WHERE NOT is_void GROUP BY invoice_id) t
         USING (invoice_id)
  LEFT JOIN (SELECT invoice_id, sum(amount) AS paid FROM payment GROUP BY invoice_id) p
         USING (invoice_id);

-- «Шахматка» на сегодня (ФТ-3): состояние номера + «Забронирован», если сегодня заезд по брони
CREATE OR REPLACE VIEW v_room_board AS
SELECT r.room_id, r.room_number, r.floor, r.category_id, c.name AS category_name,
       r.status, r.is_sellable, r.ooo_reason, r.ooo_until,
       CASE WHEN r.status = 'free' AND arr.booking_id IS NOT NULL THEN 'reserved'
            ELSE r.status::text END                     AS board_status,
       coalesce(cur.booking_id, arr.booking_id)         AS booking_id,
       coalesce(cur.guest_name, arr.guest_name)         AS guest_name,
       coalesce(cur.check_out, arr.check_out)           AS check_out
  FROM room r
  JOIN room_category c USING (category_id)
  LEFT JOIN LATERAL (
        SELECT b.booking_id, g.last_name || ' ' || g.first_name AS guest_name, b.check_out
          FROM booking b JOIN guest g USING (guest_id)
         WHERE b.room_id = r.room_id AND b.status = 'checked_in'
         LIMIT 1) cur ON true
  LEFT JOIN LATERAL (
        SELECT b.booking_id, g.last_name || ' ' || g.first_name AS guest_name, b.check_out
          FROM booking b JOIN guest g USING (guest_id)
         WHERE b.room_id = r.room_id AND b.status IN ('created', 'confirmed')
           AND b.check_in = current_date
         LIMIT 1) arr ON true;

-- Реестр броней
CREATE OR REPLACE VIEW v_booking_list AS
SELECT b.booking_id, b.status, b.channel, b.check_in, b.check_out, b.check_out - b.check_in AS nights,
       b.guests_count, b.total_cost, b.first_night_cost, b.created_at, b.wishes,
       g.guest_id, g.last_name || ' ' || g.first_name || coalesce(' ' || g.middle_name, '') AS guest_name,
       g.phone, g.loyalty,
       r.room_id, r.room_number, c.name AS category_name,
       e.full_name AS employee_name,
       ib.invoice_id, ib.status AS invoice_status, ib.total, ib.paid, ib.balance
  FROM booking b
  JOIN guest g USING (guest_id)
  JOIN room r USING (room_id)
  JOIN room_category c ON c.category_id = r.category_id
  LEFT JOIN employee e ON e.employee_id = b.employee_id
  LEFT JOIN v_invoice_balance ib ON ib.booking_id = b.booking_id;

-- Задания на уборку
CREATE OR REPLACE VIEW v_cleaning_tasks AS
SELECT t.task_id, t.type, t.status, t.created_at, t.started_at, t.finished_at,
       r.room_id, r.room_number, r.floor, r.status AS room_status,
       e.employee_id, e.full_name AS maid_name
  FROM cleaning_task t
  JOIN room r USING (room_id)
  LEFT JOIN employee e ON e.employee_id = t.employee_id;

RESET ROLE;
