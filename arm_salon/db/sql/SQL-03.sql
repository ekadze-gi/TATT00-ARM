-- SQL-03
-- Категория: карточка записи.
-- Назначение: полная карточка записи из 5 таблиц.
-- Параметры: :record_id — идентификатор записи.
-- Результат: одна строка v_record_card (клиент, мастер, услуга, деньги).
-- Таблицы: record, client, master, service, payment (через VIEW v_record_card).
-- Применение: RecordService.get_card, диалог карточки (срез 3).
SELECT *
FROM v_record_card
WHERE record_id = :record_id;
