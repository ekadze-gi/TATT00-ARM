# Словарь данных АРМ тату-салона

Документ описывает схему базы данных версии 1: 10 пользовательских таблиц, представление `v_record_card`, явный индекс, ограничения целостности, функциональные зависимости и правила удаления. Источник — реализованная схема и сервисные проверки, а не проектные намерения.

## 1. Общие соглашения

| Соглашение | Реализация |
|---|---|
| СУБД | SQLite, файл `var/salon.db` по умолчанию. |
| Версия схемы | `PRAGMA user_version = 1`. |
| Первичные ключи | `INTEGER PRIMARY KEY`; у `record` — `INTEGER PRIMARY KEY AUTOINCREMENT`. |
| Деньги | `INTEGER` в копейках. Поля с суффиксом `_kopecks`. |
| Количества материалов | `INTEGER` в тысячных долях единицы. Поля с суффиксом `_thousandths`. |
| Дата и время | `TEXT` в локальном ISO-формате `YYYY-MM-DDTHH:MM:SS`, без часового пояса. |
| Логические значения | `INTEGER` со значением `0` или `1`, ограничение `CHECK`. |
| Внешние ключи | Включены на каждом соединении: `PRAGMA foreign_keys = ON`. Все связи — `ON DELETE RESTRICT`. |
| Транзакции записи | `BEGIN IMMEDIATE`, откат при любом исключении. |
| Регистр и ё | Поиск в интерфейсе регистронезависимый, буква «ё» приравнивается к «е». |

В схеме нет типов с плавающей точкой. Дробные деньги и количества не хранятся: рубли переводятся в копейки, единицы материала — в тысячные, округление выполняется по правилу half-up.

## 2. ER-модель

```mermaid
erDiagram
    CLIENT ||--o{ SKETCH : "имеет"
    CLIENT ||--o{ RECORD : "заказывает"
    MASTER ||--o{ RECORD : "выполняет"
    SERVICE ||--o{ RECORD : "оказывается"
    MASTER ||--o{ MASTER_SERVICE : "допущен"
    SERVICE ||--o{ MASTER_SERVICE : "допускает"
    RECORD ||--o{ PAYMENT : "оплачивается"
    RECORD ||--o{ MATERIAL_EXPENSE : "расходует"
    MATERIAL ||--o{ MATERIAL_EXPENSE : "списывается"
    RECORD ||--o{ RECORD_HISTORY : "фиксирует"

    CLIENT {
        integer id PK
        text last_name
        text first_name
        text middle_name
        text phone UK
        text comment
        text created_at
    }
    MASTER {
        integer id PK
        text last_name
        text first_name
        text middle_name
        text phone
        text specialization
        integer is_active
        text created_at
    }
    SERVICE {
        integer id PK
        text name UK
        integer price_kopecks
        integer duration_minutes
        text description
        integer is_active
        text created_at
    }
    SKETCH {
        integer id PK
        integer client_id FK
        text title
        text description
        text created_at
    }
    RECORD {
        integer id PK
        integer client_id FK
        integer master_id FK
        integer service_id FK
        text planned_start
        text planned_end
        text actual_start
        text actual_end
        text status
        integer price_kopecks
        integer duration_minutes
        text comment
        text created_at
        text updated_at
    }
    PAYMENT {
        integer id PK
        integer record_id FK
        text kind
        integer amount_kopecks
        text paid_at
        text comment
        text created_at
    }
    MATERIAL {
        integer id PK
        text name UK
        text unit
        integer stock_thousandths
        integer cost_per_unit_kopecks
        integer is_active
        text created_at
    }
    MATERIAL_EXPENSE {
        integer id PK
        integer record_id FK
        integer material_id FK
        integer quantity_thousandths
        integer unit_cost_kopecks
        integer total_cost_kopecks
        text created_at
    }
    MASTER_SERVICE {
        integer master_id PK
        integer service_id PK
    }
    RECORD_HISTORY {
        integer id PK
        integer record_id FK
        text from_status
        text to_status
        text changed_at
        text comment
    }
```

## 3. Таблицы

### 3.1. `client` — клиенты

| Поле | Тип | Ограничения | Назначение |
|---|---|---|---|
| `id` | INTEGER | PK | Идентификатор клиента. |
| `last_name` | TEXT | NOT NULL, CHECK `length(trim(last_name)) > 0` | Фамилия. |
| `first_name` | TEXT | NOT NULL, CHECK `length(trim(first_name)) > 0` | Имя. |
| `middle_name` | TEXT | NULL | Отчество; может отсутствовать. |
| `phone` | TEXT | NOT NULL, UNIQUE, CHECK `length(trim(phone)) >= 10` | Телефон в каноническом виде; уникален. |
| `comment` | TEXT | NULL | Произвольный комментарий. |
| `created_at` | TEXT | NOT NULL | Дата и время создания записи о клиенте. |

Сервис дополнительно нормализует телефон к виду `+7 (999) 123-45-67`; ограничение `CHECK` проверяет только минимальную длину, поэтому канонический формат обеспечивается прикладным слоем.

### 3.2. `master` — мастера

| Поле | Тип | Ограничения | Назначение |
|---|---|---|---|
| `id` | INTEGER | PK | Идентификатор мастера. |
| `last_name` | TEXT | NOT NULL, CHECK `length(trim(last_name)) > 0` | Фамилия. |
| `first_name` | TEXT | NOT NULL, CHECK `length(trim(first_name)) > 0` | Имя. |
| `middle_name` | TEXT | NULL | Отчество. |
| `phone` | TEXT | NULL | Телефон; необязателен, уникальность не требуется. |
| `specialization` | TEXT | NULL | Специализация (реализм, олдскул и т. п.). |
| `is_active` | INTEGER | NOT NULL, DEFAULT 1, CHECK `is_active IN (0, 1)` | Признак работы мастера. |
| `created_at` | TEXT | NOT NULL | Дата и время создания записи. |

Неактивный мастер не может быть назначен на новую запись: допуск проверяется по `master_service` и `is_active = 1`.

### 3.3. `service` — услуги

| Поле | Тип | Ограничения | Назначение |
|---|---|---|---|
| `id` | INTEGER | PK | Идентификатор услуги. |
| `name` | TEXT | NOT NULL, UNIQUE, CHECK `length(trim(name)) > 0` | Название услуги. |
| `price_kopecks` | INTEGER | NOT NULL, CHECK `price_kopecks > 0` | Базовая цена в копейках. |
| `duration_minutes` | INTEGER | NOT NULL, CHECK `duration_minutes > 0 AND duration_minutes <= 1440` | Длительность в минутах, от 1 до 1440. |
| `description` | TEXT | NULL | Описание услуги. |
| `is_active` | INTEGER | NOT NULL, DEFAULT 1, CHECK `is_active IN (0, 1)` | Доступность для новых записей. |
| `created_at` | TEXT | NOT NULL | Дата и время создания записи. |

### 3.4. `sketch` — эскизы

| Поле | Тип | Ограничения | Назначение |
|---|---|---|---|
| `id` | INTEGER | PK | Идентификатор эскиза. |
| `client_id` | INTEGER | NOT NULL, FK → `client.id`, ON DELETE RESTRICT | Владелец эскиза. |
| `title` | TEXT | NOT NULL, CHECK `length(trim(title)) > 0` | Название эскиза. |
| `description` | TEXT | NULL | Описание или референс. |
| `created_at` | TEXT | NOT NULL | Дата и время создания. |

У одного клиента может быть несколько эскизов; неуникальность названий не запрещена.

### 3.5. `record` — записи на процедуры

| Поле | Тип | Ограничения | Назначение |
|---|---|---|---|
| `id` | INTEGER | PK AUTOINCREMENT | Идентификатор записи. |
| `client_id` | INTEGER | NOT NULL, FK → `client.id`, RESTRICT | Клиент. |
| `master_id` | INTEGER | NOT NULL, FK → `master.id`, RESTRICT | Мастер. |
| `service_id` | INTEGER | NOT NULL, FK → `service.id`, RESTRICT | Услуга. |
| `planned_start` | TEXT | NOT NULL | Плановое начало, ISO. |
| `planned_end` | TEXT | NOT NULL | Плановое окончание, ISO. |
| `actual_start` | TEXT | NULL | Фактическое начало, ISO. |
| `actual_end` | TEXT | NULL | Фактическое окончание, ISO. |
| `status` | TEXT | NOT NULL, CHECK по шести статусам | Текущий статус. |
| `price_kopecks` | INTEGER | NOT NULL, CHECK `price_kopecks > 0` | Снимок цены на момент создания/смены услуги. |
| `duration_minutes` | INTEGER | NOT NULL, CHECK `duration_minutes > 0 AND duration_minutes <= 1440` | Снимок длительности. |
| `comment` | TEXT | NULL | Комментарий администратора. |
| `created_at` | TEXT | NOT NULL | Дата и время создания. |
| `updated_at` | TEXT | NOT NULL | Дата и время последнего изменения. |

Допустимые статусы: «Запланирована», «Подтверждена», «В работе», «Завершена», «Отменена», «Неявка».

Проверки уровня таблицы:

- `planned_end > planned_start`;
- `actual_start IS NULL OR actual_end IS NULL OR actual_end > actual_start`;
- для статусов «В работе» и «Завершена» обязателен `actual_start`;
- для статуса «Завершена» обязателен `actual_end`.

Ограничение уникальности на пару `(master_id, planned_start)` не задано. Пересечение интервалов контролируется прикладной проверкой в транзакции, а не декларативным ограничением.

### 3.6. `payment` — платежи и возвраты

| Поле | Тип | Ограничения | Назначение |
|---|---|---|---|
| `id` | INTEGER | PK | Идентификатор операции. |
| `record_id` | INTEGER | NOT NULL, FK → `record.id`, RESTRICT | Запись. |
| `kind` | TEXT | NOT NULL, CHECK `kind IN ('payment', 'refund')` | Вид операции. |
| `amount_kopecks` | INTEGER | NOT NULL, CHECK `amount_kopecks > 0` | Сумма в копейках; для возврата хранится положительная величина. |
| `paid_at` | TEXT | NOT NULL | Дата и время операции. |
| `comment` | TEXT | NULL | Комментарий. |
| `created_at` | TEXT | NOT NULL | Дата и время создания строки. |

Одна запись может иметь несколько платежей и возвратов. Итоговая оплата вычисляется как сумма `payment` минус сумма `refund`; отдельное поле «баланс» не хранится.

### 3.7. `material` — материалы

| Поле | Тип | Ограничения | Назначение |
|---|---|---|---|
| `id` | INTEGER | PK | Идентификатор материала. |
| `name` | TEXT | NOT NULL, UNIQUE, CHECK `length(trim(name)) > 0` | Название. |
| `unit` | TEXT | NOT NULL, CHECK `length(trim(unit)) > 0` | Единица измерения (мл, шт, м). |
| `stock_thousandths` | INTEGER | NOT NULL, DEFAULT 0, CHECK `stock_thousandths >= 0` | Остаток в тысячных единицы. |
| `cost_per_unit_kopecks` | INTEGER | NOT NULL, DEFAULT 0, CHECK `cost_per_unit_kopecks >= 0` | Цена за единицу в копейках. |
| `is_active` | INTEGER | NOT NULL, DEFAULT 1, CHECK `is_active IN (0, 1)` | Доступность для списания. |
| `created_at` | TEXT | NOT NULL | Дата и время создания. |

Остаток уменьшается только операцией завершения записи; отрицательный остаток запрещён и на уровне `CHECK`, и условным `UPDATE` в репозитории.

### 3.8. `material_expense` — расход материалов по записи

| Поле | Тип | Ограничения | Назначение |
|---|---|---|---|
| `id` | INTEGER | PK | Идентификатор расхода. |
| `record_id` | INTEGER | NOT NULL, FK → `record.id`, RESTRICT | Запись. |
| `material_id` | INTEGER | NOT NULL, FK → `material.id`, RESTRICT | Материал. |
| `quantity_thousandths` | INTEGER | NOT NULL, CHECK `quantity_thousandths > 0` | Количество в тысячных. |
| `unit_cost_kopecks` | INTEGER | NOT NULL, CHECK `unit_cost_kopecks >= 0` | Снимок цены материала на момент списания. |
| `total_cost_kopecks` | INTEGER | NOT NULL, CHECK `total_cost_kopecks >= 0` | Стоимость строки в копейках. |
| `created_at` | TEXT | NOT NULL | Дата и время списания. |

Дополнительно: `UNIQUE (record_id, material_id)` — один материал указывается в завершении записи не более одного раза.

### 3.9. `master_service` — допуски мастеров к услугам

| Поле | Тип | Ограничения | Назначение |
|---|---|---|---|
| `master_id` | INTEGER | NOT NULL, FK → `master.id`, RESTRICT, PK (составной) | Мастер. |
| `service_id` | INTEGER | NOT NULL, FK → `service.id`, RESTRICT, PK (составной) | Услуга. |

Таблица не имеет неключевых атрибутов. Пара `(master_id, service_id)` уникальна по первичному ключу; повторный допуск отклоняется.

### 3.10. `record_history` — история статусов

| Поле | Тип | Ограничения | Назначение |
|---|---|---|---|
| `id` | INTEGER | PK | Идентификатор изменения. |
| `record_id` | INTEGER | NOT NULL, FK → `record.id`, RESTRICT | Запись. |
| `from_status` | TEXT | NULL, CHECK по шести статусам или NULL | Прежний статус. |
| `to_status` | TEXT | NOT NULL, CHECK по шести статусам | Новый статус. |
| `changed_at` | TEXT | NOT NULL | Дата и время перехода. |
| `comment` | TEXT | NULL | Комментарий к переходу. |

Дополнительно: `CHECK (from_status IS NULL OR from_status <> to_status)` — переход в тот же статус не фиксируется. Схема допускает `from_status = NULL`; прикладные переходы записывают фактический прежний статус, а демо-данные начинаются с перехода «Запланирована» → следующий статус.

## 4. Представление `v_record_card`

Представление объединяет `record`, `client`, `master`, `service` и агрегат платежей. Оно используется карточкой записи (SQL-03), списком записей (SQL-01), реестром клиентов (SQL-02) и отчётами Р-2/Р-3 (SQL-06…SQL-08).

| Колонка | Формула / смысл |
|---|---|
| `record_id`, `id` | Идентификатор записи; два равных псевдонима для совместимости. |
| `client_id` | Идентификатор клиента. |
| `client_name` | `first_name || ' ' || last_name` — «Имя Фамилия». |
| `client_full_name`, `client_fio` | `last_name || ' ' || first_name || ' ' || middle_name` — «Фамилия Имя Отчество». |
| `client_phone` | Телефон клиента. |
| `master_id` | Идентификатор мастера. |
| `master_name`, `master_fio` | ФИО мастера полностью. |
| `master_short_name` | Фамилия мастера. |
| `service_id`, `service_name` | Услуга. |
| `status` | Текущий статус записи. |
| `planned_start`, `planned_end` | Плановый интервал. |
| `actual_start`, `actual_end` | Фактический интервал. |
| `price_kopecks`, `duration_minutes` | Снимок цены и длительности записи. |
| `comment`, `created_at`, `updated_at` | Служебные и пояснительные поля. |
| `payments_kopecks` | Сумма всех `payment`. |
| `refund_kopecks` | Сумма всех `refund`. |
| `paid_kopecks` | `payments_kopecks - refund_kopecks`. |
| `net_paid_kopecks` | То же, что `paid_kopecks`; псевдоним. |
| `remaining_kopecks` | Для «Отменена» и «Неявка» — `0`; иначе `MAX(price - paid, 0)`. |
| `debt_kopecks` | Только для «Завершена»: `MAX(price - paid, 0)`; иначе `0`. |
| `overpaid_kopecks` | Только для «Завершена»: `MAX(paid - price, 0)`; иначе `0`. |

Ключевое правило: остаток к оплате для отменённой и неявившейся записи всегда равен нулю, даже если платежи превышают стоимость. Долг и переплата рассчитываются только для завершённой записи.

## 5. Индекс

Создан один явный индекс:

```sql
CREATE INDEX idx_record_master_planned_start
    ON record (master_id, planned_start);
```

Он обслуживает проверку пересечений SQL-05, которая обращается к записям мастера по плановому началу. В SQL-05 индекс указан явно через `INDEXED BY`. Уникальные ограничения и первичные ключи создают собственные автоматические индексы SQLite, но в составе схемы явно объявлен только один.

## 6. Функциональные зависимости и нормализация

### 6.1. Зависимости

| Таблица | Функциональные зависимости |
|---|---|
| `client` | `id → все атрибуты`; `phone → все атрибуты` (телефон — второй ключ-кандидат). |
| `master` | `id → все атрибуты`. |
| `service` | `id → все атрибуты`; `name → все атрибуты` (название — второй ключ-кандидат). |
| `sketch` | `id → все атрибуты`; `client_id` не определяет остальные атрибуты. |
| `record` | `id → все атрибуты`. `service_id` не определяет `price_kopecks` и `duration_minutes`, поскольку это снимок на момент записи. |
| `payment` | `id → все атрибуты`; `record_id` не определяет сумму или вид операции. |
| `material` | `id → все атрибуты`; `name → все атрибуты` (название — второй ключ-кандидат). |
| `material_expense` | `id → все атрибуты`; `(record_id, material_id) → все атрибуты` по ограничению UNIQUE. |
| `master_service` | Неключевых атрибутов нет; `(master_id, service_id)` — первичный ключ. |
| `record_history` | `id → все атрибуты`; `record_id` не определяет статус или момент перехода. |

### 6.2. Нормальные формы

- **1НФ.** Все значения атомарны, повторяющихся групп нет. Множественные платежи, расходы материалов и переходы статусов вынесены в отдельные таблицы.
- **2НФ.** Таблицы с однополевым первичным ключом не имеют частичных зависимостей. В `master_service` все атрибуты входят в составной ключ. В `material_expense` первичный ключ — `id`, поэтому неключевые поля зависят от него целиком; пара `(record_id, material_id)` дополнительно уникальна.
- **3НФ.** Неключевые атрибуты не определяют друг друга. Справочные названия, телефоны и специализации хранятся только в своих таблицах; в записи и расходе материала остаются внешние ключи.

Осознанные исключения из строгой 3НФ:

1. `record.price_kopecks` и `record.duration_minutes` — снимок параметров услуги на момент создания или смены услуги. Значение не выводится из текущей `service`, иначе изменение прайса искажало бы историю и отчёты.
2. `material_expense.unit_cost_kopecks` и `total_cost_kopecks` — снимок цены и вычисленная стоимость на момент списания. Стоимость можно было бы вычислять из количества и цены, но хранение фиксирует фактическую себестоимость и защищает от изменения справочника материалов.

Обе денормализации контролируемые: снимки не пересчитываются при изменении справочников, расход материала после создания не изменяется, а запись при смене услуги получает новый снимок цены и длительности.

## 7. Правила удаления

На уровне базы все внешние ключи используют `ON DELETE RESTRICT`: удаление родителя с дочерними строками отклоняется. Прикладной слой добавляет понятные проверки и сообщения.

| Объект | Что проверяется перед удалением | Результат при связях |
|---|---|---|
| Клиент | Записи клиента, эскизы клиента. | Отказ с перечнем видов и количества связей. |
| Мастер | Записи мастера, допуски `master_service`. | Отказ с перечнем связей. |
| Услуга | Записи услуги, допуски `master_service`. | Отказ с перечнем связей. |
| Материал | Расходы `material_expense`. | Отказ с количеством расходов. |
| Запись | Статус, платежи, расходы материалов, история. | Удаление только «Запланированной» записи без платежей, расходов и истории; иначе отказ. |

Запись удаляется только артефактом SQL-12, который повторно проверяет все условия в одном `DELETE`. Эскизы, платежи и история статусов отдельными операциями АРМ не удаляются: для них нет сервисных команд удаления.

`init_db.py --force` не является удалением строк: он собирает новую базу во временном файле и заменяет целевой файл только после успешной проверки схемы. Это способ заменить существующую базу пустой; автоматической очистки данных приложение не выполняет.

## 8. Демо-данные

| Показатель | Значение |
|---|---:|
| Клиенты | 25 |
| Мастера | 5 (4 активных, 1 неактивный) |
| Услуги | 7 (6 активных, 1 неактивная) |
| Материалы | 7 |
| Эскизы | 4 |
| Записи | 56 |
| История статусов | 104 |
| Расходы материалов | 20 |

Распределение записей: «Завершена» — 26, «Отменена» — 8, «Неявка» — 4, «Запланирована» — 10, «Подтверждена» — 6, «В работе» — 2. Контрольная строка — «Пётр Щукин — Тату-реализм — Ёлкин».

Демо-набор содержит частичные оплаты и долги, отмены с возвратами, неявки, просроченные записи, запись в 23:59 и записи с переходом через полночь, клиентов без записей и завершённые записи без расходов материалов.
