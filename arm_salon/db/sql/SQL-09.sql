-- SQL-09
-- Категория: клиенты без записей.
-- Назначение: клиенты, у которых ещё нет ни одной записи.
-- Параметры: нет.
-- Результат: клиент, ФИО, телефон, дата создания.
-- Таблицы: client, record (NOT EXISTS).
-- Применение: CatalogService.clients_without_records, экран клиентов (срез 3).
SELECT
    c.id AS client_id,
    c.last_name
        || ' ' || c.first_name
        || COALESCE(' ' || NULLIF(c.middle_name, ''), '') AS full_name,
    c.first_name || ' ' || c.last_name AS display_name,
    c.phone,
    c.created_at
FROM client AS c
WHERE NOT EXISTS (
    SELECT 1
    FROM record AS r
    WHERE r.client_id = c.id
)
ORDER BY c.last_name, c.first_name, c.id;
