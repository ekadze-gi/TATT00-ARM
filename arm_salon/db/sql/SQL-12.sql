-- SQL-12
-- Категория: удаление чистой плановой записи.
-- Назначение: удалить только запись в статусе «Запланирована» без платежей,
--              расходов материалов и истории.
-- Параметры: :record_id — запись.
-- Результат: id удалённой записи; 0 строк — запись не подходит.
-- Таблицы: record, payment, material_expense, record_history (NOT EXISTS).
-- Применение: RecordService.delete, диалог подтверждения (срез 3).
DELETE FROM record
WHERE id = :record_id
  AND status = 'Запланирована'
  AND NOT EXISTS (
      SELECT 1 FROM payment AS p WHERE p.record_id = record.id
  )
  AND NOT EXISTS (
      SELECT 1 FROM material_expense AS me WHERE me.record_id = record.id
  )
  AND NOT EXISTS (
      SELECT 1 FROM record_history AS h WHERE h.record_id = record.id
  )
RETURNING id;
