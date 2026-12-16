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

    subgraph Templates["2а. Шаблоны проектов (admin)"]
        AdminUI[UI: admin CRUD шаблонов] --> TemplateDB[(ProjectTemplate / ProjectTemplateItem)]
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

    SessionDB -.->|require_measurements_access: только admin, ADR-0055| MeasAPI
    SessionDB -.->|get_current_user / require_role| Ingestion
    SessionDB -.->|require_role admin| Templates
    SessionDB -.->|get_current_user / require_role| Project
    SessionDB -.->|get_current_user / require_role| Allocation
    SessionDB -.->|get_current_user / require_role| OrderGen
```

## Границы модулей

- **Auth** — Google Workspace OIDC (authorization code + PKCE), сессии в БД
  (`UserSession`), не JWT — см. `docs/decisions/0024-authentication-authorization.md`.
  Единственный источник identity/роли для всех остальных модулей.
- **Ingestion** — единственное место, где решения принимает LLM без гарантии
  правильности; поэтому всегда с человеческим ревью перед записью в `Price`.
- **Templates** — справочные данные (кто может создавать/редактировать шаблоны —
  `admin`, как `Supplier`/`Material`), применяются только опционально в момент
  создания `Project`, не архитектурная часть модуля 2. См.
  `docs/decisions/0032-project-templates.md`.
- **Allocation** — детерминированный сервис, без вызовов LLM. См. ADR по алгоритму.
- **Order generation** — чистая шаблонизация, без бизнес-логики.

Все бизнес-роутеры защищены на уровне `APIRouter(dependencies=[...])`
(ADR-0024 §5). Матрица прав — ADR-0055: `get_current_user` (любая роль) у
`project`/`allocation`/`order`/`purchase_record`/`supplier`/`material`/
`price` (CRUD)/`price_ingestion`/`template` и у чтения `/categories`;
`require_role("admin")` у `price_matrix` (`/prices/matrix`, `/prices/history`),
изменения `/categories` (`category.admin_router`) и `/users`. `category` (`/categories`) — справочник категорий материала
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
  пары с источником). Admin-роутер `app/api/price_matrix.py` (ADR-0055),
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
  `require_measurements_access` — с ADR-0055 только активный `admin`; гранты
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
  пиксельной высоты столбиков графика. Пункт меню показывается по
  `GET /measurements/access` (`useMeasurementsAccess`), а не по роли
  (`docs/ui-reference.md` §9).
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

## Автоматическая поставка · ADR-0074

GitHub Actions проверяет ветки. Сервер сверяет результат push в main с SHA,
собирает Docker-образы и обновляет изменённые сервисы. Миграции и изменения
Compose требуют ручного выпуска. [Управление и откат](../deploy/README.md).

## Связанные документы

- Данные: `docs/data-model.md`
- Решения: `docs/decisions/`
- Термины: `docs/glossary.md`
