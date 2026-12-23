-- SQL-07
-- Категория: отчёт Р-2 по услугам.
-- Назначение: выручка, средний чек, себестоимость и маржа по завершённым записям.
-- Параметры:
--   :date_from — начало периода (включительно, ISO);
--   :date_to   — конец периода (исключительно, ISO).
-- Результат: группировка по услуге; средний чек — half-up целочисленно.
-- Таблицы: VIEW v_record_card, material_expense.
-- Применение: ReportService.by_service, экран отчёта (срез 3).
WITH completed AS (
    SELECT
        v.record_id,
        v.service_id,
        v.service_name,
        v.price_kopecks,
        COALESCE(me.materials_cost_kopecks, 0) AS materials_cost_kopecks
    FROM v_record_card AS v
    LEFT JOIN (
        SELECT record_id, SUM(total_cost_kopecks) AS materials_cost_kopecks
        FROM material_expense
        GROUP BY record_id
    ) AS me ON me.record_id = v.record_id
    WHERE v.status = 'Завершена'
      AND v.planned_start >= :date_from
      AND v.planned_start < :date_to
)
SELECT
    service_id,
    service_name,
    COUNT(*) AS records_count,
    SUM(price_kopecks) AS revenue_kopecks,
    (SUM(price_kopecks) + COUNT(*) / 2) / COUNT(*) AS average_check_kopecks,
    SUM(materials_cost_kopecks) AS materials_cost_kopecks,
    SUM(price_kopecks) - SUM(materials_cost_kopecks) AS margin_kopecks
FROM completed
GROUP BY service_id, service_name
HAVING COUNT(*) > 0
ORDER BY revenue_kopecks DESC, service_name, service_id;
