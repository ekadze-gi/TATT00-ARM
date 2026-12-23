-- SQL-08
-- Категория: отчёт Р-3 (долги, неявки, просроченные записи).
-- Назначение: проблемные записи с целыми днями и итогами по типам.
-- Параметры: нет (текущая локальная дата/время берётся SQLite).
-- Результат: строки с issue_type ('Долг' | 'Неявка' | 'Просрочена'),
--            days (целое), debt_kopecks, количество и Σ долг по типу и всего.
-- Таблицы: VIEW v_record_card.
-- Применение: ReportService.issues, экран отчёта (срез 3).
WITH issues AS (
    SELECT
        'Долг' AS issue_type,
        record_id,
        client_name,
        master_name,
        service_name,
        planned_start,
        CAST(
            julianday(date('now', 'localtime')) - julianday(date(planned_start))
            AS INTEGER
        ) AS days,
        debt_kopecks
    FROM v_record_card
    WHERE status = 'Завершена'
      AND debt_kopecks > 0

    UNION ALL

    SELECT
        'Неявка' AS issue_type,
        record_id,
        client_name,
        master_name,
        service_name,
        planned_start,
        CAST(
            julianday(date('now', 'localtime')) - julianday(date(planned_start))
            AS INTEGER
        ) AS days,
        0 AS debt_kopecks
    FROM v_record_card
    WHERE status = 'Неявка'

    UNION ALL

    SELECT
        'Просрочена' AS issue_type,
        record_id,
        client_name,
        master_name,
        service_name,
        planned_start,
        CAST(
            julianday(date('now', 'localtime')) - julianday(date(planned_start))
            AS INTEGER
        ) AS days,
        0 AS debt_kopecks
    FROM v_record_card
    WHERE status IN ('Запланирована', 'Подтверждена')
      AND planned_start < strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime')
)
SELECT
    issue_type,
    record_id,
    client_name,
    master_name,
    service_name,
    planned_start,
    days,
    debt_kopecks,
    COUNT(*) OVER (PARTITION BY issue_type) AS type_count,
    SUM(debt_kopecks) OVER (PARTITION BY issue_type) AS type_debt_kopecks,
    COUNT(*) OVER () AS total_count,
    SUM(debt_kopecks) OVER () AS total_debt_kopecks
FROM issues
ORDER BY
    CASE issue_type
        WHEN 'Долг' THEN 1
        WHEN 'Неявка' THEN 2
        ELSE 3
    END,
    planned_start,
    record_id;
