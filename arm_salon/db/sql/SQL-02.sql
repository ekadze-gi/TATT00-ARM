-- SQL-02
-- Категория: реестр клиентов.
-- Назначение: список клиентов с поиском, числом записей и суммой долга.
-- Параметры: :search — подстрока (ФИО в двух порядках или телефон), NULL — все.
-- Сортировка: подставляется только из белого списка (см. sql_loader).
-- Результат: клиент, ФИО (фамилия имя), ФИО для показа (имя фамилия),
--            телефон, количество записей, долг по завершённым записям.
-- Таблицы: client, VIEW v_record_card.
-- Применение: CatalogService.list_clients, экран клиентов (срез 3).
WITH client_rows AS (
    SELECT
        c.id AS client_id,
        c.last_name
            || ' ' || c.first_name
            || COALESCE(' ' || NULLIF(c.middle_name, ''), '') AS full_name,
        c.first_name || ' ' || c.last_name AS display_name,
        c.phone AS phone
    FROM client AS c
)
SELECT
    cl.client_id,
    cl.full_name,
    cl.display_name,
    cl.phone,
    COUNT(v.record_id) AS record_count,
    COALESCE(SUM(v.debt_kopecks), 0) AS debt_kopecks
FROM client_rows AS cl
LEFT JOIN v_record_card AS v ON v.client_id = cl.client_id
WHERE (
        :search IS NULL
        OR cl.full_name LIKE :search ESCAPE '\'
        OR cl.display_name LIKE :search ESCAPE '\'
        OR cl.phone LIKE :search ESCAPE '\'
      )
GROUP BY cl.client_id, cl.full_name, cl.display_name, cl.phone
-- {{order_by}}
