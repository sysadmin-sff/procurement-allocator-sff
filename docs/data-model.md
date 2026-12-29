# Модель данных

```mermaid
erDiagram
    Supplier ||--o{ Price : "предлагает"
    Supplier ||--o{ SupplierMaterialAlias : "называет по-своему"
    Supplier ||--o{ PriceListImport : "прайс от"
    Supplier ||--o{ Office : "имеет офисы"
    Supplier ||--o{ SupplierContact : "имеет контакты"
    Office ||--o{ SupplierContact : "опционально группирует"
    Category ||--o{ Material : "классифицирует"
    Material ||--o{ Price : "имеет цену у"
    Material ||--o{ SupplierMaterialAlias : "известен как"
    Material ||--o{ ProjectItem : "используется в"
    Material ||--o{ PriceListEntry : "сопоставлена со строкой"
    PriceListImport ||--o{ PriceListEntry : "содержит строки"
    PriceListImport ||--o{ Price : "источник цены"
    Project ||--o{ ProjectItem : "содержит"
    Project ||--o{ AllocationRun : "рассчитывается"
    AllocationRun ||--o{ AllocationLine : "состоит из"
    Project ||--o{ Order : "порождает"
    Order ||--o{ OrderItem : "содержит"
    Supplier ||--o{ Order : "получает"
    Project ||--o{ PurchaseRecord : "фактически закупает"
    Supplier ||--o{ PurchaseRecord : "продаёт по факту"
    Material ||--o{ PurchaseRecord : "опционально аннотирована как"
    User ||--o{ UserSession : "имеет сессии"
    User ||--o{ Project : "создал"
    User ||--o{ Order : "создал"
    User ||--o{ PurchaseRecord : "внёс"
    User ||--o{ AllocationLine : "переопределил"
    ProjectTemplate ||--o{ ProjectTemplateItem : "содержит"
    Material ||--o{ ProjectTemplateItem : "используется в шаблоне"

    Supplier {
        uuid id
        string name
        string short_name "ручное сокращение для компактных таблиц, ADR-0017"
        string currency
        json delivery_policy
        string website
        string region
        string catalog_link
        string status "свободный текст, не enum"
        string payment_terms "NET 30 и т.п.; отдельно от delivery_policy"
        string portal_url
        string comments
        boolean is_active_for_allocation "admin-флаг участия в ILP-расчёте, default true, ADR-0041"
    }
    Office {
        uuid id
        uuid supplier_id
        string address
        string region "может быть шире одного адреса"
    }
    SupplierContact {
        uuid id
        uuid supplier_id
        uuid office_id "nullable"
        string name
        string role
        string phone
        string email
    }
    Category {
        uuid id
        string name "уникальное"
        string sku_prefix "уникальный, неизменяем после создания, ADR-0034 п.5"
        bool requires_single_supplier "драйвер строгой группировки солвера, заменяет STRICT_CATEGORIES, ADR-0034"
        int next_sku_number "атомарный счётчик для автогенерации internal_sku, ADR-0034 п.4"
        datetime created_at
    }
    Material {
        uuid id
        string internal_sku "уникальный, канонический, генерируется сервером — ADR-0034 п.4/п.7"
        string canonical_name
        uuid category_id "FK -> Category, not null, заменяет старую строковую колонку category — ADR-0034"
        string unit
        vector embedding "pgvector(1536), nullable — эмбеддинг canonical_name+attributes, ADR-0019"
    }
    SupplierMaterialAlias {
        uuid supplier_id
        uuid material_id
        string supplier_sku
        string supplier_raw_name
    }
    PriceListImport {
        uuid id
        uuid supplier_id
        string file_ref
        datetime uploaded_at
        string status "pending_review/approved/rejected"
        datetime parsed_by_ai_at
    }
    PriceListEntry {
        uuid id
        uuid import_id
        string supplier_raw_name
        string supplier_sku
        uuid matched_material_id "nullable — новый материал?"
        decimal confidence
        decimal price
        string currency
        int availability
        int min_order_qty
        string action "match/new/skip, NULL = не решено — заполняется на ревью, ADR-0019"
        string suggested_internal_sku "nullable, черновой SKU от LLM для action=new, ADR-0020"
        json possible_duplicate_of "nullable, id других PriceListEntry этого импорта — вероятные дубли, ADR-0020"
        string processing_status "nullable, 'failed' = matching не смог обработать строку (retry исчерпан), ADR-0022"
    }
    Price {
        uuid material_id
        uuid supplier_id
        decimal price
        string currency
        int availability
        int min_order_qty "nullable — минимум заказа у этой пары (материал, поставщик), см. ADR-0045"
        date valid_from
        date valid_to
        uuid source_import_id "nullable"
    }
    Project {
        uuid id
        string title
        string status "draft/calculated/ordered/completed, см. ADR-0011"
        uuid created_by_user_id "nullable, FK -> User, см. ADR-0024 §6"
    }
    ProjectItem {
        uuid project_id
        uuid material_id
        int quantity
    }
    AllocationRun {
        uuid id
        uuid project_id
        datetime created_at
        string algorithm_version
        string status "ok/infeasible, см. ADR-0003"
        json orphaned_materials "недостижимые материалы, см. ADR-0002"
        json supplier_summaries "сводка по каждому задействованному поставщику, см. ADR-0002/ADR-0006"
        json split_categories "строгие категории, разбитые между поставщиками, см. ADR-0028"
    }
    AllocationLine {
        uuid allocation_run_id
        uuid material_id
        uuid supplier_id
        int quantity
        int needed_quantity "nullable — исходная потребность, когда MOQ выбранного поставщика создал излишек; NULL = MOQ не действовал, см. ADR-0045"
        decimal unit_price
        uuid overridden_via_order_item_id "nullable, FK -> OrderItem — добавлено сверх исходной диаграммы, см. ADR-0014"
        uuid overridden_by_user_id "nullable, FK -> User, см. ADR-0024 §6"
    }
    Order {
        uuid id
        uuid project_id
        uuid supplier_id
        string status
        decimal delivery_fee
        uuid created_by_user_id "nullable, FK -> User, см. ADR-0024 §6"
    }
    OrderItem {
        uuid order_id
        uuid material_id
        int quantity
        int needed_quantity "nullable — перенесено из AllocationLine.needed_quantity, см. ADR-0045"
        decimal quoted_price
        decimal received_price "nullable — первый ответ поставщика, до торга"
        int received_quantity "nullable — количество из первого ответа, см. ADR-0039"
        decimal confirmed_price "nullable — финальная договорённость"
        datetime confirmed_at "nullable"
        datetime declined_at "nullable — поставщик не может выполнить позицию"
        string decline_reason "nullable, свободный текст"
    }
    PurchaseRecord {
        uuid id
        uuid project_id
        uuid supplier_id
        string raw_description "свободный текст, не обязан матчиться на Material"
        int quantity
        decimal unit_price
        uuid material_id "nullable — опциональная ручная аннотация"
        uuid created_by_user_id "nullable, FK -> User, см. ADR-0024 §6"
        datetime created_at
    }
    User {
        uuid id
        string google_sub "nullable — заполняется при первом логине, ADR-0024"
        string email "уникальность через ix_users_email"
        string name "nullable"
        string role "Роль отдела, ADR-0075"
        bool is_active
        datetime last_login_at "nullable"
        datetime created_at
    }
    UserSession {
        uuid id
        uuid user_id
        string csrf_token
        datetime created_at
        datetime expires_at
        datetime last_seen_at
    }
    ProjectTemplate {
        uuid id
        string name "уникальное, ориентир выбора в UI"
        datetime created_at
    }
    ProjectTemplateItem {
        uuid id
        uuid template_id "FK -> ProjectTemplate, ON DELETE CASCADE"
        uuid material_id "FK -> Material, ON DELETE CASCADE; уникально вместе с template_id"
    }
```

Правило, которое нельзя нарушать без ADR: `Material.internal_sku` — единственный источник истины
об идентичности материала. `SupplierMaterialAlias` — единственное место, где допустимы
дублирующиеся/расходящиеся названия.

`PriceListImport`/`PriceListEntry` добавлены сверх исходной диаграммы — см. `docs/decisions/0001-price-list-import-table.md`.
`PriceListEntry` — черновые строки на ревью (до аппрува, не пишутся в `Price` напрямую).

`PriceListEntry.suggested_internal_sku`/`possible_duplicate_of` добавлены
сверх исходной диаграммы — см. `docs/decisions/0020-price-list-entry-review-state-persistence.md`.
Записываются один раз при создании импорта (черновик SKU от LLM для
`action="new"`, список вероятных дублей внутри того же импорта) и не
пересчитываются при последующем `apply` — снимок состояния на момент
ИИ-анализа, не текущий статус вопроса. Персистентны намеренно: `GET`
и `POST` читают их из одних и тех же колонок через один рендерер, чтобы
обновление страницы посреди ревью не теряло эти подсказки (тот же принцип
"не терять на reload то, что нужно для решения", что ADR-0004 уже применил
к клиентскому черновику проекта).

`PriceListEntryOut.current_active_price` (только API-схема ответа, не
колонка БД и не поле `PriceListEntry`) — см.
`docs/decisions/0040-price-list-review-current-price-comparison.md`.
Вычисляется на каждый рендер `_entry_out` join'ом на активную `Price`
(`material_id = matched_material_id`, `supplier_id =
price_list_import.supplier_id`, `valid_to IS NULL`) — живое состояние
каталога на момент чтения, не снимок момента ИИ-анализа (в отличие от
`suggested_internal_sku`/`possible_duplicate_of` ниже). `NULL`, если
`matched_material_id IS NULL` либо для этого поставщика ещё не было
активной цены на этот материал.

`PriceListEntry.processing_status` добавлено сверх исходной диаграммы —
см. `docs/decisions/0022-price-list-matching-dedup-and-concurrency.md`.
Отдельно от `action`: `action` — решение пользователя на экране ревью
(ещё не принято/принято), `processing_status` — смогла ли система в
принципе произвести решение для этой строки. `NULL` = обработано
нормально, `"failed"` = retry на `openai.RateLimitError` исчерпан для
этой строки при матчинге — raw-поля (`supplier_raw_name`/`price`/...)
заполнены как обычно, matching-поля (`matched_material_id`/`confidence`/
`reasoning`/`suggested_internal_sku`) остаются `NULL`. Не роняет весь
импорт — только эта строка помечена, остальные обрабатываются нормально.

`Material.embedding` добавлено сверх исходной диаграммы — см.
`docs/decisions/0019-price-list-ingestion-matching.md`. pgvector-расширение
Postgres, колонка `vector(1536)`, эмбеддинг `text-embedding-3-small` от
`canonical_name` + сериализованных `attributes`. `NULL` до бэкафилла
(`backend/app/scripts/backfill_material_embeddings.py`) или при сбое
embeddings API на `POST`/`PUT /materials` (graceful degradation — сбой
внешнего API не блокирует ручной CRUD). Используется только для векторного
поиска top-K кандидатов при матчинге строк прайс-листа
(`backend/app/price_ingestion/candidates.py`) — материалы с `embedding IS
NULL` естественно исключаются из результатов поиска, это деградация
полноты поиска, не ошибка.

`AllocationRun.orphaned_materials` добавлено сверх исходной диаграммы — см.
`docs/decisions/0002-supplier-allocation-algorithm.md`. Список материалов проекта,
недостижимых ни у одного поставщика в нужном количестве; чисто информационный для UI,
не участвует в дальнейших расчётах.

`AllocationRun.status` добавлено сверх исходной диаграммы — см.
`docs/decisions/0003-infeasible-allocation-status.md`. `"ok"` — модель решена;
`"infeasible"` — ILP-модель невыполнима целиком (например, `per_order_min_amount`
единственного поставщика материала не достигается) или на входе солвера не осталось
материалов после предобработки; `lines`/`supplier_summaries` в этом случае пустые,
но `AllocationRun` всё равно создаётся и сохраняется — попытка расчёта не теряется.

`AllocationRun.split_categories` добавлено сверх исходной диаграммы — см.
`docs/decisions/0028-strict-category-supplier-grouping.md`. Список строгих
категорий (`Doors`/`Gutter`/`Profil`/`Mesh`/`Roof panels`), фактически
оказавшихся разбитыми между более чем одним поставщиком в текущем
состоянии строк проекта. Солвер группирует эти категории только мягко —
штрафом в целевой функции, не hard-ограничением — поэтому разброс возможен и
не является признаком ошибки; поле чисто информационное для UI-предупреждения,
не участвует в дальнейших расчётах. Пересчитывается после `run_allocation()` и
после каждого `override_allocation_line_supplier()`, той же точкой, что
`supplier_summaries` (ADR-0006 §4).

**`STRICT_CATEGORIES` (константа кода `backend/app/allocation/solver.py`)
заменена сущностью `Category.requires_single_supplier` (колонка БД) — см.
`docs/decisions/0034-material-category-entity-and-sku-autogeneration.md`.**
Ни солвер (`solver.py::materials_by_category`), ни `service.py::_compute_split_categories`
больше не читают хардкод-множество имён категорий — оба джойнят
`Material.category_id -> Category.requires_single_supplier`, один и тот же
способ для обоих call site. `Material.category` (свободная строка) заменена
на `category_id` (FK, `not null`) — уникальность/написание категории теперь
гарантированы на уровне БД (`Category.name` уникально), а не свободным
текстом при импорте. `internal_sku` для новых материалов не вводится
вручную — выдаётся атомарно из `Category.next_sku_number` в момент создания
(`app/services/material_sku.py::generate_next_sku`, общая для
`POST /materials` и для флоу "новый материал" на экране ревью прайс-листа,
ADR-0034 §4/§7).

`Office`/`SupplierContact` добавлены сверх исходной диаграммы, новые поля на `Supplier`
(`website`, `region`, `catalog_link`, `status`, `payment_terms`, `portal_url`, `comments`) —
см. `docs/decisions/0010-supplier-directory-expansion.md`. `Supplier.short_name` (nullable,
свободный текст) добавлено отдельно, см. `docs/decisions/0017-supplier-short-name.md` —
используется только в шапке таблиц `PriceComparisonPage` (ADR-0016), с fallback на `name`.
Все справочные поля, ни одно не читается
ILP-солвером — поля `Supplier`, влияющие на расчёт: `delivery_policy` (условия доставки) и
`is_active_for_allocation` (административный gate участия, см. ниже).
`SupplierContact.office_id` nullable и удаление `Office` переводит `office_id` его контактов
в `NULL` (не блокирует и не каскадит удаление контактов) — офис не обязателен для контакта.
`SupplierContact.supplier_id` — намеренная денормализация поверх `office_id → Office.supplier_id`,
не выводится через join, чтобы "все контакты поставщика" не зависело от наличия office_id.

`Supplier.is_active_for_allocation` (`BOOLEAN NOT NULL DEFAULT true`) — см.
`docs/decisions/0041-supplier-active-for-allocation-flag.md`. Административный переключатель,
отдельный от `status` (который остаётся свободнотекстовой заметкой, не машинным флагом).
`run_allocation` (`backend/app/allocation/service.py`) фильтрует кандидатов-поставщиков по этому
полю сразу после того, как собрал их из активных `Price` — поставщик без флага не попадает в
`AllocationInput.suppliers`, даже если у него есть актуальная цена. Не ретроактивно: смена флага
не меняет уже существующие `AllocationLine`/`Order`, только будущие вызовы `run_allocation`.

`PurchaseRecord` добавлена сверх исходной диаграммы — см.
`docs/decisions/0008-actual-purchase-record.md`. Журнал того, что реально
закупили, независимый от `Order`/`AllocationLine`: `raw_description` — как
сотрудник видит название у поставщика, не обязан матчиться на
`Material.canonical_name`/`SupplierMaterialAlias`; `supplier_id` может не
совпадать с поставщиком, для которого позиция планировалась; `material_id`
опционален и не участвует в расчётах, чисто ручная аннотация. Привязка —
на уровне `Project`, не `Order`/`AllocationLine` (запись может относиться к
поставщику, для которого в проекте вообще не создавался `Order`). Итоги
(`purchased_total` по проекту и по поставщику) сравниваются с
`Order.total_amount` — снимком на момент отправки, не с живым
`SupplierAllocationSummaryOut` — и равны `NULL`, если для
project/supplier ещё нет ни одного `Order` (нет базы для сравнения, не
ноль). Автоматическое сопоставление строк плана и факта по тексту — не
проектируется, экран показывает оба списка для визуальной сверки
человеком.

`Project.status` — добавлено сверх исходной диаграммы, см.
`docs/decisions/0011-project-status-lifecycle.md`. `draft → calculated →
ordered → completed`. Первые три перехода — автоматические, побочный
эффект `run_allocation()`/`create_orders_for_run()` (по наличию
`AllocationRun.status == "ok"` / `Order` для проекта, не по отдельному
действию пользователя). Только `AllocationRun` со статусом `"ok"` двигает
статус — `"infeasible"` не меняет его никогда, даже если это единственный
прогон у проекта. Повторный успешный расчёт на уже `ordered` проекте
откатывает статус в `calculated`. `ordered → completed` — единственный
ручной переход (кнопка «Завершить проект»), `completed` финален, без
обратного перехода.

`User`/`UserSession` добавлены сверх исходной диаграммы — см.
`docs/decisions/0024-authentication-authorization.md` (Google Workspace OIDC).
`User.google_sub` nullable только для строк, которые администратор
предсоздал по email до первого логина этого человека (bootstrap-кейс) —
заполняется при первом успешном логине и дальше используется как основной
ключ поиска (email в Workspace может смениться, `sub` — нет). Уникальность
`google_sub` обеспечена частичным индексом (`WHERE google_sub IS NOT NULL`),
а не обычным unique-constraint, именно из-за множественных `NULL` у
непровизионированных строк. `User.email` уникален через `ix_users_email`.
User.role хранит admin, employee (закупки), accountant, project_manager или gantt_viewer (только просмотр Ганта, ADR-0092).
Роль superadmin вычисляется только для адреса создателя, в БД остаётся admin (ADR-0075).
Записи `UserSession` при логауте удаляются физически, а не помечаются
флагом — история сессий не несёт продуктовой ценности, в отличие от
`Price`/`User`, где soft-состояние осмысленно.

`Project.created_by_user_id`, `Order.created_by_user_id`,
`PurchaseRecord.created_by_user_id`, `AllocationLine.overridden_by_user_id`
добавлены сверх исходной диаграммы — см. `docs/decisions/0024-authentication-authorization.md`
§6. Все четыре — nullable FK на `User`: nullable ради строк, созданных до
внедрения ADR-0024, для новых записей всегда заполняются из
`Depends(get_current_user)` на момент записи. `Project.created_by_user_id`
заменяет прежнюю строковую колонку `Project.created_by` (`String(255)`),
которую ни один вызывающий код фактически не заполнял, — не сосуществует
с ней, одна миграция дропает старую колонку и добавляет новую.
`AllocationLine.overridden_by_user_id` заполняется в
`override_allocation_line_supplier()` независимо от того, вызван ли он
напрямую (обычный ручной override) или из `replace_and_sync_order()`
(find-replacement-флоу, ADR-0014) — оба пути делегируют в одну и ту же
функцию, поэтому одно место присвоения покрывает оба сценария.

`ProjectTemplate`/`ProjectTemplateItem` добавлены сверх исходной
диаграммы — см. `docs/decisions/0032-project-templates.md`. Именованный
набор материалов, который админ готовит заранее, чтобы сотрудник мог
подставить его целиком при создании проекта (`POST /projects`,
опциональный `template_id`) — все позиции подставляются с `quantity=1`,
сотрудник правит количество вручную после применения.
`ProjectTemplateItem` намеренно без поля `quantity` — единственное
осмысленное значение всегда `1`, хранение константы не несёт информации
(см. ADR-0032 §1). Материал может входить в один шаблон более одного
раза — уникальный индекс `(template_id, material_id)` снят
(см. ADR-0038); каждое добавление — независимая строка, фронтенд
подсвечивает повторяющиеся `material_id` как дубль, решение "оставить
оба или убрать один" — за человеком. `ProjectTemplateItem.material_id`
— `ON DELETE CASCADE`, не блокирующая связь: удаление `Material` тихо
убирает соответствующую позицию из шаблона, сам `ProjectTemplate`
остаётся (шаблон — UX-удобство, не исторический документ вроде `Price`/
`ProjectItem`). `ProjectItem`, созданные из шаблона, ничем не отличаются
от добавленных вручную — нет обратной ссылки на `ProjectTemplate`
(`ProjectItem.source_template_id` сознательно отложено, см. ADR-0032 §5).

`Price.min_order_qty` — минимальное количество заказа на связке
(материал, поставщик), используется в расчёте аллокации с ADR-0045 (до
этого присутствовало в схеме с ADR-0019, но солвер его не читал). `NULL`
= минимум не задан, солвер трактует это как MOQ=1 (нейтральное значение,
не создающее излишка для любой потребности ≥ 1). Единица измерения
`min_order_qty` принимается равной единице измерения `Price`/
`ProjectItem.quantity` для той же пары (материал, поставщик) — это
допущение, не проверяемое кодом (нет отдельного поля "единица MOQ"): если
парсер прайс-листа извлечёт MOQ в другой единице (например, "мин. заказ:
1 паллета" при единице материала "шт."), оно будет неверно интерпретировано
как число штук. Наследуется при реимпорте прайса (`_apply_match`), если
новая выгрузка не упоминает MOQ в строке — симметрично тому, как
`version_price()` уже наследует его для остальных путей записи `Price`.

`AllocationLine.needed_quantity`/`OrderItem.needed_quantity` добавлены
сверх исходной диаграммы ADR-0045, по прецеденту `received_quantity`
(ADR-0039): `NULL` = нет особого случая (MOQ выбранного поставщика не
создал излишка, `quantity` равен исходной потребности), заполнено =
исходная потребность материала на момент расчёта, когда она ниже
`quantity` (реально заказываемого количества) из-за MOQ. `OrderItem.
needed_quantity` переносится из `AllocationLine.needed_quantity` при
создании `Order` без изменений — отдельная колонка, не вычисляемое поле,
потому что `OrderItem` переживает конкретный `AllocationRun`, из которого
он создан. Строго внутреннее поле: видно на `AllocationResultPage`/
`OrderDetailPage`, никогда не попадает в исходящий поставщику текст
ордера (`buildOrderText`/`buildTargetPriceOrderText`).

## Локальная база пилота PM (ADR-0090)

```mermaid
erDiagram
    pm_snapshot ||--|{ pm_task : contains
    pm_task }o--o{ pm_note : "notes by task id"
```

SQLite вне основного PostgreSQL. Ключ среза stop — конец интервала в секундах
UTC, не включается в выборку. start включается. channels хранит агрегаты по PM,
missing — недоступные задачи из истории передач. Ключ задачи — (stop, id),
payload содержит ID сущности, вид задачи, сроки, события и признак результата.
Тексты задач, почты, SMS и телефоны не сохраняются. pm_note — добавляемые
вручную заметки по ID задачи, переживают обновление срезов (ADR-0091), с автором
и временем UTC. pm_sync — одна строка с временем и итогом последней попытки.
Повторная загрузка того же stop пропускается, хранятся три последних среза.
Проценты вычисляются при чтении. На сервере файл лежит на томе pm_data
(`PM_DB_PATH`), локально — в профиле Windows. Таблица пилота pm_review
переносится в pm_note при первом открытии.

По ADR-0095 channels.daily хранит счётчики по дню ET внутри каждого PM.
По ADR-0096 дневные счётчики линий дополнены статусами и списками peers с индексами разных номеров назначения внутри одного среза. В отчёт попадает только количество уникальных номеров.
pm_verdict хранит последовательность решений (seq), вид (kind), номер события
или цепочку сроков задачи (ref), PM, дату срока, действие, основание, автора и время UTC.
Последняя запись по паре kind и ref определяет решение. Отмена сохраняет историю.
Журнал хранится независимо от трёх срезов.

По ADR-0097 pm_observation хранит до 35 календарных дней в SQLite. Ключ day
задаётся по Флориде, at хранит время запуска, payload содержит состояние
сделок, ID и сроки открытых задач, категории тем, сигналы и рекомендации.
Исходные тексты не сохраняются. pm_observer_attempt хранит статус последней
попытки. Сравнение по ID вычисляется при чтении только для соседних дат.

ADR-0098 добавляет pm_ai_review с уникальной парой (day, lead), временем
анализа и JSON результата. Вместе с рекомендацией хранятся модель и подписи
использованных источников. Внешний ключ на pm_observation удаляет разбор
при ротации среза. Входные фрагменты задач и заметок не сохраняются.

### История ИИ-анализа PM (ADR-0099)

В SQLite PM таблица pm_ai_run хранит состояние запуска, время, размер выборки
и выбывшие сделки. pm_ai_item хранит по ключу (run, lead) карточку, статус,
результат и последний успешный разбор этой сделки, включая пилот pm_ai_review.
При подготовке выборки остаются последние 35 запусков. Исходные фрагменты
заметок и задач в эти таблицы не записываются.

## Модуль «Замеры» (ADR-0051)

Таблицы с префиксом `measurements_`, ревизия `c4a7e19d2b60`. id из amoCRM — натуральные
ключи `BigInteger`. Жёстких FK между таблицами синхронизации нет (данные
приходят не по порядку); единственный FK на основную схему — из
`measurements_user_access` в `users`. Строковые перечисления — `String` с `CHECK`.

```mermaid
erDiagram
    User ||--o| MeasurementsUserAccess : "грант (CASCADE)"
    User ||--o{ MeasurementsUserAccess : "выдал (SET NULL)"
    MeasurementsLead ||..o{ MeasurementsVisit : "lead_id, без FK"
    MeasurementsLead ||..o{ MeasurementsAmoEvent : "lead_id, без FK"
    MeasurementsVisit ||..o{ MeasurementsAmoEvent : "entity_id задачи, без FK"
    MeasurementsLead ||..o{ MeasurementsResultAttribution : "производная"
    MeasurementsVisit ||..o| MeasurementsVisitOutcome : "производная, task_id"
    MeasurementsFieldValue ||..o{ MeasurementsLead : "site_visit_enum_id"

    MeasurementsLead {
        bigint lead_id PK
        bigint pipeline_id "nullable до первого снимка"
        bigint status_id
        bigint site_visit_enum_id "снимок поля 784029"
        string deal_number "снимок поля Deal Number, String(64)"
        numeric price "Numeric(12,3)"
        datetime amo_updated_at "upsert не откатывает назад"
        datetime deleted_at "ставит ночная сверка"
    }
    MeasurementsVisit {
        bigint task_id PK
        bigint lead_id
        bigint task_type_id
        string kind "primary/additional/legacy"
        bigint responsible_amo_user_id
        datetime scheduled_at "complete_till"
        bool is_all_day
        datetime completed_at "из task_completed"
        text result_text "API не отдаёт"
        datetime amo_created_at "классификация из нашей БД"
        datetime deleted_at
        string deleted_reason "deleted/retyped"
    }
    MeasurementsAmoEvent {
        string event_id PK
        string event_type
        string entity_type
        bigint entity_id
        bigint lead_id
        datetime occurred_at
        jsonb value_before
        jsonb value_after
    }
    MeasurementsFieldValue {
        bigint enum_id PK
        string label "обновляет синхронизация"
        bool visit_occurred "маппинг, синхронизация не трогает"
        string outcome_type "not_sold/completed/sold/declined"
        bool is_active
    }
    MeasurementsResultAttribution {
        uuid id PK
        string event_id "unique, nullable"
        bigint lead_id
        bigint task_id "nullable"
        string rule
        string deadline_source "history/current"
        bool is_effective
        int rule_version
    }
    MeasurementsVisitOutcome {
        bigint task_id PK "активный замер"
        bigint lead_id "индекс"
        string measurer_key "nullable, из measurer_map"
        date local_date "день NY, индекс"
        bigint group_task_id "основной замер группы"
        bool is_duplicate
        string result_source "funnel/site_visit"
        string funnel_outcome "produced/closed/not_held/no_data"
        string no_data_reason "window/never_in_measurements"
        string funnel_exit_event_id "событие, давшее исход"
        string site_visit_outcome "как outcome_type"
        int rule_version
    }
    MeasurementsUserAccess {
        uuid user_id PK
        uuid granted_by_user_id "nullable"
        datetime granted_at
    }
```

Ещё три таблицы без связей: `measurements_sync_state` (поток → watermark,
статусы, `heartbeat_at`, целочисленные `counters`), `measurements_amo_users`,
`measurements_pipeline_statuses` (составной PK `(pipeline_id, status_id)`:
статусы `142`/`143` есть в каждой воронке). У `measurements_pipeline_statuses` и
`measurements_amo_users` есть `missing_since`: синхронизация не удаляет строки,
пропавшие из ответа amo, а помечает их (ревизия `f2b9d6a41c83`).

- `measurements_amo_events` — только `INSERT ... ON CONFLICT DO NOTHING`.
  Хранятся типы: `custom_field_784029_value_changed`, `lead_status_changed`,
  `task_deadline_changed`, `task_deleted`, `task_completed`,
  `task_type_changed`. `text` задачи не хранится нигде.
- `measurements_result_attributions` полностью пересчитывается по сделке в одной
  транзакции. Правила: `cleared`, `same_or_past`, `early_entry`, `upcoming`,
  `late_decline`, `ambiguous_decline`, `snapshot_fallback`, `unmapped`, `no_visit`.
- Маппинг исходов задан только по `enum_id`; новый `enum_id` получает `NULL`
  (правило `unmapped`), пока его не сопоставят вручную.
- `measurements_visit_outcomes` (ADR-0053 §3, ревизия `a83d51c07e94`) — исход и
  группа дублей каждого активного замера. Пересчитывается вместе с атрибуциями
  по сделке, в одной транзакции (`attribution_store.recompute_lead`), функцией
  `outcomes.compute_outcomes`. Колонки исхода у всех замеров группы — исход
  группы: `funnel` — у основного замера, `site_visit` — действующий результат
  любого замера группы с наиболее поздним событием (ADR-0053, «Уточнения
  реализации»). Строк нет у удалённых и retyped замеров, у сделок из
  `excluded_lead_ids` и у сделок с `deleted_at`. Первичное заполнение и смена
  `rule_version` — скрипт `python -m app.measurements.scripts.recompute`;
  `outcomes_stale` в `/measurements/status` — строки со старой `rule_version`.

## Модуль «Гант» (ADR-0065)

Таблицы с префиксом `gantt_`, ревизии `3e5363033b50` (поверх `c7e2a9d40b15`) и
`8d41c6e2b9f7` (ключ секции).
id сделок и значений полей amo — натуральные ключи `BigInteger`. Жёсткие FK
только внутри справочников модуля (бригада → секция, привязка → бригада,
член группы → группа); работа ссылается на сделку и бригаду без FK к amo.
Миграция засевает секции «Бетон»/«Монтаж», три ПЛАН-строки, восемь групп
статусов с членами и строку настроек.

```mermaid
erDiagram
    GanttSection ||--o{ GanttCrew : "section_id (SET NULL)"
    GanttCrew ||--o{ GanttCrewBinding : "значения полей amo"
    GanttDeal ||--o{ GanttWork : "lead_id"
    GanttCrew ||--o{ GanttWork : "crew_id; NULL → ПЛАН-строка"
    GanttStatusGroup ||--o{ GanttStatusGroupMember : "CASCADE"

    GanttDeal {
        jsonb payment_statuses "ADR-0111, paid, waiting, unpaid, unset или unknown по номерам 1–5"
        jsonb payment_amounts "ADR-0113, суммы 1–5, budget, paid_in_full, finish и concrete_end в ISO, NULL до синхронизации"
        jsonb payment_notes "локальные comment, methodN, planN и paidN (ISO), N от 1 до 5, кэш _pm и _pm_checked, ADR-0120"
        bigint responsible_user_id "текущий ответственный amoCRM, nullable"
        bigint lead_id PK
        string deal_number
        bigint pipeline_id
        bigint status_id
        string region
        string materials_status
        jsonb raw "custom_fields_values"
        datetime amo_updated_at "upsert не откатывает назад"
        datetime deleted_at "is_deleted или сверка"
    }
    GanttWork {
        uuid id PK
        bigint lead_id "UNIQUE с kind, seq"
        string kind "mount/concrete/dop_mount/dop_concrete/shift_mount/shift_concrete"
        int seq "допмонтаж 1–3, перенос 1–2, остальные 0"
        uuid crew_id
        bigint crew_enum_id
        date start_date
        int days "календарные"
        string status_text "значение поля статуса"
        jsonb flags "incomplete/invalid_days"
        datetime removed_at "блок очищен в amo"
    }
    GanttSection {
        uuid id PK
        string name "UNIQUE, меняет админ"
        int sort
        string key "UNIQUE: mount/concrete — секции, куда синхронизация кладёт новые бригады"
    }
    GanttCrew {
        uuid id PK
        string name
        uuid section_id
        int sort
        string kind "crew/plan, прежний test равнозначен crew"
        string plan_for "mount/concrete/dop, только у plan"
        bool hidden
        bool needs_review "новая из amo"
    }
    GanttCrewBinding {
        bigint field_id PK
        bigint enum_id PK
        uuid crew_id
        string amo_label
        datetime missing_since "значение исчезло из amo"
    }
    GanttStatusGroup {
        uuid id PK
        string name
        string bg "#RRGGBB"
        string fg "#RRGGBB"
        int sort
        string role "normal/empty/other"
        bool hide_on_gantt
        bool show_in_legend
    }
    GanttStatusGroupMember {
        uuid id PK
        uuid group_id
        string status_norm "UNIQUE: статус в одной группе"
        string status_label
    }
```

Прочие таблицы:

- `gantt_status_values` — значения полей «Монтаж — Статус» / «Бетон — Статус»
  из amo (`field_id`, `enum_id`, `label`, `missing_since`); источник блока
  «Новые статусы из amo».
- `gantt_settings` — одна строка (`id = 1`): `show_overlaps`,
  `days_off` (JSONB, отсортированные даты YYYY-MM-DD для серой подсветки, ADR-0104),
  `no_concrete_values` (значения «Бетон — Партнёр», при которых бетонная
  работа не создаётся; применяется при следующем разборе сделки),
  `track_from` (date, 1-е число месяца, по умолчанию 2026-10-01): начало учёта —
  работы, закончившиеся раньше, не показываются и не считаются проблемами;
  в базе они остаются.
- `gantt_sync_state` — по потоку (`poll`, `reference`, `reconcile`, `worker`):
  watermark, последняя попытка/успех, статус, код HTTP, счётчики, heartbeat.
- `gantt_sync_log` — журнал циклов (источник, результат, длительность,
  сделок, изменённых работ, класс ошибки); хранится 30 дней.

### Журнал Ганта · ADR-0093

- `gantt_history` хранит локальную операцию (UUID) либо событие amoCRM
  (префикс источника, аккаунт и ID события). Время с часовым поясом, автор с
  пространством имён user или amo, имя на момент записи, источник, ID и номер сделки.
  Ссылки на пользователя и сделку логические, удаление работы не меняет журнал.
  В changes (JSONB) хранится список изменённых полей, вид работы, значения до и
  после, ID вариантов бригад. Для комментариев только факт заполнения и вид действия.
  Для настроек lead_id пустой. Состояния ok, pending, rejected, echo. У echo
  reflection ссылается на ID исходной операции. Индексы по времени и по сделке со временем.
- `gantt_history_cursor` хранит начало и конец успешно прочитанного интервала
  для аккаунта (одна строка id=1). Обновляется в транзакции с импортом событий.

## Аналитика отдела монтажа · ADR-0067

```mermaid
erDiagram
    installation_rows {
        text id PK
        jsonb source
        jsonb edits
        integer version
        boolean active
    }
    installation_snapshots {
        integer year PK
        jsonb plans
        timestamptz imported_at
        integer unmatched
        jsonb raw_rows
    }
```

Миграция d301e99bc157 после a7c3f1d2e8b4. Таблицы не требуют FK между собой. Год отчёта определяется по дате окончания в source.E. plans содержит 12 значений за год, выбранный в исходной книге. imported_at обозначает время импорта, актуальность первичных данных в CRM он не гарантирует. unmatched хранит число ID листа n8ndata, которым не соответствует заполненная строка проектов.

Ключи строк — id: с идентификатором источника, legacy: с хешем набора C/D/F/K/L для истории и other:YYYY-MM для прочих расходов. Месячная строка распознаётся по названию, один лишь тип «Прочее» недостаточен. Ключ истории меняется при изменении составных полей. Импорт отклоняет неоднозначность и потерю редактированной строки. При исчезновении обычной строки из снимка она становится неактивной. Транзакционная блокировка сериализует повторный импорт. Изменение source или edits увеличивает version. Источники и исправления не содержат производных итогов. Для обычных проектов edits ограничен колонками F, V, X, Z, AB, AD и AJ. Для other:YYYY-MM дополнительно разрешены C, D, E, G, K, L, M, O, Q, R, S и T. Название обязательно, дата E должна оставаться в соответствующем месяце. При расчёте эти значения имеют приоритет, включая явную очистку.

Расходы проекта равны V + X + Z + AB. Комиссия AD отображается отдельно. Прибыль равна выручке за вычетом расходов, в том числе для строки other без выручки. При нулевом знаменателе доля отсутствует. Месячная строка исключена из счётчика проектов.

## Состав снимка для выгрузки · ADR-0068

Миграция 43fc12ec7692 добавляет installation_snapshots.raw_rows (JSONB, допускает NULL для старых снимков). Ключ feed содержит исходные значения A–M листа n8ndata, unlinked — идентификаторы, не связанные с именованными проектами, incomplete — строки реестра без названия с исходными значениями или ID. Для более раннего снимка повторить импорт. При отсутствии данных API отказывается выдавать неполный отчёт. Поля отделены от финансовых итогов.

## Прямое чтение amoCRM · ADR-0069

Схема PostgreSQL прежняя. В installation_rows ключ id:<deal> относится к монтажу, id:<deal>_beton к бетону. В source признак pending означает редактируемый проект вне расчёта и итогов выгрузки, unavailable означает, что последнее чтение не подтвердило наличие записи. При сохранении ручных полей меняются edits и version. Отдельное включение в отчёт снимает pending под блокировкой после проверки номера, окончания и версии. В installation_snapshots.raw_rows отметка crm_at указывает время начала последнего успешного цикла, feed отражает исторический импорт книги.

## Расходы из amoCRM · ADR-0070

Объект source.crm_costs содержит V, X, AB, AD только у основной строки с прямой привязкой. Его отсутствие указывает на прежний снимок или отдельный тип строки. В ответе API origin_<колонка> отмечает автоматическую сумму, previous_<колонка> хранит прежнее значение при отличии. В локальной БД ручные поля и edits сохраняются. После их применения сервер подставляет доступные автоматические суммы перед расчётом итогов. В затраты входят V, X, Z и AB. AD выводится отдельно.

ADR-0071 и ADR-0108. В installation_rows.source у импортированных записей ключи V, X, Z, AB, AD присутствуют даже при JSON null. У новых записей CRM эти ключи отсутствуют. Для основных сделок с прямым ID и окончанием с 01.01.2026 null книги допускает подстановку из CRM при чтении. Явная очистка в edits сохраняет приоритет. Удаление null при переносе изменит исторические итоги.

installation_rows с ключом manual:<uuid> хранит текущие исходные поля в source без A и внешних ссылок. PATCH меняет source и version. Импорт книги сохраняет такие записи. Схема прежняя.

## Очередь уведомлений · ADR-0076

Таблица amo_refresh_jobs хранит lead_id как первичный ключ, generation для
событий, пришедших во время обработки, attempts и due_at для повторов.
После успешной транзакции обработанное поколение удаляется. Тела уведомлений
в таблице не сохраняются.

### Ремонт и Motorized (ADR-0077, ADR-0118)

Положительная цена ремонта из 785483 хранится в source.repair_cost
основной работы. В source.L остаётся исходный Structure Cost. Для ремонта
без постройки при чтении подставляются F = Repair и L = repair_cost.
При очистке поля синхронизация удаляет repair_cost. Если обе цены
положительны, work_records вычисляет cost_issue и pending для всех частей
с тем же ID сделки. Исходный признак подтверждения остаётся в БД.

По ADR-0116 положительная L у id:<deal> означает постройку, у _motorized
и _beton — стоимость соответствующей работы. Бетон требует постройки.
При чтении cost_issue и pending отмечают строки для проверки стоимости,
excluded исключает лишнюю основную строку из реестра. Эти вычисляемые
признаки не перезаписывают сохранённое подтверждение, source и edits.

Полная сверка и вебхуки ведут отдельную строку `id:<lead_id>_motorized` в installation_rows.
В source хранятся motor_status, даты основного монтажа, L (785217, при отсутствии 785211),
Q (785219 для материалов Z), crm_costs.AB (785221). Правки edits приоритетны.
При отмене motor_disabled и pending исключают строку из реестра и итогов с сохранением истории.

### Сверка реестра (ADR-0078)

installation_snapshots.raw_rows.crm_routes содержит пары [pipeline_id, status_id]
по строковым ID сделок. Список пермитов показывает активную воронку 8740498.
Совпадения с реестром сравниваются по номеру без начального # и внешних пробелов,
включая историю. Условия расчёта месяца не меняются.

### Корзина монтажа (ADR-0080)

У удалённой пользователем работы installation_rows.active=false и source.deleted_at
содержит время удаления. Работа синхронизируется по ID в фоне и не попадает в отчёт.
Восстановление удаляет отметку и активирует работу с прежними правками.

### Поступления монтажных работ (ADR-0082)

Новые работы из CRM сохраняют в source.received_at время первого поступления (UTC).
Полный ключ работы из raw_rows.feed отделяет исходный импорт от поступлений без метки.
API возвращает origin_queue для фильтрации. Даты и суммы отчёта не зависят от времени поступления.
