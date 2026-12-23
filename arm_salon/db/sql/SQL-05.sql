-- SQL-05
-- Категория: проверка пересечений.
-- Назначение: активные записи мастера, пересекающие интервал [range_start, range_end).
-- Параметры:
--   :master_id          — мастер;
--   :range_start        — начало проверяемого интервала (включительно, ISO);
--   :range_end          — окончание проверяемого интервала (исключительно, ISO);
--   :exclude_record_id  — запись, которую не учитывать при редактировании, NULL — нет.
-- Результат: пересекающиеся записи; стык конец == начало не попадает.
-- Таблицы: record; индекс idx_record_master_planned_start (INDEXED BY).
-- Применение: RecordService при создании/редактировании, EXPLAIN в scripts/explain.py.
SELECT
    r.id AS record_id,
    r.master_id,
    r.planned_start,
    r.planned_end,
    r.status
FROM record AS r INDEXED BY idx_record_master_planned_start
WHERE r.master_id = :master_id
  AND r.status IN ('Запланирована', 'Подтверждена', 'В работе')
  AND r.planned_start < :range_end
  AND r.planned_end > :range_start
  AND (:exclude_record_id IS NULL OR r.id <> :exclude_record_id)
ORDER BY r.planned_start, r.id;
