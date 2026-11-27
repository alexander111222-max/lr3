-- =====================================================================
-- АИС «Гостиница». Скрипт 07: расширение схемы для итогового MVP
--   * гостевой портал (учётные записи гостей, отзывы, обращения, новости, FAQ, рассылка)
--   * маркетинг (сезоны, политики отмены, промокоды, квоты каналов)
--   * персонал (отделы, должности, смены, уведомления)
--   * хозяйственная и техническая службы (чек-листы уборки, склад, мини-бар,
--     заявки на ремонт, бюро находок)
--   * финансы (кассовые смены, фискальные чеки, баллы лояльности)
--   * системные таблицы (настройки, журнал входов, очередь писем)
-- =====================================================================
SET ROLE hotel_owner;
SET search_path = hotel, public;

ALTER TYPE employee_role ADD VALUE IF NOT EXISTS 'engineer';
ALTER TYPE item_kind     ADD VALUE IF NOT EXISTS 'minibar';
CREATE TYPE request_status AS ENUM ('new', 'in_progress', 'done', 'rejected');
CREATE TYPE priority_level AS ENUM ('low', 'normal', 'high', 'urgent');
CREATE TYPE review_status  AS ENUM ('pending', 'published', 'rejected');
CREATE TYPE lf_status      AS ENUM ('stored', 'returned', 'disposed');
CREATE TYPE mail_status    AS ENUM ('queued', 'sent', 'failed');

-- ---------------------------------------------------------------------
-- Справочники
-- ---------------------------------------------------------------------
CREATE TABLE country (
    country_code char(2)     PRIMARY KEY CHECK (country_code ~ '^[A-Z]{2}$'),
    name         varchar(60) NOT NULL UNIQUE
);
INSERT INTO country VALUES ('RU', 'Россия'), ('BY', 'Беларусь'), ('KZ', 'Казахстан'), ('AM', 'Армения'),
    ('UZ', 'Узбекистан'), ('DE', 'Германия'), ('FR', 'Франция'), ('CN', 'Китай'), ('TR', 'Турция'), ('US', 'США');
ALTER TABLE guest ADD COLUMN citizenship char(2) REFERENCES country DEFAULT 'RU';

CREATE TABLE amenity (
    amenity_id smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name       varchar(60) NOT NULL UNIQUE,
    icon       varchar(30) NOT NULL DEFAULT 'check',
    group_name varchar(30) NOT NULL DEFAULT 'Комфорт'
);
-- подробная карточка категории для сайта
ALTER TABLE room_category ADD COLUMN long_description text;
ALTER TABLE room_category ADD COLUMN bed_type  varchar(80);
ALTER TABLE room_category ADD COLUMN view_type varchar(80);
ALTER TABLE room_category ADD COLUMN floors_text varchar(40);
CREATE TABLE category_amenity (
    category_id smallint NOT NULL REFERENCES room_category ON DELETE CASCADE,
    amenity_id  smallint NOT NULL REFERENCES amenity ON DELETE CASCADE,
    PRIMARY KEY (category_id, amenity_id)
);
CREATE TABLE category_photo (
    photo_id    integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    category_id smallint     NOT NULL REFERENCES room_category ON DELETE CASCADE,
    url         varchar(200) NOT NULL CHECK (url ~ '^/static/[A-Za-z0-9_./-]+$'),
    caption     varchar(120),
    sort_order  smallint NOT NULL DEFAULT 1,
    UNIQUE (category_id, sort_order)
);
CREATE TABLE cancellation_policy (
    policy_id      smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name           varchar(60)  NOT NULL UNIQUE,
    free_hours     smallint     NOT NULL CHECK (free_hours BETWEEN 0 AND 720),
    penalty_nights numeric(3,1) NOT NULL CHECK (penalty_nights BETWEEN 0 AND 5),
    description    text
);
ALTER TABLE room_category ADD COLUMN policy_id smallint REFERENCES cancellation_policy;

CREATE TABLE season (
    season_id  smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name       varchar(40)  NOT NULL,
    date_from  date         NOT NULL,
    date_to    date         NOT NULL,
    coefficient numeric(4,2) NOT NULL CHECK (coefficient BETWEEN 0.5 AND 3),
    CHECK (date_to >= date_from),
    EXCLUDE USING gist (daterange(date_from, date_to, '[]') WITH &&)
);
ALTER TABLE tariff ADD COLUMN season_id smallint REFERENCES season;

-- ---------------------------------------------------------------------
-- Маркетинг и каналы продаж
-- ---------------------------------------------------------------------
CREATE TABLE promo_code (
    promo_id     integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code         varchar(20)  NOT NULL UNIQUE CHECK (code ~ '^[A-Z0-9]{4,20}$'),
    discount_pct numeric(4,1) NOT NULL CHECK (discount_pct BETWEEN 1 AND 50),
    valid_from   date NOT NULL,
    valid_to     date NOT NULL,
    max_uses     integer NOT NULL DEFAULT 100 CHECK (max_uses > 0),
    used_count   integer NOT NULL DEFAULT 0,
    is_active    boolean NOT NULL DEFAULT true,
    description  varchar(200),
    CHECK (valid_to >= valid_from),
    CHECK (used_count BETWEEN 0 AND max_uses)
);
CREATE TABLE channel_quota (
    channel     sales_channel NOT NULL,
    category_id smallint      NOT NULL REFERENCES room_category,
    quota_date  date          NOT NULL,
    rooms       smallint      NOT NULL CHECK (rooms >= 0),
    PRIMARY KEY (channel, category_id, quota_date)
);

-- ---------------------------------------------------------------------
-- Гостевой портал
-- ---------------------------------------------------------------------
CREATE TABLE guest_account (
    account_id    integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    guest_id      integer UNIQUE REFERENCES guest ON DELETE SET NULL,
    email         varchar(120) NOT NULL UNIQUE CHECK (email = lower(email) AND email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    password_hash text         NOT NULL,
    full_name     varchar(150) NOT NULL,
    phone         varchar(16)  CHECK (phone ~ '^\+[0-9]{10,15}$'),
    created_at    timestamptz  NOT NULL DEFAULT now(),
    last_login_at timestamptz,
    is_active     boolean      NOT NULL DEFAULT true
);
CREATE TABLE guest_session (
    token_hash char(64)    PRIMARY KEY,
    account_id integer     NOT NULL REFERENCES guest_account ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);

-- номер брони для гостя (без раскрытия внутреннего идентификатора) и привязка к учётной записи
ALTER TABLE booking ADD COLUMN public_code char(8) NOT NULL UNIQUE
    DEFAULT upper(substr(md5(random()::text || clock_timestamp()::text), 1, 8));
ALTER TABLE booking ADD COLUMN account_id integer REFERENCES guest_account ON DELETE SET NULL;

CREATE TABLE promo_redemption (
    redemption_id   integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    promo_id        integer NOT NULL REFERENCES promo_code,
    booking_id      bigint  NOT NULL UNIQUE REFERENCES booking,
    discount_amount numeric(12,2) NOT NULL CHECK (discount_amount >= 0),
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE review (
    review_id  integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id bigint   NOT NULL UNIQUE REFERENCES booking,
    rating     smallint NOT NULL CHECK (rating BETWEEN 1 AND 5),
    title      varchar(120) NOT NULL,
    body       text     NOT NULL CHECK (length(body) BETWEEN 10 AND 2000),
    status     review_status NOT NULL DEFAULT 'pending',
    created_at timestamptz NOT NULL DEFAULT now(),
    reply      text CHECK (length(reply) <= 2000),
    replied_by integer REFERENCES employee,
    replied_at timestamptz
);
CREATE TABLE contact_message (
    message_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name       varchar(100) NOT NULL,
    email      varchar(120) NOT NULL CHECK (email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    phone      varchar(16),
    subject    varchar(150) NOT NULL,
    body       text NOT NULL CHECK (length(body) BETWEEN 10 AND 3000),
    status     request_status NOT NULL DEFAULT 'new',
    created_at timestamptz NOT NULL DEFAULT now(),
    handled_by integer REFERENCES employee,
    handled_at timestamptz,
    answer     text
);
CREATE TABLE newsletter_subscription (
    email         varchar(120) PRIMARY KEY CHECK (email = lower(email)),
    subscribed_at timestamptz NOT NULL DEFAULT now(),
    is_active     boolean NOT NULL DEFAULT true
);
CREATE TABLE news (
    news_id      integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title        varchar(150) NOT NULL,
    body         text NOT NULL,
    published_at timestamptz NOT NULL DEFAULT now(),
    is_published boolean NOT NULL DEFAULT true,
    author_id    integer REFERENCES employee
);
CREATE TABLE faq (
    faq_id       integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    question     varchar(200) NOT NULL UNIQUE,
    answer       text NOT NULL,
    sort_order   smallint NOT NULL DEFAULT 10,
    is_published boolean  NOT NULL DEFAULT true
);

-- ---------------------------------------------------------------------
-- Бронирование: проживающие и история состояний
-- ---------------------------------------------------------------------
CREATE TABLE booking_guest (
    booking_id bigint  NOT NULL REFERENCES booking ON DELETE CASCADE,
    guest_id   integer NOT NULL REFERENCES guest,
    is_main    boolean NOT NULL DEFAULT false,
    PRIMARY KEY (booking_id, guest_id)
);
CREATE UNIQUE INDEX ux_booking_guest_main ON booking_guest (booking_id) WHERE is_main;

CREATE TABLE booking_status_history (
    history_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id bigint NOT NULL REFERENCES booking,
    old_status booking_status,
    new_status booking_status NOT NULL,
    changed_at timestamptz NOT NULL DEFAULT now(),
    changed_by varchar(60)
);
CREATE INDEX ix_bsh_booking ON booking_status_history (booking_id);

-- ---------------------------------------------------------------------
-- Персонал
-- ---------------------------------------------------------------------
CREATE TABLE department (
    department_id smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          varchar(60) NOT NULL UNIQUE
);
CREATE TABLE job_position (
    position_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    department_id smallint NOT NULL REFERENCES department,
    name          varchar(60) NOT NULL,
    UNIQUE (department_id, name)
);
ALTER TABLE employee ADD COLUMN position_id smallint REFERENCES job_position;
ALTER TABLE employee ADD COLUMN phone varchar(16) CHECK (phone ~ '^\+[0-9]{10,15}$');
ALTER TABLE employee ADD COLUMN hired_at date NOT NULL DEFAULT current_date;

CREATE TABLE work_shift (
    shift_id    integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    employee_id integer NOT NULL REFERENCES employee ON DELETE CASCADE,
    shift_date  date NOT NULL,
    starts_at   time NOT NULL,
    ends_at     time NOT NULL,
    note        varchar(100),
    CHECK (ends_at <> starts_at),
    UNIQUE (employee_id, shift_date)
);
CREATE TABLE notification (
    notification_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    employee_id     integer REFERENCES employee ON DELETE CASCADE,
    role            employee_role,
    title           varchar(150) NOT NULL,
    body            varchar(500),
    link            varchar(200) CHECK (link ~ '^[a-z_]+\.py(\?[A-Za-z0-9_=&]*)?$'),
    created_at      timestamptz NOT NULL DEFAULT now(),
    read_at         timestamptz,
    CHECK (employee_id IS NOT NULL OR role IS NOT NULL)
);
CREATE INDEX ix_notification_unread ON notification (created_at) WHERE read_at IS NULL;

-- ---------------------------------------------------------------------
-- Техническая и хозяйственная службы
-- ---------------------------------------------------------------------
CREATE TABLE maintenance_request (
    request_id   integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_id      integer REFERENCES room,
    location     varchar(100),
    description  varchar(500) NOT NULL CHECK (length(description) >= 5),
    priority     priority_level NOT NULL DEFAULT 'normal',
    status       request_status NOT NULL DEFAULT 'new',
    reported_by  integer REFERENCES employee,
    assigned_to  integer REFERENCES employee,
    room_blocked boolean NOT NULL DEFAULT false,
    created_at   timestamptz NOT NULL DEFAULT now(),
    resolved_at  timestamptz,
    resolution   varchar(500),
    CHECK (room_id IS NOT NULL OR location IS NOT NULL),
    CHECK ((status IN ('done', 'rejected')) = (resolved_at IS NOT NULL))
);
CREATE TABLE lost_found_item (
    item_id       integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_id       integer REFERENCES room,
    description   varchar(300) NOT NULL,
    found_at      timestamptz NOT NULL DEFAULT now(),
    found_by      integer REFERENCES employee,
    storage_place varchar(60) NOT NULL DEFAULT 'Сейф службы приёма',
    status        lf_status NOT NULL DEFAULT 'stored',
    guest_id      integer REFERENCES guest,
    closed_at     timestamptz,
    CHECK ((status = 'stored') = (closed_at IS NULL))
);
CREATE TABLE cleaning_checklist_item (
    item_id    smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    type       cleaning_type NOT NULL,
    name       varchar(100)  NOT NULL,
    sort_order smallint      NOT NULL DEFAULT 10,
    UNIQUE (type, name)
);
CREATE TABLE cleaning_task_check (
    task_id    bigint   NOT NULL REFERENCES cleaning_task ON DELETE CASCADE,
    item_id    smallint NOT NULL REFERENCES cleaning_checklist_item,
    checked_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (task_id, item_id)
);
CREATE TABLE inventory_item (
    item_id        smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name           varchar(80)   NOT NULL UNIQUE,
    unit           varchar(10)   NOT NULL DEFAULT 'шт',
    quantity       numeric(10,2) NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    min_quantity   numeric(10,2) NOT NULL DEFAULT 0 CHECK (min_quantity >= 0),
    per_cleaning   numeric(6,2)  NOT NULL DEFAULT 0 CHECK (per_cleaning >= 0)   -- расход на одну выездную уборку
);
CREATE TABLE inventory_movement (
    movement_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    item_id     smallint      NOT NULL REFERENCES inventory_item,
    delta       numeric(10,2) NOT NULL CHECK (delta <> 0),
    reason      varchar(100)  NOT NULL,
    task_id     bigint REFERENCES cleaning_task,
    employee_id integer REFERENCES employee,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE minibar_item (
    item_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name      varchar(60)   NOT NULL UNIQUE,
    price     numeric(10,2) NOT NULL CHECK (price > 0),
    is_active boolean NOT NULL DEFAULT true
);
CREATE TABLE minibar_consumption (
    consumption_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id      bigint   NOT NULL REFERENCES booking,
    item_id         smallint NOT NULL REFERENCES minibar_item,
    quantity        smallint NOT NULL CHECK (quantity BETWEEN 1 AND 20),
    invoice_item_id bigint   NOT NULL UNIQUE REFERENCES invoice_item,
    recorded_by     integer  REFERENCES employee,
    recorded_at     timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- Финансы
-- ---------------------------------------------------------------------
CREATE TABLE cash_shift (
    shift_id     integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    employee_id  integer NOT NULL REFERENCES employee,
    opened_at    timestamptz NOT NULL DEFAULT now(),
    closed_at    timestamptz,
    opening_cash numeric(12,2) NOT NULL CHECK (opening_cash >= 0),
    closing_cash numeric(12,2) CHECK (closing_cash >= 0),
    expected_cash numeric(12,2),
    CHECK ((closed_at IS NULL) = (closing_cash IS NULL))
);
CREATE UNIQUE INDEX ux_cash_shift_open ON cash_shift (employee_id) WHERE closed_at IS NULL;
ALTER TABLE payment ADD COLUMN cash_shift_id integer REFERENCES cash_shift;

CREATE TABLE fiscal_receipt (
    receipt_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    payment_id     bigint NOT NULL UNIQUE REFERENCES payment,
    receipt_number varchar(20) NOT NULL UNIQUE,
    kind           varchar(10) NOT NULL CHECK (kind IN ('income', 'refund')),
    total          numeric(12,2) NOT NULL CHECK (total > 0),
    issued_at      timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE loyalty_transaction (
    tx_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    guest_id   integer NOT NULL REFERENCES guest,
    booking_id bigint REFERENCES booking,
    points     integer NOT NULL CHECK (points <> 0),
    reason     varchar(100) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_loyalty_guest ON loyalty_transaction (guest_id);

-- ---------------------------------------------------------------------
-- Системные таблицы
-- ---------------------------------------------------------------------
CREATE TABLE app_setting (
    key         varchar(50) PRIMARY KEY CHECK (key ~ '^[a-z_]+$'),
    value       varchar(500) NOT NULL,
    description varchar(200)
);
CREATE TABLE login_attempt (
    attempt_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    login        varchar(120) NOT NULL,
    is_staff     boolean NOT NULL,
    success      boolean NOT NULL,
    remote_addr  inet,
    attempted_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_login_attempt ON login_attempt (login, attempted_at);
CREATE TABLE email_outbox (
    email_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    recipient  varchar(120) NOT NULL,
    subject    varchar(200) NOT NULL,
    body       text NOT NULL,
    status     mail_status NOT NULL DEFAULT 'queued',
    created_at timestamptz NOT NULL DEFAULT now(),
    sent_at    timestamptz
);

RESET ROLE;
