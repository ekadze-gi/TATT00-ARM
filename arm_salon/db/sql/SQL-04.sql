-- SQL-04
-- Категория: допуски мастера.
-- Назначение: активные мастера, допущенные к услуге.
-- Параметры: :service_id — идентификатор услуги.
-- Результат: мастер и услуга (пары master_service).
-- Таблицы: master_service, master, service.
-- Применение: RecordService/CatalogService.list_allowed_masters, выбор мастера (срез 3).
SELECT
    m.id AS master_id,
    m.last_name
        || ' ' || m.first_name
        || COALESCE(' ' || NULLIF(m.middle_name, ''), '') AS master_name,
    ms.service_id,
    s.name AS service_name
FROM master_service AS ms
JOIN master AS m ON m.id = ms.master_id
JOIN service AS s ON s.id = ms.service_id
WHERE ms.service_id = :service_id
  AND m.is_active = 1
ORDER BY m.last_name, m.first_name, m.id;
