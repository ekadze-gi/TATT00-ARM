-- SQL-01
-- Категория: R-1, список/поиск записей.
-- Назначение: список записей с поиском, фильтрами, сортировкой и итогами.
-- Параметры:
--   :search      — подстрока поиска по ФИО/телефону/мастеру/услуге/комментарию
--                  (уже экранированная, с %...%), NULL — без поиска;
--   :status      — точный статус записи, NULL — все;
--   :master_id   — фильтр по мастеру, NULL — все;
--   :date_from   — начало периода (включительно, ISO), NULL — без ограничения;
--   :date_to     — конец периода (исключительно, ISO), NULL — без ограничения;
--   :only_debt   — 1: только завершённые с долгом, 0: все;
--   :limit       — максимум строк, NULL — без ограничения.
-- Сортировка: подставляется только из белого списка (см. sql_loader).
-- Результат: строки карточек + оконные итоги по отфильтрованному набору.
-- Таблицы: VIEW v_record_card (record, client, master, service, payment).
-- Применение: RecordService.list_records, экран списка записей (срез 3).
SELECT
    record_id,
    client_id,
    client_name,
    client_full_name,
    client_phone,
    master_id,
    master_name,
    master_short_name,
    service_id,
    service_name,
    status,
    planned_start,
    planned_end,
    actual_start,
    actual_end,
    price_kopecks,
    duration_minutes,
    payments_kopecks,
    refund_kopecks,
    paid_kopecks,
    net_paid_kopecks,
    remaining_kopecks,
    debt_kopecks,
    overpaid_kopecks,
    comment,
    created_at,
    updated_at,
    COUNT(*) OVER () AS total_count,
    COALESCE(SUM(price_kopecks) OVER (), 0) AS total_price_kopecks,
    COALESCE(SUM(net_paid_kopecks) OVER (), 0) AS total_paid_kopecks,
    COALESCE(SUM(debt_kopecks) OVER (), 0) AS total_debt_kopecks
FROM v_record_card
WHERE (:status IS NULL OR status = :status)
  AND (:master_id IS NULL OR master_id = :master_id)
  AND (:date_from IS NULL OR planned_start >= :date_from)
  AND (:date_to IS NULL OR planned_start < :date_to)
  AND (:only_debt = 0 OR debt_kopecks > 0)
  AND (
        :search IS NULL
        OR client_name LIKE :search ESCAPE '\'
        OR client_full_name LIKE :search ESCAPE '\'
        OR client_phone LIKE :search ESCAPE '\'
        OR master_name LIKE :search ESCAPE '\'
        OR service_name LIKE :search ESCAPE '\'
        OR COALESCE(comment, '') LIKE :search ESCAPE '\'
      )
-- {{order_by}}
LIMIT COALESCE(:limit, -1);
