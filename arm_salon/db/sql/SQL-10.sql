-- SQL-10
-- Категория: создание записи.
-- Назначение: INSERT записи со снимком цены и длительности услуги на момент создания.
-- Параметры:
--   :client_id, :master_id, :service_id — связи;
--   :planned_start — начало, ISO;
--   :comment       — комментарий или NULL;
--   :now           — метка создания/изменения, ISO.
-- Результат: id созданной записи.
-- Таблицы: record, service.
-- Применение: RecordService.create, транзакция BEGIN IMMEDIATE.
INSERT INTO record (
    client_id,
    master_id,
    service_id,
    planned_start,
    planned_end,
    actual_start,
    actual_end,
    status,
    price_kopecks,
    duration_minutes,
    comment,
    created_at,
    updated_at
)
SELECT
    :client_id,
    :master_id,
    s.id,
    :planned_start,
    strftime(
        '%Y-%m-%dT%H:%M:%S',
        datetime(:planned_start, '+' || s.duration_minutes || ' minutes')
    ),
    NULL,
    NULL,
    'Запланирована',
    s.price_kopecks,
    s.duration_minutes,
    :comment,
    :now,
    :now
FROM service AS s
WHERE s.id = :service_id
RETURNING id;
