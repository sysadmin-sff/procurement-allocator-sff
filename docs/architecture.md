# Архитектура

Актуализируй эту диаграмму при каждом значимом структурном изменении — это основной
"граф знаний" проекта, читаемый и человеком, и Claude Code в начале сессии.

```mermaid
flowchart LR
    subgraph Auth["0. Аутентификация"]
        GoogleOIDC[Google Workspace OIDC] --> AuthRoutes["/auth/login, /auth/callback"]
        AuthRoutes --> SessionDB[(User / UserSession)]
    end

    subgraph Ingestion["1. Обновление цен"]
        PDF[PDF прайс-лист] --> Parser[AI-парсер: таблицы/vision]
        Parser --> Matcher[AI-матчинг: embeddings + LLM decision]
        Matcher --> Review[UI ревью diff]
        Review -->|approve| PriceDB[(Price / PriceListEntry)]
    end

    subgraph Templates["2а. Шаблоны проектов"]
        AdminUI[UI: CRUD шаблонов] --> TemplateDB[(ProjectTemplate / ProjectTemplateItem)]
    end

    subgraph Project["2. Проект"]
        UI_Project[UI: материалы + кол-во] --> ProjectDB[(Project / ProjectItem)]
    end

    TemplateDB -.->|опциональный template_id при создании| ProjectDB

    subgraph Allocation["3. Подбор поставщика"]
        ProjectDB --> Engine[ILP solver: OR-Tools]
        PriceDB --> Engine
        Engine --> AllocDB[(AllocationRun / AllocationLine)]
        AllocDB --> ReviewAlloc[UI ревью распределения]
    end

    subgraph OrderGen["4. Ордер"]
        ReviewAlloc -->|approve| OrderDB[(Order / OrderItem)]
        OrderDB --> Doc[Генерация PDF по поставщику]
    end

    subgraph Measurements["5. Замеры (ADR-0051, отдельный процесс)"]
        Amo[amoCRM API v4, только GET] --> Worker[measurements-worker: опрос, справочники, сверка 03:30]
        Backfill[scripts.backfill] --> MeasDB
        Worker --> MeasDB[(measurements_* таблицы)]
        MeasDB --> Attribution[атрибуция Site Visit Result и исход замера: детерминированные функции]
        Attribution --> MeasDB
        MeasDB --> MeasAPI["/measurements API, флаг MEASUREMENTS_ENABLED"]
        MeasAPI --> MeasUI["экран «Замеры» /measurements: только отображение ответа"]
    end

    subgraph Gantt["6. Гант (ADR-0065, отдельный процесс)"]
        AmoG[amoCRM API v4, только GET, своя интеграция] --> GWorker[gantt-worker: опрос 2 мин, справочники, сверка 03:45]
        GBackfill[gantt scripts.backfill] --> GanttDB
        GWorker --> Rules[rules.build_works: сделка → работы]
        Rules --> GanttDB[(gantt_* таблицы)]
        GanttDB --> Layout[timeline + layout: ПЛАН, группы статусов, дорожки, счётчики]
        Layout --> GanttAPI["/gantt API, флаг GANTT_ENABLED"]
        GanttAPI --> GanttUI["экран «Гант» /gantt: только отрисовка ответа"]
        GanttDB --> GanttSettingsAPI["/gantt/settings"]
    end

    SessionDB -.->|require_measurements_access: администраторы и бухгалтер| MeasAPI
    SessionDB -.->|require_gantt_view: по роли и публикации| GanttAPI
    SessionDB -.->|require_procurement| Ingestion
    SessionDB -.->|require_procurement| Templates
    SessionDB -.->|require_procurement| Project
    SessionDB -.->|require_procurement| Allocation
    SessionDB -.->|require_procurement| OrderGen
```

## Пилот контроля PM · ADR-0090

```mermaid
flowchart LR
    CLI["app.pm refresh"] -->|SSH tech| Read["amo_read в measurements-worker"]
    Read -->|два PM| Channels["Одноразовый контейнер · RC и Workspace"]
    Channels -->|задачи и агрегаты| Local[(Локальный SQLite)]
    Local --> Report["pm.report · период 30 суток по ET"]
    Report --> API["FastAPI 127.0.0.1"]
    API --> Panel["React pm.html"]
    Panel -->|локальная заметка через API| Local
    Report --> Copy["Автономный HTML без заметок"]
```

Отдельный запуск вне основного контура авторизации. Только рабочий компьютер
оператора. [Запуск и ограничения](pm-pilot.md).

### В основном приложении · ADR-0091

```mermaid
flowchart LR
    Worker["pm-worker · каждые 15 мин"] -->|только чтение| Amo["amoCRM"]
    Worker -->|агрегаты| RC["RingCentral и Workspace"]
    Worker --> Vol[(SQLite на томе pm_data)]
    Vol --> Router["backend /pm · require_module pm"]
    Router --> Page["React /pm · admin и superadmin"]
    Page -->|заметка или решение · CSRF| Router
```

По ADR-0107 модуль `pm` доступен администратору и владельцу. Администратор
видит «Показатели PM» и может добавлять заметки и решения. «Наблюдатель»
и «ИИ-анализ» доступны только владельцу, это проверяют и API, и меню.

По ADR-0095 сервер ограничивает отчёт датами Флориды в пределах среза.
Каналы группируются по дню начала. По ADR-0096 RingCentral даёт разбивку по направлениям и статусам. Gmail исключён. Для дневного KPI
сервер применяет журнал решений, затем объединяет числители и знаменатели
по категории. POST /pm/verdict доступен администратору и владельцу.

По ADR-0097 pm-worker после синхронизации проверяет, наступило ли 07:00
во Флориде. Для наблюдателя он читает все активные сделки Jackie и Robert
через GET-клиент, применяет правила к задачам, событиям, полям Ганта и темам
обычных заметок. Успешная проверка сохраняется целиком. Ошибка не затрагивает
KPI, повтор выполняется в следующий цикл. Вкладка /pm?tab=observer и GET
/pm/observer доступны только владельцу. Рассылок и записи в CRM нет.

ADR-0098 добавляет разовый ИИ-разбор десяти фиксированных ID за 24.12.2026.
Отдельная команда в pm-worker получает данные только чтением. Сокращённые
фрагменты передаются через stdin в backend, где выполняется запрос к OpenAI
без инструментов. Планировщик и обычный GET не вызывают модель. Вывод для
владельца виден на датированном срезе и не участвует в сравнении дней.

### Ручной ИИ-анализ PM (ADR-0099)

Владелец запускает POST /pm/analysis. Фоновая задача API получает свежую выборку
через приватный Unix-сокет pm-worker, передаёт сокращённые данные по одной
сделке в OpenAI и сохраняет проверенные рекомендации. GET возвращает прогресс
и историю. Ежедневное наблюдение не запускает модель.

Сводка PM (ADR-0100) объединяет задачи и решения периода с дневным наблюдением
на последнюю дату. Веса и баллы рассчитывает сервер. Вызов ИИ не требуется.

## Границы модулей

- **Auth** — Google Workspace OIDC (authorization code + PKCE), сессии в БД
  (`UserSession`), не JWT — см. `docs/decisions/0024-authentication-authorization.md`.
  Единственный источник identity/роли для всех остальных модулей.
- **Ingestion** — единственное место, где решения принимает LLM без гарантии
  правильности; поэтому всегда с человеческим ревью перед записью в `Price`.
- **Templates** — справочные данные (кто может создавать/редактировать шаблоны —
  все с доступом к закупкам, как для `Supplier`/`Material`), применяются только опционально в момент
  создания `Project`, не архитектурная часть модуля 2. См.
  `docs/decisions/0032-project-templates.md`.
- **Allocation** — детерминированный сервис, без вызовов LLM. См. ADR по алгоритму.
- **Order generation** — чистая шаблонизация, без бизнес-логики.

Все бизнес-роутеры защищены на уровне `APIRouter(dependencies=[...])`
(ADR-0024 §5). Матрица прав — ADR-0075. Все закупочные роутеры защищены
`require_procurement`, включая категории, шаблоны и цены. Пользователями управляют
администраторы и создатель. Меню и маршруты используют список modules из GET /auth/me.
Включённая аналитика доступна создателю и администраторам (ADR-0083).
INSTALLATION_PUBLISHED=1 открывает её также бухгалтерам. Корзиной управляет только создатель.
Гант доступен создателю, а при GANTT_PUBLISHED=1 также администраторам и менеджерам проектов.
Закупщики и наблюдатели Ганта получают только чтение графика, проблем, карточек и комментариев (ADR-0092).

`category` (`/categories`) — справочник категорий материала
(`Category`), заменяет хардкод-константу `STRICT_CATEGORIES` управляемым
через БД полем `requires_single_supplier`, и выдаёт `internal_sku` новым
материалам атомарно — см. `docs/decisions/0034-material-category-entity-and-sku-autogeneration.md`.
`health.py` остаётся публичным; `auth.py` смешанный (публичные `/login`,
`/callback`, защищённые `/me`, `/logout`).

- **Матрица цен** (`app/services/price_matrix.py`, ADR-0054) — только чтение
  `Price`: `GET /prices/matrix` (материалы × поставщики, сравнение с предыдущей
  версией, с датой или за период — ADR-0056, «давно не обновлялся»),
  `GET /prices/dynamics` (среднее изменение цен по поставщикам и месяцам,
  ADR-0057) и `GET /prices/history` (версии
  пары с источником). Роутер закупок `app/api/price_matrix.py` (ADR-0075),
  подключён до `price.py`. Экран — `/prices`
  (`frontend/src/routes/price-matrix/`).

- **Measurements** (`backend/app/measurements/`, ADR-0051) — изолированный
  модуль: логику закупок не импортирует, таблицы с префиксом `measurements_`.
  Данные читаются из amoCRM только GET-запросами отдельным процессом
  `measurements-worker` (свой engine на 2 соединения, единственность через
  `pg_try_advisory_lock`, общий с бэкфиллом). Роутер `/measurements`
  подключается в `main.py`, только если `MEASUREMENTS_ENABLED=true`; при
  выключенном флаге загружаются лишь `app.measurements.flags` и
  `app.measurements.models`. Доступ — третья категория к ADR-0024 §4:
  `require_measurements_access` — администраторы и бухгалтер; гранты
  в `measurements_user_access` больше ничего не открывают (таблица оставлена). Привязка результата
  Site Visit Result к замеру — чистая функция `attribution.attribute`, без LLM.
  Исход и группа дублей замера (ADR-0053) — чистая функция
  `outcomes.compute_outcomes`; её строки (`measurements_visit_outcomes`)
  пересчитываются вместе с атрибуциями потоком `attribution`, сверкой (в том
  числе при сработавшем предохранителе), бэкфиллом и скриптом `recompute`.
  Таймзона модуля — константа `app.measurements.zone`, не настройка.
  Метрики (ADR-0053) — `metrics.py`: SQL через SQLAlchemy Core по
  `measurements_visit_outcomes` с соединением на `measurements_visits`, отношения
  в `Decimal`; маршруты `GET /measurements/metrics` и `/metrics/visits` в том же
  роутере, под тем же `require_measurements_access`, только агрегаты и
  идентификаторы. Экран — `frontend/src/routes/measurements/` (страницы
  `/measurements` и `/measurements/visits`). Он ничего не считает, кроме
  пиксельной высоты столбиков графика. Пункт меню показывает сервер через GET /auth/me.
  PDF страницы (ADR-0063) — `report_pdf.py` (`reportlab`, шрифт DejaVu из
  пакета `fonts-dejavu-core` образа backend) собирает файл из ответа
  `compute_metrics` и сумм Structure Cost `compute_sales_report` (ADR-0064)
  как есть, маршрут `GET /measurements/metrics/pdf` в том же роутере и под
  тем же доступом.
  Отчёт для отчётного Telegram-бота (ADR-0058) — `daily_report.py` на тех же
  выборке и правилах, что `metrics.py`, маршрут
  `GET /integrations/measurements/daily-report` (`report_router.py`) вне
  `/measurements`: закрыт bearer-токеном `MEASUREMENTS_REPORT_TOKEN`, а не
  сессией, отдаёт только количества по замерщикам. Подключается под тем же
  флагом `MEASUREMENTS_ENABLED`.

- **Gantt** (`backend/app/gantt/`, ADR-0065) — изолированный модуль по образцу
  «Замеров»: логику закупок и замеров не импортирует (общий только клиент amo
  `app/amo/client.py`, GET-only, и справочник этапов
  `measurements_pipeline_statuses` для карточки работы), таблицы с префиксом
  `gantt_`. Свой процесс `gantt-worker` (профиль Compose `gantt`, токен в
  `backend/.env.gantt`, advisory lock `510065`, общий с бэкфиллом): опрос
  сделок воронок «Пермит», «Монтаж», «Завершение сделки» раз в 2 минуты,
  справочники полей (бригады, статусы) и ночная сверка 03:45 New York с
  предохранителем 5%. Сделка разворачивается в работы чистой функцией
  `rules.build_works` (монтаж, бетон, до трёх доп. работ, доп. бетон);
  неполные работы получают флаги и уходят в «Проблемы». Всё, что видно на
  экране — подстановка ПЛАН-строк, группа и цвета статуса, дорожки, обрезка
  по периоду, бригадо-дни, «Занято бригад», наложения, — считает backend
  (`timeline.py`, `layout.py`, `statuses.py`); экран `frontend/src/routes/gantt/`
  только рисует ответ `GET /gantt/timeline`. Флаги: `GANTT_ENABLED` (роутеры
  `/gantt` и `/gantt/settings`, иначе код модуля, кроме `flags` и `models`, не
  загружается) и `GANTT_SYNC_ENABLED` (опрос). Доступ к графику проверяет require_gantt_view.
  Управление бригадами и запись в API и writer требуют require_gantt_edit. Полные настройки и журнал синхронизации требуют
  также роли администратора или создателя. Список сделок ограничивает только тестовый режим.


## Автоматическая поставка · ADR-0074

GitHub Actions проверяет ветки. Сервер сверяет результат push в main с SHA,
собирает Docker-образы и обновляет изменённые сервисы. Миграции и изменения
Compose требуют ручного выпуска. [Управление и откат](../deploy/README.md).

## Связанные документы

- Данные: `docs/data-model.md`
- Решения: `docs/decisions/`
- Термины: `docs/glossary.md`

## Управление Гантом и аналитика монтажа · ADR-0066, ADR-0067

```mermaid
flowchart LR
    CrewPage["/gantt/crews"] --> Settings["/gantt/settings/crews · редакторы Ганта"]
    Settings --> GanttDB[(gantt_*)]
    Move["Перенос на сетке"] --> Guard["Администратор или создатель + тестовый флаг + список сделок"]
    Move --> Owner["Редактор Ганта · сессия и CSRF"] --> Writer["gantt-writer через Unix-сокет"]
    Writer --> Live["Проверка аккаунта и версии, PATCH рабочей amoCRM"] --> ReadBack
    Guard --> Preflight["Проверка версии и полей"]
    Preflight --> TestCRM["Тестовая CRM"]
    TestCRM --> ReadBack["Повторное чтение и apply_lead"]
    ReadBack --> GanttDB
    Book["Google Sheets · экспорт или локальная копия XLSX"] --> Parse["installation.snapshot / watch"]
    Parse --> Rows[(installation_rows)]
    Parse --> Plans[(installation_snapshots)]
    Rows --> Report["installation.report · Decimal"]
    Plans --> Report
    Report --> API["GET /installation/report · доступ к аналитике"]
    API --> UI["Дашборд, Проекты, Data"]
    UI --> Edit["PATCH /installation/projects/{key} · доступ к аналитике, CSRF, version"]
    Edit --> Rows
```

По ADR-0085 тестовые бригады по умолчанию видны и учитываются в занятости.
ПЛАН исключён из счётчиков. В ответе timeline поле move_crew_ids ограничивает
цели переноса для каждой полосы. Сервер повторно проверяет привязку при POST.
У работы без бригады допустима также её собственная строка ПЛАН. Внутри
строки меняется только дата начала. Для монтажа это ПЛАН (М), для бетона
и допработ по бетону — ПЛАН (Б), для допработ монтажа — ПЛАН (Д).
Снять назначение перетаскиванием в ПЛАН нельзя.
Для монтажа, бетона, трёх допработ и дополнительного бетона выбираются свои
поля даты и назначения по kind и seq. При изменении длительности (ADR-0087) сервер принимает последний день или число дней, проверяет версию и записывает в amoCRM только длительность. Начало и бригада сохраняются.

Бригады используют прежний признак hidden. Привязки не удаляются. Экран перечитывает график каждые 120 секунд. По ADR-0088 переносы доступны создателю, администраторам и менеджерам проектов.
Профиль gantt-live подключает отдельный процесс записи к существующей интеграции.
Без процесса записи веб-API оставляет график в режиме просмотра. Отдельная интеграция для тестовых переносов, фактическую дату нельзя менять. Обычный опрос остаётся источником входящих обновлений.

Аналитика включается отдельно на клиенте и сервере. Выгрузка доступна только для чтения. Локальный процесс watch раз в минуту проверяет обновления и закрытые месяцы по America/New_York. При отсутствии процесса создание пропущенных месяцев выполняет чтение отчёта. Клиент обновляет показатели раз в две минуты, пока нет открытого диалога. Ручные изменения остаются в локальной БД.

[Режимы запуска и проверка](installation-local.md)

### Комментарии сделки · ADR-0089

Карточка отдельно читает и сохраняет три комментария через
`GET/PATCH /gantt/works/{work_id}/comments`. API передаёт сессию и при
записи CSRF через Unix-сокет в gantt-writer. Writer находит сделку по работе,
проверяет доступ и сверяет изменяемые поля с CRM до и после PATCH.
Общие комментарии читаются напрямую, без хранения в снимке Ганта.

### История Ганта · ADR-0093

- Изолированный gantt-writer перед отправкой PATCH сохраняет попытку в отдельной транзакции.
  После контрольного GET он подтверждает её вместе с обновлением снимка. Прокси повторно
  запись не создаёт. Правки настроек фиксируются при commit запроса к settings_router.
- app.amo.refresh после обновления снимков запускает history_sync каждые 120 секунд.
  Запрашивает события полей сделок, отбирает известные сделки в воронках Ганта и
  сопоставляет с локальными операциями. Первая загрузка охватывает семь суток.
  Последующие окна имеют перекрытие десять минут и задержку в минуту для подтверждения записи.
  Ошибка не продвигает курсор и не отключает основной цикл обновления.
- GET /gantt/history вычисляет сводку по фильтрам за период до 366 дней.
  Журнал, история сделки и сводка доступны только администратору и создателю (ADR-0094).
  Часовой пояс America/New_York. См. [правила подсчёта](gantt-change-history.md).

## Локальные выгрузки · ADR-0068

Пользователь с доступом к аналитике вызывает GET /installation/export.xlsx. Backend читает один согласованный снимок всех лет, применяет ручные поправки и формирует файл с денежными значениями в USD. Экранные фильтры не передаются. Ответ имеет Cache-Control private, no-store. Импорт и получение набора для выгрузки используют общий ключ блокировки. Формирование XLSX выполняется после снятия блокировки.

Для выгрузки Ганта служит отдельная локальная команда app.gantt.scripts.export_workbook. Она читает только лист Data переданной книги, не вызывает backfill и не соединяется с CRM. Режим не меняет существующую политику регулярного онлайн-опроса.

## Прямая синхронизация аналитики с amoCRM · ADR-0069

Локальный процесс app.installation.crm читает через SSH tech только необходимые поля, используя GET-клиент в контейнере measurements-worker. Входом служат три воронки и сохранённые ID. Внешние системы в этом режиме доступны только для чтения. База хранит историю, планы и ручные поля. Google Sheets и n8n остаются внешними потребителями и не участвуют в обновлении нового реестра. См. [запуск и соответствие полей](installation-local.md).

## Расходы монтажа · ADR-0070

Воркер читает дополнительные числовые поля в source.crm_costs основной сделки. Сервер определяет источник каждой суммы в installation.report.accounting_controls, а также использует его для запрета ручной записи поверх действующего значения CRM. Отчёты и XLSX используют общий project(). Во внешних системах данные не меняются.

ADR-0071 заменяет приоритет ADR-0070. В installation.report правило accounting_controls общее для расчёта отчёта и проверки правки. CRM заполняет только расходы без соответствующего ключа в source и edits.

ADR-0072. POST /installation/projects/manual создаёт независимую работу. Правки проходят через общий PATCH, отчёты и XLSX используют стандартный расчёт.

ADR-0073. installation.report.period формирует для месяца и года stats и types без бетона, combined с бетоном, concrete отдельно. Переключатель хранится в sessionStorage. Параметр include_concrete выбирает итоги XLSX, детализация остаётся полной.

## События amoCRM · ADR-0076

Мост KZ → n8n → внутренний процесс crm-events → очередь PostgreSQL.
Один обработчик перечитывает сделки через GET и применяет правила Ганта и
аналитики в одной транзакции. При пропуске уведомлений тот же процесс раз в 15 секунд
читает изменения воронок Ганта по updated_at с перекрытием 10 секунд (ADR-0101).
Полная сверка выполняется каждые пять минут. После конфликта редактор может вызвать
POST /gantt/works/{work_id}/refresh через API и writer для повторного GET сделки из
amoCRM и обновления локального снимка без повторения переноса.
Открытые страницы отслеживают /gantt/revision и /installation/revision с теми
же правами, что и соответствующие разделы. Публикация и переносы описаны в ADR-0088.

### Motorized (ADR-0077)

Полная сверка и вебхуки ведут отдельную строку `id:<lead_id>_motorized` в installation_rows.
В source хранятся motor_status, даты основного монтажа, L (785211 либо 785217),
Q (785219 для материалов Z), crm_costs.AB (785221). Правки edits приоритетны.
При отмене motor_disabled и pending исключают строку из реестра и итогов с сохранением истории.

### Сверка реестра (ADR-0078)

installation_snapshots.raw_rows.crm_routes содержит пары [pipeline_id, status_id]
по строковым ID сделок. Список пермитов показывает активную воронку 8740498.
Совпадения с реестром сравниваются по номеру без начального # и внешних пробелов,
включая историю. Условия расчёта месяца не меняются.

### Прочие расходы отдела (ADR-0079)

Сводка отделяет месячные строки other:YYYY-MM от проектов с типом «Прочее».
Для расходов отдела база процентов — общая выручка месяца или года в выбранном режиме учёта бетона.

### Корзина монтажа (ADR-0080)

У удалённой пользователем работы installation_rows.active=false и source.deleted_at
содержит время удаления. Работа синхронизируется по ID в фоне и не попадает в отчёт.
Восстановление удаляет отметку и активирует работу с прежними правками.

В CI резервный запуск PostgreSQL 17 с pgvector из пакетов PGDG описан в ADR-0081.
Тестовая БД остаётся на одноразовой машине GitHub Actions.

### Поступления монтажных работ (ADR-0082)

Новые работы из CRM сохраняют в source.received_at время первого поступления (UTC).
Полный ключ работы из raw_rows.feed отделяет исходный импорт от поступлений без метки.
API возвращает origin_queue для фильтрации. Даты и суммы отчёта не зависят от времени поступления.
