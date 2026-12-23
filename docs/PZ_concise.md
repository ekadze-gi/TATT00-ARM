# ПОЯСНИТЕЛЬНАЯ ЗАПИСКА

БРЕСТСКИЙ ГОСУДАРСТВЕННЫЙ ТЕХНИЧЕСКИЙ УНИВЕРСИТЕТ

Кафедра «Интеллектуальные информационные технологии»

КУРСОВАЯ РАБОТА

Тема: «Автоматизированное рабочее место администратора тату-салона»

Выполнила: студентка группы [группа]

[ФИО автора]

Руководитель: [ФИО руководителя]

Брест, 2026

## СОДЕРЖАНИЕ

Введение

1. Анализ предметной области
2. Проектирование базы данных
3. Реализация базы данных
4. Разработка приложения
5. Запросы и отчёты
6. Тестирование

Заключение

Список использованных источников

Приложение А. Схема базы данных

Приложение Б. SQL-скрипты

Приложение В. Протоколы и тест-кейсы

Приложение Г. Инструкция пользователя

## ВВЕДЕНИЕ

Тату-салон — небольшое предприятие, где администратор одновременно ведёт расписание, картотеку клиентов, прайс-лист, учёт материалов и денежные расчёты. Ручное согласование процессов приводит к двойным записям, потерянным предоплатам, ошибкам себестоимости и спорам без истории изменений. Автоматизация сводит операции в единую среду: связанные данные хранятся в нормализованной базе, допустимость действий проверяется до записи, отчёты строятся по фактическим данным.

**Цель работы** — разработать автоматизированное рабочее место администратора тату-салона на локальной базе данных. Задачи: анализ предметной области и бизнес-правил; проектирование реляционной базы с ограничениями целостности; реализация схемы, представления и индекса; разработка слоёв доступа к данным и сервисных сценариев; реализация интерфейса из семи разделов; реализация отчётов Р-1…Р-3 и экспорта CSV; подготовка демо-данных и тестов.

**Объект исследования** — процессы учёта записей, клиентов, мастеров, услуг, материалов и платежей. **Предмет исследования** — методы и средства проектирования автоматизированного рабочего места на локальной реляционной базе данных. **Методы:** анализ предметной области, реляционное моделирование, нормализация, параметризованные SQL-запросы, транзакционное программирование, автоматическое тестирование.

Работа состоит из введения, шести разделов, заключения, списка источников и четырёх приложений: схемы, SQL-скриптов, протоколов и инструкции пользователя.

## 1. АНАЛИЗ ПРЕДМЕТНОЙ ОБЛАСТИ

### 1.1. Процессы и данные

Клиент обращается за услугой; администратор подбирает мастера, согласует время, фиксирует стоимость и принимает предоплату. Мастер выполняет работу, администратор отмечает фактическое начало и окончание, списывает материалы и принимает остаток оплаты. При отказе или неявке запись переводится в конечное состояние, оплата при необходимости возвращается.

Данные процессов: клиенты, мастера, услуги, материалы, эскизы, записи, платежи и возвраты, расходы, история статусов. Цена и длительность услуги могут меняться, поэтому запись хранит снимок на момент создания или смены услуги, а стоимость материала фиксируется при списании.

### 1.2. Бизнес-правила

- **Статусы.** «Запланирована» → «Подтверждена» → «В работе» → «Завершена»; ответвления «Запланирована» → «Отменена», «Подтверждена» → «Отменена», «Подтверждена» → «Неявка». «Завершена», «Отменена», «Неявка» — конечные.
- **Допуск мастера.** Мастер выполняет только услуги, к которым допущен; неактивный мастер не назначается на новые записи.
- **Непересечение.** Интервалы записей одного мастера не пересекаются. Проверка идёт для полуинтервала `[начало, окончание)`: стык «окончание равно началу» допустим.
- **Планирование.** Нельзя создать или перенести запись в прошлое.
- **Оплата.** Платёж допускается в статусах «Запланирована», «Подтверждена», «В работе», «Завершена» при наличии остатка; сумма не превышает остаток.
- **Возврат.** Только по отменённой записи и не больше фактически оплаченной суммы.
- **Отмена с оплатой.** Требует явного подтверждения возврата.
- **Завершение.** Только из «В работе», при фактическом начале и окончании позже начала; списание материалов и смена статуса атомарны.
- **Остаток.** Для «Отменена» и «Неявка» остаток равен нулю; долг начисляется только по «Завершена».
- **Удаление.** Только «Запланированная» запись без платежей, расходов материалов и истории.

Правила исключают двойную запись, назначение недопущенного мастера, частичное списание, возврат сверх оплаты и удаление записи с движениями.

### 1.3. Требования

Требования охватывают справочники (клиенты, мастера, услуги, материалы, эскизы; поиск, активность, допуски), записи (создание, редактирование, список, карточка, фильтры, сортировка, итоги), статусы и историю, расписание (допуск, прошлое, пересечения), платежи и возвраты с лимитами, материалы (списание, остаток, себестоимость), отчёты Р-1…Р-3, экспорт CSV и надёжность (проверка готовности, понятные ошибки, отсутствие автоочистки).

Нефункциональные требования: локальная работа без сети; единственная внешняя зависимость — PyQt6; хранение денег без потерь точности; предсказуемые ошибки ввода; сохранение исторических цен; восстановление демо-состояния явными командами; отсутствие сетевых публикаций.

### 1.4. Выбор локальной базы

Для одного администратора не нужна клиент-серверная СУБД. SQLite хранит базу в одном файле, поддерживает транзакции, внешние ключи и `CHECK`, не требует отдельного сервера и входит в стандартную библиотеку Python. Ограничения SQLite несущественны для одного пользователя. Приложение не создаёт и не очищает базу автоматически: операции с файлом выполняются явными командами.

## 2. ПРОЕКТИРОВАНИЕ БАЗЫ ДАННЫХ

### 2.1. Инфологическая модель

Модель строится вокруг записи (`record`), которая связывает клиента, мастера и услугу, хранит плановое и фактическое время, статус, снимок цены и длительности. Вокруг неё группируются платежи, расходы материалов и история. Справочники самостоятельны; связь «мастер — услуга» реализована таблицей допусков; эскизы привязаны к клиенту.

```mermaid
erDiagram
    CLIENT ||--o{ SKETCH : "владеет"
    CLIENT ||--o{ RECORD : "заказывает"
    MASTER ||--o{ RECORD : "выполняет"
    SERVICE ||--o{ RECORD : "оказывается"
    MASTER ||--o{ MASTER_SERVICE : "допущен"
    SERVICE ||--o{ MASTER_SERVICE : "допускает"
    RECORD ||--o{ PAYMENT : "оплачивается"
    RECORD ||--o{ MATERIAL_EXPENSE : "расходует"
    MATERIAL ||--o{ MATERIAL_EXPENSE : "списывается"
    RECORD ||--o{ RECORD_HISTORY : "изменяется"
```

Рисунок 1 — ER-модель базы данных.

### 2.2. Словарь данных

| Таблица | Назначение | Ключи и функциональные зависимости | Основные ограничения |
|---|---|---|---|
| `client` | Клиенты | `id → все`; `phone → все` | `phone` NOT NULL UNIQUE, длина ≥ 10; фамилия и имя непустые |
| `master` | Мастера | `id → все` | `is_active` 0/1; телефон необязателен |
| `service` | Услуги | `id → все`; `name → все` | `name` UNIQUE; цена > 0; длительность 1…1440 |
| `sketch` | Эскизы | `id → все` | FK `client_id`; название непустое |
| `record` | Записи | `id → все` | три FK; статус из шести; цена > 0; длительность 1…1440; проверки времён |
| `payment` | Платежи и возвраты | `id → все` | FK `record_id`; `kind` payment/refund; сумма > 0 |
| `material` | Материалы | `id → все`; `name → все` | `name` UNIQUE; остаток и цена ≥ 0; `is_active` 0/1 |
| `material_expense` | Расход материалов | `id → все`; `(record_id, material_id) → все` | два FK; количество > 0; цена и стоимость ≥ 0; UNIQUE пары |
| `master_service` | Допуски | неключевых атрибутов нет | составной PK `(master_id, service_id)`; два FK |
| `record_history` | История статусов | `id → все` | FK `record_id`; `from_status` NULL или статус; `to_status` статус; `from_status ≠ to_status` |

Полная схема с типами и `CHECK` — в приложении А.

### 2.3. Нормализация

Схема приведена к третьей нормальной форме: справочные названия и контакты не дублируются, вместо них внешние ключи; множественные платежи, расходы и переходы вынесены в отдельные таблицы.

Контролируемые исключения: `record.price_kopecks` и `record.duration_minutes` — снимок параметров услуги на момент создания или смены услуги; `material_expense.unit_cost_kopecks` и `total_cost_kopecks` — снимок цены и вычисленная стоимость на момент списания. Эти поля фиксируют историческое состояние и не пересчитываются при изменении прайса; стоимость строки расхода хранится для аудита и точного воспроизведения себестоимости.

### 2.4. Типы данных

Идентификаторы — `INTEGER` первичные ключи; деньги — `INTEGER` копейки с округлением half-up; количества — `INTEGER` тысячные; даты — `TEXT` в локальном ISO-формате `YYYY-MM-DDTHH:MM:SS`; логические признаки — `INTEGER` 0/1 с `CHECK`; текстовые поля — `TEXT`, обязательные проверяются после `trim`. Дробные типы не используются, чтобы не накапливать ошибки при суммировании платежей и расчёте себестоимости.

### 2.5. Ограничения целостности

Декларативные ограничения: `NOT NULL`; `UNIQUE` для телефона клиента, названия услуги, названия материала и пары «запись — материал»; `CHECK` для цены, длительности, остатка, количества, статусов и вида платежа; `CHECK (planned_end > planned_start)`; согласованность фактических времён и статусов; внешние ключи `ON DELETE RESTRICT`.

Прикладные правила: допуск и активность мастера; отсутствие пересечений; запрет прошлого времени; допустимость перехода; лимиты платежа и возврата; подтверждение возврата; атомарное списание материалов; удаление только чистой плановой записи.

## 3. РЕАЛИЗАЦИЯ БАЗЫ ДАННЫХ

### 3.1. Схема и версия

Схема объявляет `PRAGMA foreign_keys = ON` и `PRAGMA user_version = 1`; версия проверяется при открытии. Новая схема собирается во временном файле, проверяется наличие десяти таблиц, представления и индекса, затем заменяет целевой файл; ошибка не оставляет частично созданную базу.

### 3.2. Ограничения записей

Статус ограничен шестью значениями. Проверки требуют `planned_end > planned_start`; если заданы оба фактических времени, `actual_end > actual_start`; для «В работе» и «Завершена» обязателен `actual_start`; для «Завершена» обязателен `actual_end`. Телефон клиента, название услуги, название материала и пара «запись — материал» уникальны. Все внешние ключи используют `ON DELETE RESTRICT`.

### 3.3. Представление карточки

`v_record_card` объединяет запись, клиента, мастера, услугу и агрегат платежей. Расчётные поля:

- `paid_kopecks = payments_kopecks − refund_kopecks`;
- `remaining_kopecks = 0` для «Отменена» и «Неявка», иначе `MAX(price_kopecks − paid_kopecks, 0)`;
- `debt_kopecks = MAX(price_kopecks − paid_kopecks, 0)` только для «Завершена», иначе `0`;
- `overpaid_kopecks = MAX(paid_kopecks − price_kopecks, 0)` только для «Завершена», иначе `0`.

`client_name` — «Имя Фамилия», `client_full_name` — «Фамилия Имя Отчество»; список записей и отчёты используют полное ФИО.

### 3.4. Индекс и проверка пересечений

Индекс `idx_record_master_planned_start` создан по `record (master_id, planned_start)`. SQL-05 выбирает активные записи мастера, у которых `planned_start < range_end` и `planned_end > range_start`; это пересечение полуинтервалов, стык не считается пересечением. В запросе индекс указан через `INDEXED BY`.

Финальный прогон test-runner (A29) зафиксировал точную строку плана SQL-05:

```text
SEARCH r USING INDEX idx_record_master_planned_start (master_id=? AND planned_start<?)
```

### 3.5. Транзакции

Записывающие операции выполняются в `BEGIN IMMEDIATE`: блокировка берётся сразу, поэтому проверка пересечений и вставка не имеют окна гонки; при исключении выполняется `ROLLBACK`. Смена статуса использует условный `UPDATE` с ожидаемым текущим статусом; если запись уже изменилась, обновляется ноль строк и сервис сообщает об устаревшем состоянии. Завершение с материалами в одной транзакции проверяет остаток, уменьшает его, вставляет расходы, меняет статус и пишет историю; нехватка материала откатывает всё.

### 3.6. Демонстрационные данные и восстановление

Демо-набор: 25 клиентов, 5 мастеров, 7 услуг, 7 материалов, 4 эскиза, 56 записей, 104 строки истории, 20 расходов. Статусы: «Завершена» — 26, «Отменена» — 8, «Неявка» — 4, «Запланирована» — 10, «Подтверждена» — 6, «В работе» — 2. Контрольная строка — «Пётр Щукин — Тату-реализм — Ёлкин».

Автоматические резервные копии не создаются. Восстановление демо-состояния — явное пересоздание схемы с `--force` и однократное наполнение; пересоздание собирает базу во временном файле и заменяет целевой после проверки. Автоочистка запрещена: запуск только проверяет готовность, при ошибке главное окно не открывается и предлагает повторить или выйти.

## 4. РАЗРАБОТКА ПРИЛОЖЕНИЯ

### 4.1. Архитектура

Слои направлены сверху вниз: интерфейс → сервисы → репозитории → база. Доменный слой не зависит от SQL и Qt и содержит статусы, переходы, денежные расчёты, форматы дат и коды ошибок. Интерфейс не содержит SQL; сервисы управляют транзакциями; репозитории загружают SQL-артефакты и преобразуют строки в неизменяемые модели.

```mermaid
flowchart TB
    UI["Слой интерфейса<br/>главное окно, страницы, диалоги, модели таблиц"]
    SVC["Слой сервисов<br/>сценарии записей, каталога, отчётов, экспорта"]
    REPO["Слой репозиториев<br/>SQL-артефакты и операции над строками"]
    DB[("SQLite<br/>схема v1, VIEW, индекс")]
    DOM["Доменный слой<br/>статусы, правила, деньги, даты, ошибки"]

    UI --> SVC
    UI --> DOM
    SVC --> REPO
    SVC --> DOM
    REPO --> DB
```

Рисунок 2 — Архитектура приложения.

### 4.2. Пользовательские сценарии

Администратор ведёт клиентов, мастеров и допуски, услуги, материалы и эскизы; создаёт и редактирует записи; подтверждает, начинает, завершает, отменяет записи и отмечает неявку; принимает платежи и оформляет возвраты; формирует отчёты и выгружает CSV.

```mermaid
flowchart LR
    A["Администратор"]
    A --> U1["Вести клиентов"]
    A --> U2["Вести мастеров и допуски"]
    A --> U3["Вести услуги"]
    A --> U4["Вести материалы"]
    A --> U5["Вести эскизы"]
    A --> U6["Создать и открыть запись"]
    A --> U7["Подтвердить, начать, завершить"]
    A --> U8["Отменить или отметить неявку"]
    A --> U9["Принять платёж, оформить возврат"]
    A --> U10["Сформировать отчёт"]
    A --> U11["Экспортировать CSV"]
```

Рисунок 3 — Use-case-диаграмма администратора.

### 4.3. Разделы интерфейса

| Раздел | Содержание |
|---|---|
| Записи | Список с поиском, фильтрами, периодом, сортировкой, итогами; карточка |
| Клиенты | Картотека с поиском, числом записей и долгом; CRUD без связей |
| Мастера | Активность, специализация, допуски к услугам |
| Услуги | Прайс-лист: цена, длительность, активность |
| Материалы | Остаток, цена, активность, единица измерения |
| Эскизы | Выбор клиента, список, создание |
| Отчёты | Р-1, Р-2, Р-3, параметры, таблица, итоги, CSV |

Список записей: восемь колонок (дата, клиент, мастер, услуга, статус, стоимость, оплачено, остаток); поиск по ФИО, телефону и мастеру; фильтры по статусу, мастеру, услуге и периоду (день включается целиком); сортировка по дате, клиенту, стоимости; итоги по видимым строкам. Карточка содержит блоки клиента, мастера, услуги, времени, оплаты, таблицы платежей, материалов и истории; кнопки зависят от статуса.

### 4.4. Жизненный цикл записи

Переход проверяется доменным правилом и условным обновлением в базе; вторая проверка защищает от устаревшей карточки. Каждый переход пишет историю: момент, прежний статус, новый статус, комментарий.

```mermaid
stateDiagram-v2
    state "Запланирована" as Planned
    state "Подтверждена" as Confirmed
    state "В работе" as InWork
    state "Завершена" as Completed
    state "Отменена" as Cancelled
    state "Неявка" as NoShow

    [*] --> Planned : создать запись
    Planned --> Confirmed : подтвердить
    Planned --> Cancelled : отменить
    Confirmed --> InWork : начать
    Confirmed --> Cancelled : отменить
    Confirmed --> NoShow : отметить неявку
    InWork --> Completed : завершить
    Completed --> [*]
    Cancelled --> [*]
    NoShow --> [*]
```

Рисунок 4 — Объект-действие: жизненный цикл записи.

### 4.5. Планирование и допуск мастера

После выбора услуги список мастеров ограничивается активными мастерами с допуском. Плановое окончание — начало плюс длительность услуги; по умолчанию начало округляется до ближайшей четверти часа. Проверяются существование клиента, мастера и услуги; активность и допуск; отсутствие прошлого времени; отсутствие пересечения с активными записями мастера. При редактировании запись исключается из поиска пересечений; при смене услуги берутся новые цена и длительность, при сохранении той же — прежние.

### 4.6. Платежи и возвраты

Деньги хранятся в копейках; ввод в рублях переводится в копейки с округлением half-up. Формат отображения — «1 234,56 ₽».

| Операция | Допустимые статусы | Ограничение |
|---|---|---|
| Платёж | Запланирована, Подтверждена, В работе, Завершена | Сумма > 0 и не больше остатка |
| Возврат | Отменена | Сумма > 0 и не больше оплаченной суммы |
| Отмена с оплатой | Запланирована, Подтверждена | Требуется подтверждение возврата |

Остаток — `MAX(стоимость − оплачено, 0)`; для «Отменена» и «Неявка» он равен нулю. Долг равен остатку только для «Завершена»; переплата — превышение оплаты над стоимостью для «Завершена». Формулы вынесены в представление. При отмене с оплатой создаётся возврат на всю оплаченную сумму; частичный возврат доступен только для отменённой записи; платёж после отмены или неявки запрещён.

### 4.7. Завершение с материалами

Завершение доступно только из «В работе». Администратор указывает фактическое окончание и при необходимости добавляет материал, количество и стоимость; стоимость строки считается по цене на момент списания. В одной транзакции проверяются статус, фактическое начало, окончание позже начала и отсутствие повторного материала; остаток уменьшается условным обновлением; вставляется расход; статус меняется на «Завершена»; пишется история. При нехватке остатка всё откатывается, запись остаётся «В работе»; завершение без материалов разрешено.

### 4.8. Удаление и защита связей

Удаление записи разрешено только в «Запланирована» и только без платежей, расходов и истории; сервис получает количество связанных строк, затем выполняет `DELETE` с повторной проверкой. Справочники защищены аналогично: клиент с записями или эскизами, мастер с записями или допусками, услуга с записями или допусками, материал с расходами не удаляются. На уровне базы действует `ON DELETE RESTRICT`, каскадное удаление не используется.

### 4.9. Ошибки и устойчивость

Ошибки имеют стабильные коды и русские сообщения; интерфейс не показывает машинные коды, трассировки и внутренние пути.

| Код | Ситуация | Сообщение |
|---|---|---|
| `MASTER_NOT_ALLOWED` | Мастер не допущен | «Мастер не допущен к выбранной услуге.» |
| `TIME_OVERLAP` | Пересечение | «Время пересекается с другой записью мастера.» |
| `PLANNED_IN_PAST` | План в прошлом | «Нельзя планировать запись в прошлом.» |
| `INVALID_TRANSITION` | Недопустимый переход | «Это действие недопустимо для текущего статуса записи.» |
| `STALE_STATE` | Устаревший статус | «Статус записи уже изменился. Обновите данные и повторите действие.» |
| `REFUND_REQUIRED` | Отмена с оплатой | «Для отмены записи с оплатой нужно подтвердить возврат.» |
| `PAYMENT_LIMIT` | Превышение суммы | «Сумма превышает остаток к оплате.» |
| `STOCK_SHORTAGE` | Нехватка материала | Сообщение с количеством |
| `HAS_RELATIONS` | Удаление со связями | Сообщение с перечнем связей |
| `DB_UNAVAILABLE` | База недоступна | «База данных недоступна. Проверьте файл базы данных и повторите попытку.» |

Формы при ошибке не закрываются: данные сохраняются, сообщение показывается внутри формы, фокус переводится в проблемное поле. При запуске проверяются файл, версия схемы, десять таблиц, представление, индекс, внешние ключи и пробная запись с откатом; при неудаче главное окно не открывается, диалог предлагает «Повторить» или «Выход». База не создаётся автоматически.

### 4.10. Безопасность и экспорт

SQL-запросы параметризованы; значения не склеиваются с текстом. Поиск экранирует `LIKE` (`%`, `_`, `\`) и использует `ESCAPE`; сортировка подставляется только из белого списка. CSV нейтрализует формулы в текстовых ячейках: значения, начинающиеся с `=`, `+`, `-`, `@`, табуляции или возврата каретки (в том числе после пробелов), получают ведущий апостроф; числовые, денежные, временные и телефонные колонки не изменяются. Приложение не обращается к сети.

Исправления SEC-01 и SEC-03 подтверждены тестами: метасимволы поиска не возвращают весь список, текст сохраняется буквально, схема и количество строк не меняются после инъекции, CSV не создаёт исполняемых формул. F5/F6/F7 также подтверждены финальным прогоном.

## 5. ЗАПРОСЫ И ОТЧЁТЫ

### 5.1. SQL-артефакты

| ID | Категория | Назначение | Полный текст |
|---|---|---|---|
| SQL-01 | Список и поиск записей | Фильтры, сортировка, оконные итоги | Приложение Б |
| SQL-02 | Реестр клиентов | Поиск, число записей, долг | Приложение Б |
| SQL-03 | Карточка записи | Полная карточка из представления | Приложение Б |
| SQL-04 | Допуски мастера | Активные мастера услуги | Приложение Б |
| SQL-05 | Проверка пересечений | Полуинтервал `[start, end)` | Приложение Б |
| SQL-06 | Р-2 по мастерам | Выручка, себестоимость, маржа | Приложение Б |
| SQL-07 | Р-2 по услугам | То же в группировке по услугам | Приложение Б |
| SQL-08 | Р-3 | Долги, неявки, просроченные | Приложение Б |
| SQL-09 | Клиенты без записей | `NOT EXISTS` по записям | Приложение Б |
| SQL-10 | Создание записи | Снимок цены и длительности | Приложение Б |
| SQL-11 | Смена статуса | Ожидаемый текущий статус | Приложение Б |
| SQL-12 | Удаление | Только чистая плановая запись | Приложение Б |

SQL-01 и SQL-02 сортируют через маркер и белый список колонок; по умолчанию `planned_start` и `full_name`, tie-breaker — идентификатор. SQL-05 использует индекс; SQL-10 вставляет снимок цены и длительности и вычисляет плановое окончание; SQL-11 обновляет статус только при ожидаемом текущем; SQL-12 повторно проверяет статус, платежи, расходы и историю.

### 5.2. Отчёт Р-1

Р-1 «Записи за период» строится на SQL-01. Параметры: период по плановому началу, статус, мастер, сортировка. Начало включается, конец — как весь день, поэтому передаётся начало следующего дня и используется `<`.

Колонки: номер, дата и время, клиент, телефон, мастер, услуга, статус, плановая и фактическая длительность, стоимость, оплачено, остаток. Итоги: количество, сумма плановых минут, сумма фактических минут, стоимость, оплачено, остаток. Пустой период даёт пустое состояние и отключает экспорт.

### 5.3. Отчёт Р-2

Р-2 «Выручка и загрузка» группирует по мастерам или услугам. Учитываются только завершённые записи, плановое начало которых попадает в период. Вычисляются количество, выручка, средний чек, себестоимость материалов и маржа. Средний чек — `(revenue + count / 2) / count`, half-up; при нуле итог равен нулю. При группировке по услугам и конкретном мастере сводка строится по услугам этого мастера.

### 5.4. Отчёт Р-3

Р-3 «Проблемные записи» формирует «Долг» (завершённые с долгом), «Неявка» (статус «Неявка») и «Просрочена» (запланированные или подтверждённые, плановое начало раньше текущего момента). Дни считаются от плановой даты до текущей, целые. Отчёт содержит итоги по типу и общий долг; интерфейс фильтрует по периоду, мастеру и типу, а телефон, статус и стоимость берёт из карточки.

### 5.5. Экспорт CSV

Экспорт получает готовый документ отчёта, не обращается к базе и не меняет данные. Запись идёт во временный файл, затем атомарно заменяет целевой; при ошибке временный удаляется, старый сохраняется.

| Параметр | Значение |
|---|---|
| Кодировка | UTF-8 с BOM (`utf-8-sig`) |
| Разделитель | `;` |
| Перевод строк | CRLF |
| Кавычки | Минимальные |
| Структура | Заголовок, период, фильтры, пустая строка, колонки, строки, итоги |

## 6. ТЕСТИРОВАНИЕ

### 6.1. Уровни

Проверяются домен (деньги, даты, телефон, переходы, пересечения), схема (таблицы, ключи, `CHECK`, внешние ключи, отсутствие `FLOAT`), сервисы, отчёты, экспорт, интерфейс и безопасность.

### 6.2. Среда и состав

Каждый тест получает временную базу схемы v1 с демо-данными; часы фиксированы на `2026-12-08T10:00:00`, поэтому просроченные записи, границы дня и переходы детерминированы. Рабочая база, сеть и системное время не используются; UI-тесты идут без графической среды.

Набор содержит **252 теста**: домен, схема, сервисы, отчёты, экспорт, UI, сценарии C-01…C-04, безопасность.

### 6.3. Финальный прогон

Источник — отчёт test-runner (A29).

| Показатель | Результат |
|---|---|
| Тесты | 252 |
| Прогоны | 2 × OK (37,6 с / 38,1 с) |
| failures / errors / skips | 0 / 0 / 0 |
| compileall | код 0 |
| Временная БД | 56 записей, history 104, `view_rule_nonzero=0`, `integrity ok`, FK 0 |
| Рабочая база после `--force` + seed | 56 записей, history 104, `view_rule_nonzero=0`, payments 40, expenses 20 |
| EXPLAIN SQL-05 | `SEARCH r USING INDEX idx_record_master_planned_start (master_id=? AND planned_start<?)` |
| F5 / F6 / F7 / SEC-01 / SEC-03 | подтверждены тестами |

Все 32 кейса имеют статус «Пройден»; источник — финальный прогон 252/OK и конкретные тесты. Полный перечень — в приложении В; детальные шаги и источники — в существующем перечне тест-кейсов.

### 6.4. Дефекты и ограничения

Исправления затрагивали безопасность SQL-поиска и экспорта (SEC-01, SEC-03), корректность отчётов и истории статусов (F5, F6), интерфейсные состояния и обработку ошибок (F7); они подтверждены прогоном 252/OK, ожидающих обновления тестов после F7 нет.

Ограничения: нет нагрузочного тестирования и проверки одновременной работы; UI-тесты в offscreen-режиме не заменяют визуальную приёмку; фиксированные часы не проверяют смену часового пояса; восстановление после аппаратного сбоя не проверялось, сценарии описаны процедурно.

## ЗАКЛЮЧЕНИЕ

Разработано автоматизированное рабочее место администратора тату-салона: справочники клиентов, мастеров, услуг, материалов и эскизов, записи, платежи и возвраты, завершение с материалами, отчёты и экспорт CSV.

Спроектирована реляционная база из десяти таблиц, приведённая к третьей нормальной форме с контролируемыми снимками исторических цен и себестоимости; созданы представление карточки и индекс проверки расписания. Внешние ключи включены и используют ограничение удаления; деньги хранятся в копейках, даты — в локальном ISO-формате.

Реализованы двенадцать SQL-артефактов, слои интерфейса, сервисов, репозиториев и доменных правил; записывающие операции выполняются в `BEGIN IMMEDIATE`. Интерфейс включает семь разделов; ошибки отклоняются с понятными сообщениями, формы сохраняют данные. Демо-набор содержит 56 записей и 104 строки истории.

Финальный прогон test-runner (A29): 252 теста, 0 failures / 0 errors / 0 skips, два прогона подряд; временная и рабочая база — 56/104, `view_rule_nonzero=0`, `integrity ok`, FK 0, payments 40, expenses 20. F5/F6/F7 и SEC-01/SEC-03 подтверждены тестами. Приложение может использоваться как локальное рабочее место и как учебный пример полного цикла; миграции, резервное копирование по расписанию, печать и расширение отчётов выходят за рамки реализованного объёма.

## СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ

1. Спецификация проекта «АРМ администратора тату-салона»: ФТ-01…ФТ-18, П-01…П-15, C-01…C-04, AC-1…AC-28.
2. Отчёты проектной команды: анализ, проектирование, реализация, тестирование, ревью и безопасность.
3. Документация Python 3.11: sqlite3, csv, unittest, argparse.
4. Документация SQLite: SQL, типы данных, транзакции, внешние ключи, `EXPLAIN QUERY PLAN`.
5. Документация PyQt6: виджеты, модели таблиц, диалоги, сигналы и слоты.
6. RFC 4180: Common Format and MIME Type for CSV Files.
7. ISO/IEC 9075: Information technology — Database languages — SQL.
8. Внутренняя документация проекта: словарь данных, каталог SQL-артефактов, руководство пользователя, тест-кейсы, руководство по восстановлению.

## ПРИЛОЖЕНИЕ А. СХЕМА БАЗЫ ДАННЫХ

```sql
PRAGMA foreign_keys = ON;
PRAGMA user_version = 1;
CREATE TABLE client (
    id INTEGER PRIMARY KEY,
    last_name TEXT NOT NULL CHECK (length(trim(last_name)) > 0),
    first_name TEXT NOT NULL CHECK (length(trim(first_name)) > 0),
    middle_name TEXT,
    phone TEXT NOT NULL UNIQUE CHECK (length(trim(phone)) >= 10),
    comment TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE master (
    id INTEGER PRIMARY KEY,
    last_name TEXT NOT NULL CHECK (length(trim(last_name)) > 0),
    first_name TEXT NOT NULL CHECK (length(trim(first_name)) > 0),
    middle_name TEXT,
    phone TEXT,
    specialization TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL
);
CREATE TABLE service (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    price_kopecks INTEGER NOT NULL CHECK (price_kopecks > 0),
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0 AND duration_minutes <= 1440),
    description TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL
);
CREATE TABLE sketch (
    id INTEGER PRIMARY KEY,
    client_id INTEGER NOT NULL REFERENCES client (id) ON DELETE RESTRICT,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    description TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE record (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER NOT NULL REFERENCES client (id) ON DELETE RESTRICT,
    master_id INTEGER NOT NULL REFERENCES master (id) ON DELETE RESTRICT,
    service_id INTEGER NOT NULL REFERENCES service (id) ON DELETE RESTRICT,
    planned_start TEXT NOT NULL,
    planned_end TEXT NOT NULL,
    actual_start TEXT,
    actual_end TEXT,
    status TEXT NOT NULL CHECK (status IN ('Запланирована','Подтверждена','В работе','Завершена','Отменена','Неявка')),
    price_kopecks INTEGER NOT NULL CHECK (price_kopecks > 0),
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0 AND duration_minutes <= 1440),
    comment TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (planned_end > planned_start),
    CHECK (actual_start IS NULL OR actual_end IS NULL OR actual_end > actual_start),
    CHECK (status NOT IN ('В работе','Завершена') OR actual_start IS NOT NULL),
    CHECK (status <> 'Завершена' OR actual_end IS NOT NULL)
);
CREATE TABLE payment (
    id INTEGER PRIMARY KEY,
    record_id INTEGER NOT NULL REFERENCES record (id) ON DELETE RESTRICT,
    kind TEXT NOT NULL CHECK (kind IN ('payment','refund')),
    amount_kopecks INTEGER NOT NULL CHECK (amount_kopecks > 0),
    paid_at TEXT NOT NULL,
    comment TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE material (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    unit TEXT NOT NULL CHECK (length(trim(unit)) > 0),
    stock_thousandths INTEGER NOT NULL DEFAULT 0 CHECK (stock_thousandths >= 0),
    cost_per_unit_kopecks INTEGER NOT NULL DEFAULT 0 CHECK (cost_per_unit_kopecks >= 0),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL
);
CREATE TABLE material_expense (
    id INTEGER PRIMARY KEY,
    record_id INTEGER NOT NULL REFERENCES record (id) ON DELETE RESTRICT,
    material_id INTEGER NOT NULL REFERENCES material (id) ON DELETE RESTRICT,
    quantity_thousandths INTEGER NOT NULL CHECK (quantity_thousandths > 0),
    unit_cost_kopecks INTEGER NOT NULL CHECK (unit_cost_kopecks >= 0),
    total_cost_kopecks INTEGER NOT NULL CHECK (total_cost_kopecks >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (record_id, material_id)
);
CREATE TABLE master_service (
    master_id INTEGER NOT NULL REFERENCES master (id) ON DELETE RESTRICT,
    service_id INTEGER NOT NULL REFERENCES service (id) ON DELETE RESTRICT,
    PRIMARY KEY (master_id, service_id)
);
CREATE TABLE record_history (
    id INTEGER PRIMARY KEY,
    record_id INTEGER NOT NULL REFERENCES record (id) ON DELETE RESTRICT,
    from_status TEXT CHECK (from_status IS NULL OR from_status IN ('Запланирована','Подтверждена','В работе','Завершена','Отменена','Неявка')),
    to_status TEXT NOT NULL CHECK (to_status IN ('Запланирована','Подтверждена','В работе','Завершена','Отменена','Неявка')),
    changed_at TEXT NOT NULL,
    comment TEXT,
    CHECK (from_status IS NULL OR from_status <> to_status)
);
CREATE INDEX idx_record_master_planned_start ON record (master_id, planned_start);
CREATE VIEW v_record_card AS
SELECT r.id AS record_id, r.id AS id, r.client_id,
    c.first_name || ' ' || c.last_name AS client_name,
    c.last_name || ' ' || c.first_name || COALESCE(' ' || NULLIF(c.middle_name,''),'') AS client_full_name,
    c.last_name || ' ' || c.first_name || COALESCE(' ' || NULLIF(c.middle_name,''),'') AS client_fio,
    c.phone AS client_phone, r.master_id,
    m.last_name || ' ' || m.first_name || COALESCE(' ' || NULLIF(m.middle_name,''),'') AS master_name,
    m.last_name || ' ' || m.first_name || COALESCE(' ' || NULLIF(m.middle_name,''),'') AS master_fio,
    m.last_name AS master_short_name, r.service_id, s.name AS service_name,
    r.status, r.planned_start, r.planned_end, r.actual_start, r.actual_end,
    r.price_kopecks, r.duration_minutes, r.comment, r.created_at, r.updated_at,
    COALESCE(p.paid_kopecks,0) AS payments_kopecks,
    COALESCE(p.refund_kopecks,0) AS refund_kopecks,
    COALESCE(p.paid_kopecks,0) - COALESCE(p.refund_kopecks,0) AS paid_kopecks,
    COALESCE(p.paid_kopecks,0) - COALESCE(p.refund_kopecks,0) AS net_paid_kopecks,
    CASE WHEN r.status IN ('Отменена','Неявка') THEN 0
         ELSE MAX(r.price_kopecks - (COALESCE(p.paid_kopecks,0) - COALESCE(p.refund_kopecks,0)),0) END AS remaining_kopecks,
    CASE WHEN r.status = 'Завершена'
         THEN MAX(r.price_kopecks - (COALESCE(p.paid_kopecks,0) - COALESCE(p.refund_kopecks,0)),0) ELSE 0 END AS debt_kopecks,
    CASE WHEN r.status = 'Завершена'
         THEN MAX((COALESCE(p.paid_kopecks,0) - COALESCE(p.refund_kopecks,0)) - r.price_kopecks,0) ELSE 0 END AS overpaid_kopecks
FROM record AS r
JOIN client AS c ON c.id = r.client_id
JOIN master AS m ON m.id = r.master_id
JOIN service AS s ON s.id = r.service_id
LEFT JOIN (
    SELECT record_id,
        SUM(CASE WHEN kind = 'payment' THEN amount_kopecks ELSE 0 END) AS paid_kopecks,
        SUM(CASE WHEN kind = 'refund' THEN amount_kopecks ELSE 0 END) AS refund_kopecks
    FROM payment GROUP BY record_id
) AS p ON p.record_id = r.id;
```

## ПРИЛОЖЕНИЕ Б. SQL-СКРИПТЫ

### Б.1. SQL-01

```sql
SELECT record_id, client_id, client_name, client_full_name, client_phone,
    master_id, master_name, master_short_name, service_id, service_name, status,
    planned_start, planned_end, actual_start, actual_end, price_kopecks, duration_minutes,
    payments_kopecks, refund_kopecks, paid_kopecks, net_paid_kopecks, remaining_kopecks,
    debt_kopecks, overpaid_kopecks, comment, created_at, updated_at,
    COUNT(*) OVER () AS total_count,
    COALESCE(SUM(price_kopecks) OVER (),0) AS total_price_kopecks,
    COALESCE(SUM(net_paid_kopecks) OVER (),0) AS total_paid_kopecks,
    COALESCE(SUM(debt_kopecks) OVER (),0) AS total_debt_kopecks
FROM v_record_card
WHERE (:status IS NULL OR status = :status)
  AND (:master_id IS NULL OR master_id = :master_id)
  AND (:date_from IS NULL OR planned_start >= :date_from)
  AND (:date_to IS NULL OR planned_start < :date_to)
  AND (:only_debt = 0 OR debt_kopecks > 0)
  AND (:search IS NULL OR client_name LIKE :search ESCAPE '\'
       OR client_full_name LIKE :search ESCAPE '\' OR client_phone LIKE :search ESCAPE '\'
       OR master_name LIKE :search ESCAPE '\' OR service_name LIKE :search ESCAPE '\'
       OR COALESCE(comment,'') LIKE :search ESCAPE '\')
-- {{order_by}}
LIMIT COALESCE(:limit,-1);
```

### Б.2. SQL-02

```sql
WITH client_rows AS (
    SELECT c.id AS client_id,
        c.last_name || ' ' || c.first_name || COALESCE(' ' || NULLIF(c.middle_name,''),'') AS full_name,
        c.first_name || ' ' || c.last_name AS display_name, c.phone AS phone
    FROM client AS c
)
SELECT cl.client_id, cl.full_name, cl.display_name, cl.phone,
    COUNT(v.record_id) AS record_count, COALESCE(SUM(v.debt_kopecks),0) AS debt_kopecks
FROM client_rows AS cl LEFT JOIN v_record_card AS v ON v.client_id = cl.client_id
WHERE (:search IS NULL OR cl.full_name LIKE :search ESCAPE '\'
       OR cl.display_name LIKE :search ESCAPE '\' OR cl.phone LIKE :search ESCAPE '\')
GROUP BY cl.client_id, cl.full_name, cl.display_name, cl.phone
-- {{order_by}}
```

### Б.3. SQL-03

```sql
SELECT * FROM v_record_card WHERE record_id = :record_id;
```

### Б.4. SQL-04

```sql
SELECT m.id AS master_id,
    m.last_name || ' ' || m.first_name || COALESCE(' ' || NULLIF(m.middle_name,''),'') AS master_name,
    ms.service_id, s.name AS service_name
FROM master_service AS ms
JOIN master AS m ON m.id = ms.master_id
JOIN service AS s ON s.id = ms.service_id
WHERE ms.service_id = :service_id AND m.is_active = 1
ORDER BY m.last_name, m.first_name, m.id;
```

### Б.5. SQL-05

```sql
SELECT r.id AS record_id, r.master_id, r.planned_start, r.planned_end, r.status
FROM record AS r INDEXED BY idx_record_master_planned_start
WHERE r.master_id = :master_id
  AND r.status IN ('Запланирована','Подтверждена','В работе')
  AND r.planned_start < :range_end AND r.planned_end > :range_start
  AND (:exclude_record_id IS NULL OR r.id <> :exclude_record_id)
ORDER BY r.planned_start, r.id;
```

### Б.6. SQL-06

```sql
WITH completed AS (
    SELECT v.record_id, v.master_id, v.master_name, v.price_kopecks,
        COALESCE(me.materials_cost_kopecks,0) AS materials_cost_kopecks
    FROM v_record_card AS v
    LEFT JOIN (SELECT record_id, SUM(total_cost_kopecks) AS materials_cost_kopecks
               FROM material_expense GROUP BY record_id) AS me ON me.record_id = v.record_id
    WHERE v.status = 'Завершена' AND v.planned_start >= :date_from AND v.planned_start < :date_to
)
SELECT master_id, master_name, COUNT(*) AS records_count, SUM(price_kopecks) AS revenue_kopecks,
    (SUM(price_kopecks) + COUNT(*) / 2) / COUNT(*) AS average_check_kopecks,
    SUM(materials_cost_kopecks) AS materials_cost_kopecks,
    SUM(price_kopecks) - SUM(materials_cost_kopecks) AS margin_kopecks
FROM completed GROUP BY master_id, master_name HAVING COUNT(*) > 0
ORDER BY revenue_kopecks DESC, master_name, master_id;
```

### Б.7. SQL-07

```sql
WITH completed AS (
    SELECT v.record_id, v.service_id, v.service_name, v.price_kopecks,
        COALESCE(me.materials_cost_kopecks,0) AS materials_cost_kopecks
    FROM v_record_card AS v
    LEFT JOIN (SELECT record_id, SUM(total_cost_kopecks) AS materials_cost_kopecks
               FROM material_expense GROUP BY record_id) AS me ON me.record_id = v.record_id
    WHERE v.status = 'Завершена' AND v.planned_start >= :date_from AND v.planned_start < :date_to
)
SELECT service_id, service_name, COUNT(*) AS records_count, SUM(price_kopecks) AS revenue_kopecks,
    (SUM(price_kopecks) + COUNT(*) / 2) / COUNT(*) AS average_check_kopecks,
    SUM(materials_cost_kopecks) AS materials_cost_kopecks,
    SUM(price_kopecks) - SUM(materials_cost_kopecks) AS margin_kopecks
FROM completed GROUP BY service_id, service_name HAVING COUNT(*) > 0
ORDER BY revenue_kopecks DESC, service_name, service_id;
```

### Б.8. SQL-08

```sql
WITH issues AS (
    SELECT 'Долг' AS issue_type, record_id, client_name, master_name, service_name, planned_start,
        CAST(julianday(date('now','localtime')) - julianday(date(planned_start)) AS INTEGER) AS days,
        debt_kopecks
    FROM v_record_card WHERE status = 'Завершена' AND debt_kopecks > 0
    UNION ALL
    SELECT 'Неявка', record_id, client_name, master_name, service_name, planned_start,
        CAST(julianday(date('now','localtime')) - julianday(date(planned_start)) AS INTEGER),
        0 FROM v_record_card WHERE status = 'Неявка'
    UNION ALL
    SELECT 'Просрочена', record_id, client_name, master_name, service_name, planned_start,
        CAST(julianday(date('now','localtime')) - julianday(date(planned_start)) AS INTEGER),
        0 FROM v_record_card
    WHERE status IN ('Запланирована','Подтверждена')
      AND planned_start < strftime('%Y-%m-%dT%H:%M:%S','now','localtime')
)
SELECT issue_type, record_id, client_name, master_name, service_name, planned_start, days, debt_kopecks,
    COUNT(*) OVER (PARTITION BY issue_type) AS type_count,
    SUM(debt_kopecks) OVER (PARTITION BY issue_type) AS type_debt_kopecks,
    COUNT(*) OVER () AS total_count, SUM(debt_kopecks) OVER () AS total_debt_kopecks
FROM issues
ORDER BY CASE issue_type WHEN 'Долг' THEN 1 WHEN 'Неявка' THEN 2 ELSE 3 END, planned_start, record_id;
```

### Б.9. SQL-09

```sql
SELECT c.id AS client_id,
    c.last_name || ' ' || c.first_name || COALESCE(' ' || NULLIF(c.middle_name,''),'') AS full_name,
    c.first_name || ' ' || c.last_name AS display_name, c.phone, c.created_at
FROM client AS c
WHERE NOT EXISTS (SELECT 1 FROM record AS r WHERE r.client_id = c.id)
ORDER BY c.last_name, c.first_name, c.id;
```

### Б.10. SQL-10

```sql
INSERT INTO record (client_id, master_id, service_id, planned_start, planned_end,
    actual_start, actual_end, status, price_kopecks, duration_minutes, comment, created_at, updated_at)
SELECT :client_id, :master_id, s.id, :planned_start,
    strftime('%Y-%m-%dT%H:%M:%S', datetime(:planned_start,'+' || s.duration_minutes || ' minutes')),
    NULL, NULL, 'Запланирована', s.price_kopecks, s.duration_minutes, :comment, :now, :now
FROM service AS s WHERE s.id = :service_id
RETURNING id;
```

### Б.11. SQL-11

```sql
UPDATE record SET status = :to_status,
    actual_start = COALESCE(:actual_start, actual_start),
    actual_end = COALESCE(:actual_end, actual_end),
    updated_at = :now
WHERE id = :record_id AND status = :expected_status
RETURNING id, status;
```

### Б.12. SQL-12

```sql
DELETE FROM record
WHERE id = :record_id AND status = 'Запланирована'
  AND NOT EXISTS (SELECT 1 FROM payment AS p WHERE p.record_id = record.id)
  AND NOT EXISTS (SELECT 1 FROM material_expense AS me WHERE me.record_id = record.id)
  AND NOT EXISTS (SELECT 1 FROM record_history AS h WHERE h.record_id = record.id)
RETURNING id;
```

## ПРИЛОЖЕНИЕ В. ПРОТОКОЛЫ И ТЕСТ-КЕЙСЫ

### В.1. Финальный прогон

| Показатель | Результат |
|---|---|
| Тесты | 252 |
| Прогоны | 2 × OK (37,6 с / 38,1 с) |
| failures / errors / skips | 0 / 0 / 0 |
| compileall | код 0 |
| Временная БД | 56 записей, history 104, `view_rule_nonzero=0`, `integrity ok`, FK 0 |
| Рабочая база после `--force` + seed | 56 записей, history 104, `view_rule_nonzero=0`, payments 40, expenses 20 |
| EXPLAIN SQL-05 | `SEARCH r USING INDEX idx_record_master_planned_start (master_id=? AND planned_start<?)` |
| F5 / F6 / F7 / SEC-01 / SEC-03 | подтверждены тестами |

### В.2. 32 кейса

| ID | Группа | Проверка | Статус |
|---|---|---|---|
| TC-01 | Схема | 10 таблиц | Пройден |
| TC-02 | Схема | FK и RESTRICT | Пройден |
| TC-03 | Схема | CHECK/NOT NULL | Пройден |
| TC-04 | Схема | Нет FLOAT; INTEGER-копейки | Пройден |
| TC-05 | Демо | 56 записей, шесть статусов | Пройден |
| TC-06 | Демо | 104 истории, контрольная строка, FK 0 | Пройден |
| TC-07 | Статусы | Разрешённая цепочка, история | Пройден |
| TC-08 | Статусы | Запрещённые переходы | Пройден |
| TC-09 | Статусы | Неявка только из «Подтверждена» | Пройден |
| TC-10 | Расписание | Только активные допущенные мастера | Пройден |
| TC-11 | Расписание | Пересечение на минуту отклоняется | Пройден |
| TC-12 | Расписание | Стык интервалов принимается | Пройден |
| TC-13 | Расписание | Прошлое время отклоняется | Пройден |
| TC-14 | Платежи | Остаток и лимит платежа | Пройден |
| TC-15 | Платежи | Запрет платежа после отмены/неявки | Пройден |
| TC-16 | Отмена | Возврат с подтверждением | Пройден |
| TC-17 | Завершение | Материалы, остатки, стоимость | Пройден |
| TC-18 | Завершение | Нехватка материала откатывает всё | Пройден |
| TC-19 | Завершение | Только из «В работе» | Пройден |
| TC-20 | Удаление | Чистая плановая запись | Пройден |
| TC-21 | Удаление | Защита справочников связями | Пройден |
| TC-22 | Р-1 | Границы, фильтры, итоги | Пройден |
| TC-23 | Р-2 | Завершённые, средний чек, маржа | Пройден |
| TC-24 | Р-3 | Типы, дни, итоги | Пройден |
| TC-25 | CSV | BOM, `;`, CRLF, структура | Пройден |
| TC-26 | CSV | Пустой отчёт, папка, формулы | Пройден |
| TC-27 | SQL | 12 артефактов, VIEW, индекс | Пройден |
| TC-28 | Безопасность | LIKE и инъекции | Пройден |
| TC-29 | UI C-01 | Создание, статусы, платёж | Пройден |
| TC-30 | UI C-02 | Возврат, поиск, перезапуск | Пройден |
| TC-31 | UI | Недоступная БД | Пройден |
| TC-32 | UI | 7 разделов, F5, Esc | Пройден |

## ПРИЛОЖЕНИЕ Г. ИНСТРУКЦИЯ ПОЛЬЗОВАТЕЛЯ

Запуск выполняется с подготовленной базой; вход и пароль не требуются. Главное окно содержит семь разделов: «Записи», «Клиенты», «Мастера», «Услуги», «Материалы», «Эскизы», «Отчёты». `F5` обновляет текущий раздел; `Esc` закрывает диалог без сохранения.

**Запись.** Открыть «Записи» → «Новая запись» → выбрать клиента, услугу и мастера → указать плановое начало и комментарий → «Создать». Проверяются допуск мастера, прошлое время и пересечения; при ошибке форма остаётся открытой.

**Статусы и оплаты.** Цепочка «Запланирована» → «Подтверждена» → «В работе» → «Завершена»; отмена из первых двух, неявка из «Подтверждена». Платёж доступен при остатке, возврат — только по отменённой записи; отмена с оплатой требует подтверждения возврата.

**Завершение.** Из «В работе» → «Завершить» → указать фактическое окончание позже начала → добавить материалы и количество → «Завершить запись». При нехватке материала операция откатывается целиком; завершение без материалов разрешено.

**Отчёты.** Р-1 — записи за период; Р-2 — выручка, себестоимость и маржа по мастерам/услугам; Р-3 — долги, неявки, просроченные. Период Р-1 включает конечный день. Пустой отчёт отключает экспорт. CSV — UTF-8 с BOM, `;`, CRLF; текстовые формулы нейтрализуются.

**Ошибки.** Сообщения русские, без технических кодов; формы не закрываются. При недоступной базе — диалог «Повторить»/«Выход»; база не создаётся и не очищается автоматически.


