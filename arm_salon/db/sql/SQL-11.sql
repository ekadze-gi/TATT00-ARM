-- SQL-11
-- Категория: смена статуса записи.
-- Назначение: UPDATE статуса с ожидаемым текущим статусом (защита от гонок).
-- Параметры:
--   :record_id       — запись;
--   :expected_status — статус, который должен быть в БД;
--   :to_status       — новый статус;
--   :actual_start    — факт начала или NULL (не менять);
--   :actual_end      — факт окончания или NULL (не менять);
--   :now             — метка изменения.
-- Результат: id и новый статус; 0 строк — состояние устарело.
-- Таблицы: record.
-- Применение: RecordService (подтверждение, начало, завершение, отмена, неявка).
UPDATE record
SET
    status = :to_status,
    actual_start = COALESCE(:actual_start, actual_start),
    actual_end = COALESCE(:actual_end, actual_end),
    updated_at = :now
WHERE id = :record_id
  AND status = :expected_status
RETURNING id, status;
