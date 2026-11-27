-- =====================================================================
-- АИС «Гостиница». Скрипт 02: схема БД (таблицы, типы, ограничения)
-- Выполняется в БД hotel суперпользователем; объекты создаются от имени
-- hotel_owner (SET ROLE), расширения — от имени суперпользователя.
-- Соответствие требованиям ЛР1: словарь данных (табл. 2), бизнес-правила БП-1..БП-13.
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS btree_gist;   -- ограничения исключения по (room_id, daterange)
CREATE EXTENSION IF NOT EXISTS pgcrypto;     -- хеши паролей (bcrypt), токены сеансов

CREATE SCHEMA IF NOT EXISTS hotel AUTHORIZATION hotel_owner;
SET ROLE hotel_owner;
SET search_path = hotel, public;

-- ---------------------------------------------------------------------
-- Перечислимые типы (домены значений из словаря данных)
-- ---------------------------------------------------------------------
CREATE TYPE room_status    AS ENUM ('free', 'occupied', 'dirty', 'cleaning', 'out_of_order');
CREATE TYPE booking_status AS ENUM ('created', 'confirmed', 'checked_in', 'completed', 'cancelled', 'annulled');
CREATE TYPE sales_channel  AS ENUM ('phone', 'front_desk', 'website', 'aggregator');
CREATE TYPE loyalty_status AS ENUM ('regular', 'frequent', 'corporate');
CREATE TYPE doc_type       AS ENUM ('passport_rf', 'foreign_passport', 'other');
CREATE TYPE payment_method AS ENUM ('cash', 'card', 'online', 'bank_transfer');
CREATE TYPE cleaning_type  AS ENUM ('daily', 'checkout', 'general');
CREATE TYPE task_status    AS ENUM ('new', 'in_progress', 'done');
CREATE TYPE invoice_status AS ENUM ('open', 'closed', 'annulled');
CREATE TYPE item_kind      AS ENUM ('accommodation', 'surcharge', 'service', 'penalty');
CREATE TYPE employee_role  AS ENUM ('receptionist', 'maid', 'manager', 'sysadmin');

-- ---------------------------------------------------------------------
-- Номерной фонд
-- ---------------------------------------------------------------------
CREATE TABLE room_category (
    category_id  smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name         varchar(20)  NOT NULL UNIQUE,
    capacity     smallint     NOT NULL CHECK (capacity BETWEEN 1 AND 4),
    extra_beds   smallint     NOT NULL DEFAULT 0 CHECK (extra_beds BETWEEN 0 AND 2),
    area_m2      numeric(5,1) CHECK (area_m2 > 0),
    description  text,
    CONSTRAINT chk_category_places CHECK (capacity + extra_beds <= 4)
);
COMMENT ON TABLE room_category IS 'Категория номера: «Стандарт», «Улучшенный», «Полулюкс», «Люкс»';

CREATE TABLE room (
    room_id      integer  GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_number  smallint NOT NULL UNIQUE CHECK (room_number BETWEEN 101 AND 912),
    floor        smallint NOT NULL CHECK (floor BETWEEN 1 AND 9),
    category_id  smallint NOT NULL REFERENCES room_category ON UPDATE CASCADE ON DELETE RESTRICT,
    status       room_status NOT NULL DEFAULT 'free',
    is_sellable  boolean  NOT NULL DEFAULT true,
    ooo_reason   varchar(200),
    ooo_until    date,
    CONSTRAINT chk_room_floor CHECK (room_number / 100 = floor),
    CONSTRAINT chk_room_ooo   CHECK ((status = 'out_of_order') = (ooo_reason IS NOT NULL))
);
CREATE INDEX ix_room_category ON room (category_id);
COMMENT ON COLUMN room.status IS 'Эксплуатационное состояние; «Забронирован» вычисляется в представлении v_room_board';

CREATE TABLE tariff (
    tariff_id        integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    category_id      smallint      NOT NULL REFERENCES room_category ON DELETE RESTRICT,
    name             varchar(60)   NOT NULL,
    price_per_night  numeric(10,2) NOT NULL CHECK (price_per_night BETWEEN 2500 AND 25000),
    valid_from       date          NOT NULL,
    valid_to         date          NOT NULL,
    cancel_terms     text,
    CONSTRAINT chk_tariff_period CHECK (valid_to >= valid_from),
    -- на одни сутки для категории действует ровно один тариф (БП-11)
    CONSTRAINT excl_tariff_overlap EXCLUDE USING gist (
        category_id WITH =, daterange(valid_from, valid_to, '[]') WITH &&)
);

-- ---------------------------------------------------------------------
-- Гости и сотрудники
-- ---------------------------------------------------------------------
CREATE TABLE guest (
    guest_id        integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    last_name       varchar(60)  NOT NULL,
    first_name      varchar(60)  NOT NULL,
    middle_name     varchar(60),
    birth_date      date CHECK (birth_date > DATE '1900-01-01'),
    doc_type        doc_type,
    doc_number      varchar(20),
    doc_issued_by   varchar(200),
    doc_issue_date  date,
    phone           varchar(16) CHECK (phone ~ '^\+[0-9]{10,15}$'),
    email           varchar(120) CHECK (email ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    loyalty         loyalty_status NOT NULL DEFAULT 'regular',
    is_anonymized   boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),
    -- у действующей карточки обязательны документ, телефон и дата рождения
    CONSTRAINT chk_guest_pd CHECK (is_anonymized OR (doc_type IS NOT NULL AND doc_number IS NOT NULL
                                                     AND phone IS NOT NULL AND birth_date IS NOT NULL)),
    CONSTRAINT chk_guest_doc_date CHECK (doc_issue_date IS NULL OR birth_date IS NULL OR doc_issue_date > birth_date)
);
CREATE UNIQUE INDEX ux_guest_document ON guest (doc_type, doc_number) WHERE NOT is_anonymized;
CREATE INDEX ix_guest_last_name ON guest (lower(last_name));
CREATE INDEX ix_guest_phone ON guest (phone);

CREATE TABLE employee (
    employee_id    integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name      varchar(150)  NOT NULL,
    role           employee_role NOT NULL,
    login          varchar(40)   NOT NULL UNIQUE CHECK (login ~ '^[a-z][a-z0-9_.]{2,39}$'),
    password_hash  text          NOT NULL,          -- bcrypt (pgcrypto crypt/gen_salt('bf'))
    is_active      boolean       NOT NULL DEFAULT true,
    floors         smallint[],                      -- закреплённые этажи горничной (ФТ-21)
    CONSTRAINT chk_maid_floors CHECK (role <> 'maid' OR cardinality(floors) > 0)
);

CREATE TABLE app_session (
    token_hash   char(64)    PRIMARY KEY,           -- sha256 от токена cookie; сам токен в БД не хранится
    employee_id  integer     NOT NULL REFERENCES employee ON DELETE CASCADE,
    created_at   timestamptz NOT NULL DEFAULT now(),
    expires_at   timestamptz NOT NULL,
    remote_addr  inet
);
CREATE INDEX ix_app_session_expires ON app_session (expires_at);

-- ---------------------------------------------------------------------
-- Бронирования, счета, платежи
-- ---------------------------------------------------------------------
CREATE TABLE service (
    service_id          smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name                varchar(80)   NOT NULL UNIQUE,
    price               numeric(10,2) NOT NULL CHECK (price >= 0),
    included_in_tariff  boolean       NOT NULL DEFAULT false,
    is_active           boolean       NOT NULL DEFAULT true
);

CREATE TABLE booking (
    booking_id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    guest_id          integer        NOT NULL REFERENCES guest ON DELETE RESTRICT,
    room_id           integer        NOT NULL REFERENCES room  ON DELETE RESTRICT,
    check_in          date           NOT NULL,
    check_out         date           NOT NULL,
    guests_count      smallint       NOT NULL CHECK (guests_count BETWEEN 1 AND 4),
    status            booking_status NOT NULL DEFAULT 'created',
    channel           sales_channel  NOT NULL,
    employee_id       integer        REFERENCES employee ON DELETE SET NULL,
    wishes            varchar(500),
    total_cost        numeric(12,2)  NOT NULL CHECK (total_cost >= 0),
    first_night_cost  numeric(10,2)  NOT NULL CHECK (first_night_cost >= 0),
    created_at        timestamptz    NOT NULL DEFAULT now(),
    confirmed_at      timestamptz,
    checked_in_at     timestamptz,
    checked_out_at    timestamptz,
    cancelled_at      timestamptz,
    CONSTRAINT chk_booking_dates    CHECK (check_out > check_in),            -- БП-3
    CONSTRAINT chk_booking_max_stay CHECK (check_out - check_in <= 30),
    -- БП-1: номер не может быть закреплён за двумя действующими бронями с пересечением дат
    CONSTRAINT excl_booking_room_overlap EXCLUDE USING gist (
        room_id WITH =, daterange(check_in, check_out, '[)') WITH &&)
        WHERE (status IN ('created', 'confirmed', 'checked_in'))
);
CREATE INDEX ix_booking_guest  ON booking (guest_id);
CREATE INDEX ix_booking_status ON booking (status);
CREATE INDEX ix_booking_dates  ON booking (check_in, check_out);

CREATE TABLE invoice (
    invoice_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id  bigint NOT NULL UNIQUE REFERENCES booking ON DELETE RESTRICT,
    status      invoice_status NOT NULL DEFAULT 'open',
    created_at  timestamptz NOT NULL DEFAULT now(),
    closed_at   timestamptz
);

CREATE TABLE invoice_item (
    item_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    invoice_id   bigint        NOT NULL REFERENCES invoice ON DELETE RESTRICT,
    kind         item_kind     NOT NULL,
    service_id   smallint      REFERENCES service ON DELETE RESTRICT,
    description  varchar(200)  NOT NULL,
    stay_date    date,
    quantity     numeric(8,2)  NOT NULL CHECK (quantity > 0),
    price        numeric(10,2) NOT NULL CHECK (price >= 0),
    amount       numeric(12,2) GENERATED ALWAYS AS (round(quantity * price, 2)) STORED,
    is_void      boolean       NOT NULL DEFAULT false,   -- позиции не удаляются, а сторнируются
    employee_id  integer       REFERENCES employee ON DELETE SET NULL,
    created_at   timestamptz   NOT NULL DEFAULT now(),
    CONSTRAINT chk_item_service CHECK ((kind = 'service') = (service_id IS NOT NULL)),
    CONSTRAINT chk_item_stay    CHECK (kind <> 'accommodation' OR stay_date IS NOT NULL)
);
CREATE INDEX ix_invoice_item_invoice ON invoice_item (invoice_id);
CREATE INDEX ix_invoice_item_stay ON invoice_item (stay_date) WHERE kind = 'accommodation' AND NOT is_void;

CREATE TABLE payment (
    payment_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    invoice_id   bigint         NOT NULL REFERENCES invoice ON DELETE RESTRICT,
    amount       numeric(12,2)  NOT NULL CHECK (amount <> 0),   -- отрицательная сумма = возврат
    method       payment_method NOT NULL,
    paid_at      timestamptz    NOT NULL DEFAULT now(),
    employee_id  integer        REFERENCES employee ON DELETE SET NULL
);
CREATE INDEX ix_payment_invoice ON payment (invoice_id);

-- ---------------------------------------------------------------------
-- Хозяйственная служба
-- ---------------------------------------------------------------------
CREATE TABLE cleaning_task (
    task_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_id      integer       NOT NULL REFERENCES room ON DELETE RESTRICT,
    employee_id  integer       REFERENCES employee ON DELETE SET NULL,
    type         cleaning_type NOT NULL,
    status       task_status   NOT NULL DEFAULT 'new',
    created_at   timestamptz   NOT NULL DEFAULT now(),
    started_at   timestamptz,
    finished_at  timestamptz,
    CONSTRAINT chk_task_done CHECK ((status = 'done') = (finished_at IS NOT NULL)),
    CONSTRAINT chk_task_time CHECK (finished_at IS NULL OR finished_at >= created_at)
);
-- не более одного незавершённого задания на номер
CREATE UNIQUE INDEX ux_cleaning_active ON cleaning_task (room_id) WHERE status <> 'done';
CREATE INDEX ix_cleaning_employee ON cleaning_task (employee_id) WHERE status <> 'done';

-- ---------------------------------------------------------------------
-- Журнал аудита (БТ-15)
-- ---------------------------------------------------------------------
CREATE TABLE audit_log (
    audit_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    table_name  name        NOT NULL,
    record_id   bigint      NOT NULL,
    action      char(1)     NOT NULL CHECK (action IN ('I', 'U', 'D')),
    old_data    jsonb,
    new_data    jsonb,
    db_user     name        NOT NULL DEFAULT session_user,
    app_user    varchar(40),
    changed_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_audit_record ON audit_log (table_name, record_id);

RESET ROLE;
