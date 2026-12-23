-- Схема БД АРМ тату-салона, версия 1.
-- Деньги — INTEGER копейки, количества — INTEGER тысячные.
-- Все FK — ON DELETE RESTRICT; запись (record) — AUTOINCREMENT.

PRAGMA foreign_keys = ON;
PRAGMA user_version = 1;

CREATE TABLE client (
    id          INTEGER PRIMARY KEY,
    last_name   TEXT NOT NULL CHECK (length(trim(last_name)) > 0),
    first_name  TEXT NOT NULL CHECK (length(trim(first_name)) > 0),
    middle_name TEXT,
    phone       TEXT NOT NULL UNIQUE CHECK (length(trim(phone)) >= 10),
    comment     TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE master (
    id             INTEGER PRIMARY KEY,
    last_name      TEXT NOT NULL CHECK (length(trim(last_name)) > 0),
    first_name     TEXT NOT NULL CHECK (length(trim(first_name)) > 0),
    middle_name    TEXT,
    phone          TEXT,
    specialization TEXT,
    is_active      INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at     TEXT NOT NULL
);

CREATE TABLE service (
    id               INTEGER PRIMARY KEY,
    name             TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    price_kopecks    INTEGER NOT NULL CHECK (price_kopecks > 0),
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0 AND duration_minutes <= 1440),
    description      TEXT,
    is_active        INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at       TEXT NOT NULL
);

CREATE TABLE sketch (
    id          INTEGER PRIMARY KEY,
    client_id   INTEGER NOT NULL REFERENCES client (id) ON DELETE RESTRICT,
    title       TEXT NOT NULL CHECK (length(trim(title)) > 0),
    description TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE record (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id        INTEGER NOT NULL REFERENCES client (id) ON DELETE RESTRICT,
    master_id        INTEGER NOT NULL REFERENCES master (id) ON DELETE RESTRICT,
    service_id       INTEGER NOT NULL REFERENCES service (id) ON DELETE RESTRICT,
    planned_start    TEXT NOT NULL,
    planned_end      TEXT NOT NULL,
    actual_start     TEXT,
    actual_end       TEXT,
    status           TEXT NOT NULL CHECK (
                         status IN (
                             'Запланирована',
                             'Подтверждена',
                             'В работе',
                             'Завершена',
                             'Отменена',
                             'Неявка'
                         )
                     ),
    price_kopecks    INTEGER NOT NULL CHECK (price_kopecks > 0),
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0 AND duration_minutes <= 1440),
    comment          TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    CHECK (planned_end > planned_start),
    CHECK (actual_start IS NULL OR actual_end IS NULL OR actual_end > actual_start),
    CHECK (status NOT IN ('В работе', 'Завершена') OR actual_start IS NOT NULL),
    CHECK (status <> 'Завершена' OR actual_end IS NOT NULL)
);

CREATE TABLE payment (
    id             INTEGER PRIMARY KEY,
    record_id      INTEGER NOT NULL REFERENCES record (id) ON DELETE RESTRICT,
    kind           TEXT NOT NULL CHECK (kind IN ('payment', 'refund')),
    amount_kopecks INTEGER NOT NULL CHECK (amount_kopecks > 0),
    paid_at        TEXT NOT NULL,
    comment        TEXT,
    created_at     TEXT NOT NULL
);

CREATE TABLE material (
    id                      INTEGER PRIMARY KEY,
    name                    TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    unit                    TEXT NOT NULL CHECK (length(trim(unit)) > 0),
    stock_thousandths       INTEGER NOT NULL DEFAULT 0 CHECK (stock_thousandths >= 0),
    cost_per_unit_kopecks   INTEGER NOT NULL DEFAULT 0 CHECK (cost_per_unit_kopecks >= 0),
    is_active               INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at              TEXT NOT NULL
);

CREATE TABLE material_expense (
    id                  INTEGER PRIMARY KEY,
    record_id           INTEGER NOT NULL REFERENCES record (id) ON DELETE RESTRICT,
    material_id         INTEGER NOT NULL REFERENCES material (id) ON DELETE RESTRICT,
    quantity_thousandths INTEGER NOT NULL CHECK (quantity_thousandths > 0),
    unit_cost_kopecks   INTEGER NOT NULL CHECK (unit_cost_kopecks >= 0),
    total_cost_kopecks  INTEGER NOT NULL CHECK (total_cost_kopecks >= 0),
    created_at          TEXT NOT NULL,
    UNIQUE (record_id, material_id)
);

CREATE TABLE master_service (
    master_id  INTEGER NOT NULL REFERENCES master (id) ON DELETE RESTRICT,
    service_id INTEGER NOT NULL REFERENCES service (id) ON DELETE RESTRICT,
    PRIMARY KEY (master_id, service_id)
);

CREATE TABLE record_history (
    id          INTEGER PRIMARY KEY,
    record_id   INTEGER NOT NULL REFERENCES record (id) ON DELETE RESTRICT,
    from_status TEXT CHECK (
                    from_status IS NULL
                    OR from_status IN (
                        'Запланирована',
                        'Подтверждена',
                        'В работе',
                        'Завершена',
                        'Отменена',
                        'Неявка'
                    )
                ),
    to_status   TEXT NOT NULL CHECK (
                    to_status IN (
                        'Запланирована',
                        'Подтверждена',
                        'В работе',
                        'Завершена',
                        'Отменена',
                        'Неявка'
                    )
                ),
    changed_at  TEXT NOT NULL,
    comment     TEXT,
    CHECK (from_status IS NULL OR from_status <> to_status)
);

CREATE INDEX idx_record_master_planned_start
    ON record (master_id, planned_start);

CREATE VIEW v_record_card AS
SELECT
    r.id AS record_id,
    r.id AS id,
    r.client_id,
    c.first_name || ' ' || c.last_name AS client_name,
    c.last_name
        || ' ' || c.first_name
        || COALESCE(' ' || NULLIF(c.middle_name, ''), '') AS client_full_name,
    c.last_name
        || ' ' || c.first_name
        || COALESCE(' ' || NULLIF(c.middle_name, ''), '') AS client_fio,
    c.phone AS client_phone,
    r.master_id,
    m.last_name
        || ' ' || m.first_name
        || COALESCE(' ' || NULLIF(m.middle_name, ''), '') AS master_name,
    m.last_name
        || ' ' || m.first_name
        || COALESCE(' ' || NULLIF(m.middle_name, ''), '') AS master_fio,
    m.last_name AS master_short_name,
    r.service_id,
    s.name AS service_name,
    r.status,
    r.planned_start,
    r.planned_end,
    r.actual_start,
    r.actual_end,
    r.price_kopecks,
    r.duration_minutes,
    r.comment,
    r.created_at,
    r.updated_at,
    COALESCE(p.paid_kopecks, 0) AS payments_kopecks,
    COALESCE(p.refund_kopecks, 0) AS refund_kopecks,
    COALESCE(p.paid_kopecks, 0) - COALESCE(p.refund_kopecks, 0) AS paid_kopecks,
    COALESCE(p.paid_kopecks, 0) - COALESCE(p.refund_kopecks, 0) AS net_paid_kopecks,
    CASE
        WHEN r.status IN ('Отменена', 'Неявка')
        THEN 0
        ELSE MAX(
            r.price_kopecks - (COALESCE(p.paid_kopecks, 0) - COALESCE(p.refund_kopecks, 0)),
            0
        )
    END AS remaining_kopecks,
    CASE
        WHEN r.status = 'Завершена'
        THEN MAX(r.price_kopecks - (COALESCE(p.paid_kopecks, 0) - COALESCE(p.refund_kopecks, 0)), 0)
        ELSE 0
    END AS debt_kopecks,
    CASE
        WHEN r.status = 'Завершена'
        THEN MAX((COALESCE(p.paid_kopecks, 0) - COALESCE(p.refund_kopecks, 0)) - r.price_kopecks, 0)
        ELSE 0
    END AS overpaid_kopecks
FROM record AS r
JOIN client AS c ON c.id = r.client_id
JOIN master AS m ON m.id = r.master_id
JOIN service AS s ON s.id = r.service_id
LEFT JOIN (
    SELECT
        record_id,
        SUM(CASE WHEN kind = 'payment' THEN amount_kopecks ELSE 0 END) AS paid_kopecks,
        SUM(CASE WHEN kind = 'refund' THEN amount_kopecks ELSE 0 END) AS refund_kopecks
    FROM payment
    GROUP BY record_id
) AS p ON p.record_id = r.id;
