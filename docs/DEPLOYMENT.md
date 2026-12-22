# Деплой

Требования к продовому окружению, без которых части системы не работают
как задумано. Не общая инструкция по установке — только то, что нельзя
вывести из кода.

## Обязательно: reverse proxy и `TRUSTED_PROXY_IP`

ADR-0024 §9 требует HTTPS, а значит перед приложением стоит reverse proxy,
терминирующий TLS. Из-за этого `request.client.host` для backend — это
адрес прокси, один и тот же для всех сотрудников. Rate limiting на
`/auth/login` и `/auth/callback` (ADR-0024 §10) считает лимит по клиенту,
поэтому ему нужен реальный адрес клиента из `X-Forwarded-For`.

Заголовок можно подделать, поэтому приложение доверяет ему только когда
TCP-пир запроса в точности равен `TRUSTED_PROXY_IP`
(`backend/app/core/rate_limit.py`, `client_ip`). Отсюда два обязательных
условия — оба, по отдельности ни одно не достаточно.

### 1. Прокси должен ЗАМЕНЯТЬ `X-Forwarded-For`, а не дополнять

```nginx
proxy_set_header X-Forwarded-For $remote_addr;
```

**Не** `proxy_add_x_forwarded_for`. Это распространённый дефолт из
примеров конфигов, и он *дополняет* список: если клиент прислал свой
`X-Forwarded-For`, прокси допишет реальный адрес справа, а приложение
читает **левый** элемент — то есть значение, полностью подконтрольное
вызывающей стороне. Результат: любой может назначить себе чужой адрес
(потратить лимит коллеги) или менять его на каждый запрос и не
лимитироваться вовсе.

### 2. `TRUSTED_PROXY_IP` должен быть выставлен в адрес прокси

```
TRUSTED_PROXY_IP=10.0.0.9
```

Значение сравнивается с `request.client.host` дословно, поэтому это
должен быть **IP**, каким его видит сокет backend, а не hostname и не
URL. Если backend и прокси в Docker/Compose — это адрес прокси во
внутренней сети, а не публичный адрес.

### Что происходит, если условия не выполнены

| Ситуация | Последствие |
|---|---|
| `TRUSTED_PROXY_IP` не задан | Заголовок игнорируется всегда. Лимит **не обходится**, но считает весь офис за одного клиента: 10 запросов в минуту на всех, одиннадцатый вход получает 429. Fail-safe, но входы ломаются. |
| `TRUSTED_PROXY_IP` задан неверно (не совпал с пиром) | То же самое — заголовок игнорируется, весь офис в одном ведре. |
| `TRUSTED_PROXY_IP` верный, но nginx с `proxy_add_x_forwarded_for` | Левый элемент подконтролен клиенту: лимит обходится подстановкой произвольного адреса. Единственный из четырёх вариантов, который **снимает** защиту. |
| Порт backend доступен в обход прокси | Прямое подключение имеет собственный пир, не равный `TRUSTED_PROXY_IP`, поэтому его заголовок игнорируется — лимит считается по реальному адресу подключившегося. Обхода нет. |

Проверка после деплоя: сделать 11 запросов подряд к `/auth/login` с
одного клиента — одиннадцатый должен вернуть `429` с телом
`{"detail": "Too many requests, please try again later."}`. Затем то же
с другой машины — она не должна быть заблокирована. Если блокируется,
`TRUSTED_PROXY_IP` или заголовок настроены неверно.

## Остальные обязательные переменные окружения

Полный список и значения по умолчанию — `Settings` в
`backend/app/core/config.py`, там же назначение каждой в docstring.
Критичные для прода:

| Переменная | Замечание |
|---|---|
| `DATABASE_URL` | — |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_WORKSPACE_DOMAIN` | Без них `/auth/*` отвечает 500 (ADR-0024 §8). |
| `SESSION_SIGNING_SECRET` | Подпись короткоживущей cookie oauth-флоу. |
| `BOOTSTRAP_ADMIN_EMAIL` | Первый админ создаётся на старте (ADR-0024 §2). |
| `FRONTEND_URL` | Абсолютный URL, иначе редирект после логина резолвится относительно backend. |
| `BACKEND_PUBLIC_URL` | Внешний адрес backend'а (схема+хост+path-префикс), ровно как зарегистрирован в Google Cloud Console. За host nginx с `/api/`-prefix-stripping — `https://<домен>/api`. См. ниже, отдельный раздел. |
| `COOKIE_SECURE` | Оставить `true`; `false` только для локального HTTP. |
| `TRUSTED_PROXY_IP` | См. выше. |

## `BACKEND_PUBLIC_URL` — OAuth `redirect_uri` не выводится из запроса

`GET /auth/login` и `GET /auth/callback` (`backend/app/api/auth.py`,
`_callback_redirect_uri`) отправляют Google одно и то же значение
`redirect_uri` — оно обязано побайтово совпадать с тем, что зарегистрировано
в Google Cloud Console. Раньше оно строилось через `request.url_for(...)`
(Starlette) — работало в локальной разработке (прямой доступ к
`localhost:8000`, без прокси и без `/api`-префикса), но за host nginx с
`/api/`-prefix-stripping (см. раздел "Docker Compose + host nginx" выше)
ломалось систематически: backend получает запрос уже без `/api`-префикса и
всегда по обычному HTTP внутри docker-сети — `request.url_for(...)`
неизбежно возвращает `http://<host>/auth/callback` вместо реального
`https://<домен>/api/auth/callback`.

Это не проблема доверия заголовку (не тот же случай, что
`X-Forwarded-For`/`TRUSTED_PROXY_IP` выше) — backend физически не может
восстановить внешний префикс из одного конкретного запроса, потому что
nginx уже обрезал его до того, как запрос дошёл до backend. Поэтому
`BACKEND_PUBLIC_URL` — фиксированное значение в конфиге, не выводимое ни из
`request`, ни из `X-Forwarded-*`:

```
BACKEND_PUBLIC_URL=https://<домен>/api
```

Должно точно соответствовать authorized redirect URI в Google Cloud
Console (`<BACKEND_PUBLIC_URL>/auth/callback`).

## Docker Compose + host nginx

Файлы: `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`
(корень репозитория — рядом с обоими build-контекстами, чтобы относительные
пути `./backend`/`./frontend` не требовали переопределения), `deploy/nginx/
<домен>.conf`, `backend/.env.example`.

**nginx — на хосте, не в Docker.** `certbot --nginx` (обязательный первый
TLS-шаг, см. ниже) редактирует конфиг живого nginx-процесса и умеет
перегружать его — это рассчитано на хостовую установку, а не на
nginx-контейнер (там потребовался бы отдельный certbot-контейнер с shared
volume и ручной reload, заметно сложнее ради того же результата на
масштабе одного сервера/одного проекта). Поэтому:
- `backend` публикует порт **только на loopback** хоста
  (`127.0.0.1:8000:8000` в `docker-compose.yml`) — недоступен снаружи
  хоста, но виден хостовому nginx как `proxy_pass http://127.0.0.1:8000/`.
- `frontend`-сервис в compose — не долгоживущий контейнер: собирает `npm
  run build` и копирует `dist/` на **bind-mount** хостовой директории
  `deploy/frontend_dist/` (не именованный Docker-volume — тот не был бы
  напрямую читаем хостовым nginx без bind-mount, а именно bind-mount и
  делает эту разницу неважной), которую nginx отдаёт через `root`.
  Перезапуск после каждого фронтенд-деплоя: `docker compose run --rm
  frontend`.
- `postgres` не публикует порт на хост вообще — виден только `backend` по
  имени сервиса внутри docker-сети.

**Same-origin `/api/`-роутинг, не поддомен.** SPA (React Router) и backend
(FastAPI) используют одинаковые верхнеуровневые пути (`/projects`,
`/suppliers`, `/orders`, `/users` — ни один роутер в `main.py` не имеет
общего префикса). Разнести их на `api.<домен>` было бы чище, но
`session_id`/`csrf_token` cookies (ADR-0024 §3) выставляются без явного
`Domain=`-атрибута — на отдельном поддомене такие cookies не долетали бы
до фронтенда без правки кода аутентификации (вне объёма текущей задачи).
Вместо этого nginx проксирует `/api/` → backend с обрезкой префикса
(`/api/projects` → `/projects` на backend), фронтенд собран с
`VITE_API_BASE_URL=/api` (`frontend/Dockerfile`) — один origin, cookies
работают как есть, без изменений в auth-коде.

**pgvector/Postgres — версия образа.** `docker-compose.yml` использует
`pgvector/pgvector:pg17`. Это версия, подтверждённая для локальной
Windows-разработки (`docs/known-issues.md`, EDB-инсталлятор + сборка
pgvector из исходников под PG17) — **на проде эта версия не проверялась
отдельно**, известных причин ожидать несовместимость нет (миграция
`f1a6780bb7da_add_material_embedding_column.py` использует только
`CREATE EXTENSION vector` + колонку `Vector(1536)`, ничего
version-specific), но перед первым продовым запуском стоит явно
подтвердить, что PG17 — осознанный выбор, а не унаследованное
dev-предположение.

**Тайминги nginx.** `proxy_read_timeout`/`proxy_send_timeout` в
`deploy/nginx/<домен>.conf` — 1200s (20 минут): импорт прайс-листа
занимает 13+ минут на реальных данных (см. ADR-0021/известные проблемы),
дефолтный таймаут nginx (60s) обрывал бы запрос на середине.

**Лимит размера файла nginx.** `client_max_body_size` в том же файле — 11m,
чтобы совпадать с `MAX_PRICE_LIST_FILE_SIZE` бэкенда (10MB,
`backend/app/api/price_ingestion.py`) плюс запас на multipart-обвязку.
Дефолт nginx — 1MB: без явного значения прайс-листы размером 1–10MB
отклонялись бы самим nginx с голым `413` (без JSON-тела) раньше, чем
запрос доходил до backend, и пользователь видел бы общий текст ошибки
вместо `"Файл слишком большой (максимум 10MB)."` из backend.

### Раннбук первого запуска

1. Скопировать `deploy/nginx/example.com.conf` в
   `/etc/nginx/sites-available/<домен>.conf` на сервере, заменить
   `example.com` и `/path/to/procurement-allocator` на реальные значения,
   включить (`sites-enabled`), `nginx -t`, `systemctl reload nginx`.
2. Скопировать `backend/.env.example` → `backend/.env`, заполнить реальными
   значениями (никогда не коммитить), **кроме** `TRUSTED_PROXY_IP` — его
   значение неизвестно до запуска Docker-сети, заполняется отдельно на шаге 3.5.
3. Поднять БД и дождаться healthy:
   ```
   docker compose up -d postgres
   docker compose ps  # ждать postgres: healthy
   ```
3.5. Определить `TRUSTED_PROXY_IP`. Backend публикует порт на
   `127.0.0.1:8000` хоста (не `0.0.0.0` внутри контейнера — см. раздел выше),
   host-nginx проксирует туда же — но **пир, которого видит backend внутри
   контейнера, это не `127.0.0.1` и не `host.docker.internal`** (последнее —
   специфика Docker Desktop, на голом Docker Engine на Linux по умолчанию не
   определено), а адрес шлюза Docker-сети (`docker-compose`-бридж). Взять
   его отсюда:
   ```
   docker compose up -d backend
   docker network inspect procurement-allocator_default \
     --format '{{range .IPAM.Config}}{{.Gateway}}{{end}}'
   ```
   (имя сети — `<имя-проекта>_default`, `docker compose config` покажет
   точное имя, если оно отличается от имени директории репозитория).
   Вписать полученный IP в `TRUSTED_PROXY_IP` в `backend/.env`, затем
   перезапустить backend, чтобы подхватить переменную:
   ```
   docker compose up -d backend
   ```
   Подтвердить после первого реального запроса через nginx (шаг 9) — если
   значение неверное, `TRUSTED_PROXY_IP` не совпадёт с реальным пиром и
   rate limiting деградирует до одного бакета на весь офис (fail-safe, но
   не то, что нужно) — см. таблицу в начале файла.
4. Применить миграции:
   ```
   docker compose run --rm backend alembic upgrade head
   ```
5. Импортировать реальные данные (перезаписывает содержимое таблиц —
   см. предупреждение в самом скрипте, сначала dry-run без `--confirm`):
   ```
   docker compose run --rm backend python -m app.scripts.import_real_data
   docker compose run --rm backend python -m app.scripts.import_real_data --confirm
   ```
6. Бэкафилл эмбеддингов материалов (нужен для матчинга при импорте прайсов,
   ADR-0019 §1):
   ```
   docker compose run --rm backend python -m app.scripts.backfill_material_embeddings
   ```
7. Собрать фронтенд и поднять backend:
   ```
   docker compose run --rm frontend
   docker compose up -d
   ```
8. TLS — **ручной шаг, не автоматизируется этой задачей**:
   ```
   sudo certbot --nginx -d <домен>
   ```
   certbot сам допишет `listen 443 ssl`/сертификаты в конфиг из шага 1 и
   настроит редирект с 80 на 443.
9. Проверка: `docker compose config` (без реального `.env` — только на
   синтаксис), затем открыть `https://<домен>` в браузере, пройти вход
   через Google, и повторить проверку rate limiting из раздела выше (11
   запросов к `/auth/login` с одной машины → 429 на 11-м, с другой машины
   не блокируется).

## Модуль «Замеры» (ADR-0051)

Read-only синхронизация с amoCRM. Работает в отдельном контейнере
`measurements-worker` под профилем Compose `measurements`. Основные сервисы от
него не зависят. Флаги:

| Переменная | Файл | Значение по умолчанию | Действие |
|---|---|---|---|
| `MEASUREMENTS_ENABLED` | `backend/.env` | `false` | API `/measurements`; меняется пересозданием `backend` |
| `MEASUREMENTS_SYNC_ENABLED` | `backend/.env.measurements` | `false` | опрос amo; `backend` не затрагивается |
| `MEASUREMENTS_REPORT_TOKEN` | `backend/.env` | не задан | токен отчётного бота для `GET /integrations/measurements/daily-report` (ADR-0058); не задан — 404. Длинная случайная строка, тот же токен в `.env` бота; меняется пересозданием `backend` |

### Отдельная интеграция amo

Для модуля выпускается **своя** приватная интеграция amoCRM с долгоживущим
токеном. Она не общая с n8n и rc2amocrm: лимит, ротация и отзыв независимы.

1. В amoCRM: «amoМаркет» → «Создать интеграцию» → «Внешняя» (приватная),
   назвать понятно (например, `procurement-allocator measurements`). Названия
   пунктов меню сверить с текущим интерфейсом amo: здесь они не проверялись.
2. Сгенерировать долгосрочный токен с **максимальным сроком**.
3. Записать дату истечения сюда:

   | Выпущен | Истекает | Кто выпустил |
   |---|---|---|
   | _заполнить при выпуске_ | _заполнить при выпуске_ | _заполнить_ |

Модуль выполняет только GET. Других прав, кроме чтения сделок, задач,
событий, полей, пользователей и воронок, ему не нужно.

### Файл секрета `backend/.env.measurements`

Только на сервере, рядом с `backend/.env`. В git его нет: строка в `.gitignore`
добавлена до создания файла, проверка — `git check-ignore -v
backend/.env.measurements`. В образ он тоже не попадает: `backend/Dockerfile`
копирует только `app`, `alembic`, `data` и `pyproject.toml`.

```
MEASUREMENTS_SYNC_ENABLED=false
MEASUREMENTS_AMO_BASE_URL=https://<поддомен>.amocrm.com
MEASUREMENTS_AMO_ACCESS_TOKEN=<токен>
```

`chmod 600`, владелец — пользователь деплоя. Файл подключается только к
`measurements-worker` (`env_file` в `docker-compose.yml`). `backend` и
`postgres` его не получают. Токен передаётся только в заголовке
`Authorization`, логгер `httpx` поднят до WARNING, в
`measurements_sync_state` пишутся только код статуса и класс ошибки.

Воркер проверяет настройки: карту замерщиков, таймзону, даты, а при
`MEASUREMENTS_SYNC_ENABLED=true` ещё токен и `MEASUREMENTS_AMO_BASE_URL`
(`https`, домен `amocrm.ru`/`amocrm.com`). При `false` токен и URL не нужны.
Ошибка конфига процесс не роняет: статус `config_error` в
`measurements_sync_state` (поток `worker`), heartbeat продолжается, перепроверка
раз в час. Сообщение в логе называет параметр, но не его значение. Значения из
env-файла попадают в контейнер при его создании, поэтому после исправления файла
нужно `up -d --force-recreate measurements-worker`. Бэкфилл требует токен и URL
всегда и при ошибке конфига выходит с кодом 2.

### Порядок выката

По «Плану выката» ADR-0051:

1. **Миграция при выключенных флагах.** `MEASUREMENTS_ENABLED` в
   `backend/.env` отсутствует или `false`.
   ```
   docker compose run --rm backend alembic upgrade head
   ```
2. **Выкат кода и проверка конфигурации.** Правило:
   - у `backend` и `postgres` из переменных модуля допустима **только**
     `MEASUREMENTS_ENABLED` (она лежит в `backend/.env`, который читают оба);
   - `MEASUREMENTS_SYNC_ENABLED` и любые `MEASUREMENTS_AMO_*` у них — **никогда**,
     они есть только у `measurements-worker`.

   Обзор имён по сервисам, без значений:
   ```
   docker compose --profile measurements config --format json \
     | jq -r '.services | to_entries[] | "\(.key): \((.value.environment // {}) | keys | map(select(startswith("MEASUREMENTS_"))) | join(","))"'
   ```
   Ожидается: у `backend` и `postgres` — пусто или только
   `MEASUREMENTS_ENABLED`; у `measurements-worker` — имена из файла секрета
   (`MEASUREMENTS_AMO_ACCESS_TOKEN`, `MEASUREMENTS_AMO_BASE_URL`,
   `MEASUREMENTS_SYNC_ENABLED`) и `MEASUREMENTS_ENABLED`, если она задана.

   Проверка правила — печатает только нарушения, при соблюдении вывод пуст:
   ```
   docker compose --profile measurements config --format json \
     | jq -r '.services | to_entries[] | select(.key != "measurements-worker") | .key as $s
              | (.value.environment // {}) | keys[]
              | select(startswith("MEASUREMENTS_") and . != "MEASUREMENTS_ENABLED")
              | "VIOLATION \($s): \(.)"'
   ```
3. **Бэкфилл.** Сначала dry-run, сверка счётчиков с amo (включая чтение сделок
   пачками по 50), затем `--apply`. Воркер в это время остановлен: бэкфилл
   держит тот же advisory lock, второй процесс выходит с кодом 3.
   ```
   docker compose --profile measurements stop measurements-worker
   docker compose --profile measurements run --rm measurements-worker \
     python -m app.measurements.scripts.backfill
   docker compose --profile measurements run --rm measurements-worker \
     python -m app.measurements.scripts.backfill --apply
   ```
   Обрывы соединения и ответы 502/503/504 повторяются автоматически (до 4
   попыток, паузы 1–2–4 с, каждый раз новое соединение). Число повторов —
   `transport_retries` в выводе. Прогресс раз в 100 запросов идёт в stderr:
   `progress: phase=<фаза> requests=<n>`. **Если бэкфилл всё же упал
   (`backfill stopped: ...`, код 1), его просто запускают заново с начала: это
   безопасно, все записи — идемпотентный upsert, а dry-run ничего не пишет.**
4. **Включение воркера.** `MEASUREMENTS_SYNC_ENABLED=true` в
   `backend/.env.measurements`, затем:
   ```
   docker compose --profile measurements up -d measurements-worker
   docker compose --profile measurements ps   # ждать healthy
   ```
5. **Выдача грантов — не действует с ADR-0055:** «Замеры» видит только admin,
   выданные гранты ничего не открывают. Шаг оставлен на случай отката решения.
   Исходный текст: только `admin` и существующим пользователям закупок,
   см. условие в «Последствиях» ADR-0051. По умолчанию dry-run:
   ```
   docker compose run --rm backend python -m app.measurements.scripts.grant_access \
     --email <email> [--by <email администратора>]
   docker compose run --rm backend python -m app.measurements.scripts.grant_access \
     --email <email> [--by <email администратора>] --apply
   ```
6. **Включение API.** `MEASUREMENTS_ENABLED=true` в `backend/.env`, затем
   `docker compose up -d --force-recreate backend`. Простой — несколько секунд.

Проверка критерия 11 (токена нет в контейнерах `backend` и `postgres`),
печатает только количество:
```
for s in backend postgres; do
  docker inspect "$(docker compose ps -q $s)" \
    --format '{{range .Config.Env}}{{println .}}{{end}}' \
    | grep -c '^MEASUREMENTS_AMO_ACCESS_TOKEN=' ; done
```
Ожидается `0` и `0`.

### Выкат метрик (ADR-0053)

На уже работающем модуле, по «Плану выката» ADR-0053: миграция → `recompute`
dry-run → `--apply` → включение API.

1. **Миграция** (ревизия `a83d51c07e94`, создаёт `measurements_visit_outcomes`,
   данных не переносит). Перед ней — дамп БД.
   ```
   docker compose run --rm backend alembic upgrade head
   ```
2. **Пересчёт исходов, сначала dry-run.** Скрипт читает только нашу БД, amo не
   трогает, держит тот же advisory lock, что воркер и бэкфилл (занят — код 3,
   воркер на время останавливают). Dry-run идёт в read-only транзакции.
   ```
   docker compose --profile measurements stop measurements-worker
   docker compose --profile measurements run --rm measurements-worker \
     python -m app.measurements.scripts.recompute
   docker compose --profile measurements run --rm measurements-worker \
     python -m app.measurements.scripts.recompute --apply
   docker compose --profile measurements up -d measurements-worker
   ```
   В выводе только числа: сделки, строки по `result_source` и `funnel_outcome`,
   группы по исходу (`groups.funnel.<kind>.<outcome>`), группы с дублями,
   `other_exit`, `stale_before`/`stale_after` (после `--apply` ожидается `0`).
   Тот же скрипт запускают после смены `rule_version` исходов, если
   `MEASUREMENTS_SYNC_ENABLED=false` (воркер тогда ничего не пересчитывает).
3. **API.** Код маршрутов `GET /measurements/metrics` и
   `GET /measurements/metrics/visits` выкатывается вместе с модулем, флаг тот
   же (`MEASUREMENTS_ENABLED`). `outcomes_stale` в `/measurements/status` и в
   ответе метрик должен быть `0`.

### Выкат Deal Number и экрана «Замеры» (ADR-0053, изменение 2026-11-11)

Поле сделки amo «Deal Number:» (id `530977`, значение по умолчанию
`deal_number_field_id`) хранится в `measurements_leads.deal_number` и
отдаётся в `/measurements/metrics/visits`. Экран `/measurements` и пункт меню
«Замеры» приходят с frontend; пункт виден только admin (ADR-0055).

1. **Миграция** (ревизия `b5d3e8a17f42`, добавляет nullable-колонку, данных не
   переносит). Перед ней — дамп БД.
   ```
   docker compose run --rm backend alembic upgrade head
   ```
2. **Выкат кода** `backend`, `measurements-worker` и frontend.
3. **Заполнение номеров у уже загруженных сделок** — бэкфилл (dry-run, затем
   `--apply`, воркер остановлен), как в шаге 3 «Порядка выката». Без него
   номера появятся на ближайшей ночной сверке (03:30 NY), которая
   перечитывает все известные сделки.
4. **Проверка** — только числа:
   ```
   docker compose exec postgres psql -U <user> -d <db> -c \
     "select count(*), count(deal_number) from measurements_leads"
   ```
   На странице «Замеры за период» колонка «Deal Number» заполнена, у сделок
   без номера — «—».

Откат: колонку можно оставить (код без неё её не читает) или
`alembic downgrade a83d51c07e94`.

### PDF «Работа замерщиков» (ADR-0064)

Только код `backend`, сверх ADR-0063 ничего:
```
docker compose build backend
docker compose up -d --force-recreate backend
```
Новый замерщик в `measurer_map` — добавить его русское имя в
`report_pdf.MEASURER_TITLES`, иначе в PDF будет ключ.

### PDF по замерам (ADR-0063)

Новая зависимость `reportlab` и пакет `fonts-dejavu-core` в runtime-стадии
`backend/Dockerfile` — нужна **пересборка** образа `backend` (не только
пересоздание контейнера) и фронтенда; миграций и действий с воркером нет:
```
docker compose build backend frontend
docker compose up -d --force-recreate backend
docker compose run --rm frontend
```
Проверка шрифта в образе:
`docker compose exec backend python -c "from app.measurements import report_pdf as r; r._register_fonts(); print('ok')"`.
Без шрифта кнопка покажет «PDF недоступен: на сервере нет шрифта с кириллицей» (503).

### Продажа в зачёт замерщику (ADR-0062)

Только код `backend` и `frontend`: продажа считается запросом из уже
загруженных событий, миграции, пересчёта и перезапуска воркера нет.

### Закрытие переходного периода «Встреч» (ADR-0061)

Только код, миграции и пересчёта исходов нет. Дата закрытия —
значение по умолчанию (2026-11-24 00:00 NY); если в `backend/.env.measurements`
задан `MEASUREMENTS_LEGACY_MEETINGS_UNTIL`, он её переопределяет. После выката
`measurements-worker` новые «Встречи» со сроком с 24.11 не сохраняются сразу,
уже сохранённые снимает ночная сверка (03:30 NY): счётчики
`reclassified_retyped` и `post_cutover_meeting_ignored` потока `reconcile`.
Откат без кода: `MEASUREMENTS_LEGACY_MEETINGS_UNTIL=` (пусто) в
`backend/.env.measurements` и пересоздание воркера — следующая сверка
восстановит строки (`reclassified_restored`).

### Выкат запасного исхода по воронке (ADR-0060)

Меняются только код и правила исходов (`OUTCOME_RULE_VERSION` 2 → 3),
миграции нет. После выката `backend` и `measurements-worker` все строки
исходов устаревшие — пересчёт (воркер остановлен, тот же advisory lock):
```
docker compose --profile measurements stop measurements-worker
docker compose --profile measurements run --rm measurements-worker \
  python -m app.measurements.scripts.recompute
docker compose --profile measurements run --rm measurements-worker \
  python -m app.measurements.scripts.recompute --apply
docker compose --profile measurements up -d measurements-worker
```
Проверка: `outcomes_stale` в `/measurements/status` — `0`.

### Выкат Structure Cost $ (ADR-0053, изменение 2026-11-23)

Поле сделки amo «Structure Cost $» хранится в
`measurements_leads.structure_cost` и отдаётся в
`/measurements/metrics/visits` (колонка на странице «Замеры за период»).

1. **Миграция** (ревизия `c7e2a9d40b15`, nullable-колонка, данных не
   переносит). Перед ней — дамп БД.
   ```
   docker compose run --rm backend alembic upgrade head
   ```
2. **Id поля** — `756521`, значение по умолчанию в коде; в `.env` ничего
   задавать не нужно.
3. **Выкат кода** `backend`, `measurements-worker` и frontend.
4. **Заполнение у уже загруженных сделок** — как у Deal Number: бэкфилл или
   ближайшая ночная сверка (03:30 NY).
5. **Проверка:**
   ```
   docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
     "select count(*), count(structure_cost) from measurements_leads"'
   ```

Откат: колонку можно оставить или `alembic downgrade b5d3e8a17f42`.

### Ротация токена

1. Выпустить новый токен в той же интеграции и обновить таблицу дат выше.
2. Заменить значение `MEASUREMENTS_AMO_ACCESS_TOKEN` в
   `backend/.env.measurements`.
3. Пересоздать только воркер:
   ```
   docker compose --profile measurements up -d --force-recreate measurements-worker
   ```
4. Отозвать старый токен в amo.

Если токен истёк или отозван, воркер получает 401/403: статус потоков
становится `auth_failed`, опрос останавливается, проверка повторяется раз в
час. Основное приложение не затрагивается, `GET /measurements/status`
показывает дату последней успешной синхронизации.

### Эксплуатация

- **Расписание:** опрос каждые 5 минут, справочники раз в час, сверка в 03:30
  America/New_York. При старте, если последняя успешная сверка старше 24 часов
  (или её не было), сверка запускается сразу.
- **Предохранитель сверки:** если удаления и retype, выведенные из ответов amo,
  затрагивают больше 5% строк, сверка прерывается со статусом `aborted` и эти
  изменения не пишет (`visit_removals`/`lead_removals` в
  `measurements_sync_state.counters`). Переклассификация `kind` по конфигу
  (`legacy_meetings_until`, `cutover_at`, карта замерщиков) применяется всегда,
  в том числе при срабатывании предохранителя: `reclassified_retyped` /
  `reclassified_restored`.
- **Healthcheck** (`python -m app.measurements.healthcheck`): unhealthy, если
  heartbeat старше трёх интервалов опроса (15 минут). При
  `MEASUREMENTS_SYNC_ENABLED=false` всегда healthy: воркер намеренно спит.
- **Остановка:** SIGTERM откатывает текущую транзакцию, освобождает advisory
  lock и завершает процесс с кодом 0 (`stop_grace_period: 30s`).
- **Коды выхода воркера:** 0 — штатная остановка, 3 — lock занят другим
  воркером или бэкфиллом. Бэкфилл: 2 — неверные настройки, 3 — lock занят.
- **Логи:** драйвер `json-file`, `max-size: 10m`, `max-file: 5` (только для
  этого сервиса): `docker compose --profile measurements logs measurements-worker`.
- **Откат:** см. «План отката» ADR-0051. Уровень 1 —
  `MEASUREMENTS_SYNC_ENABLED=false` или `docker compose --profile measurements
  stop measurements-worker`.

## Модуль «Гант» (ADR-0065)

Read-only Гант бригад монтажа и бетона: замена Google-таблицы с n8n и Apps
Script. Синхронизация с amoCRM в отдельном контейнере `gantt-worker` под
профилем Compose `gantt`; основные сервисы от него не зависят. Флаги:

| Переменная | Файл | Значение по умолчанию | Действие |
|---|---|---|---|
| `GANTT_ENABLED` | `backend/.env` | `false` | API `/gantt` и `/gantt/settings`, пункт меню; меняется пересозданием `backend` |
| `GANTT_SYNC_ENABLED` | `backend/.env.gantt` | `false` | опрос amo; `backend` не затрагивается |

### Отдельная интеграция amo

Своя приватная интеграция, не общая с «Замерами», n8n и rc2amocrm: лимит,
ротация и отзыв независимы. Делает владелец.

1. В amoCRM создать внешнюю (приватную) интеграцию, например
   `procurement-allocator gantt`. Права — только чтение сделок и полей.
2. Выпустить долгосрочный токен с максимальным сроком, записать даты:

   | Выпущен | Истекает | Кто выпустил |
   |---|---|---|
   | _заполнить при выпуске_ | _заполнить при выпуске_ | _заполнить_ |

Модуль выполняет только GET (`app/amo/client.py`), в amo ничего не пишет.

### Файл секрета `backend/.env.gantt`

Только на сервере, рядом с `backend/.env`; в `.gitignore` (`git check-ignore -v
backend/.env.gantt`), в образ не попадает.

```
GANTT_SYNC_ENABLED=false
GANTT_AMO_BASE_URL=https://screenfactory.amocrm.ru
GANTT_AMO_ACCESS_TOKEN=<токен>
```

`chmod 600`, владелец — пользователь деплоя. Подключается только к
`gantt-worker` (`env_file` в `docker-compose.yml`). Ошибка конфига процесс не
роняет: статус `config_error` (поток `worker` в `gantt_sync_state`), heartbeat
продолжается, перепроверка раз в час; после правки файла —
`up -d --force-recreate gantt-worker`. Бэкфилл без токена и URL выходит с
кодом 2.

### Порядок выката (дизайн §11)

1. **Интеграция и токен** — владелец, см. выше; `GANTT_SYNC_ENABLED=false`.
2. **Миграция при выключенных флагах:**
   ```
   docker compose run --rm backend alembic upgrade head
   ```
   Ревизии `3e5363033b50` (таблицы `gantt_*`, секции, ПЛАН-строки, группы
   статусов, настройки) и `8d41c6e2b9f7` (ключи секций `mount`/`concrete`).
3. **Бэкфилл.** Сначала dry-run, сверка счётчиков с Google-гантом, затем
   `--apply`. Воркер в это время остановлен (общий advisory lock, второй
   процесс выходит с кодом 3).
   ```
   docker compose --profile gantt run --rm gantt-worker python -m app.gantt.scripts.backfill
   docker compose --profile gantt run --rm gantt-worker python -m app.gantt.scripts.backfill --apply
   ```
   Печатаются только счётчики: `deals_stored`, `works_mount`,
   `works_concrete`, `works_dop_mount`, `works_dop_concrete`, `incomplete`,
   `invalid_days`, `crews_needs_review`, `leads_failed`. Бэкфилл идёт одной
   транзакцией; упавший запускают заново. `leads_failed` — сделки, которые
   не удалось разобрать: они пропущены (в логе — только id сделки и класс
   ошибки), остальные записаны. `incomplete` считается по всей истории (работы
   с датой или днями, но без второго значения); в «Проблемы» попадают только
   те, что не закончились до начала учёта (`gantt_settings.track_from`,
   по умолчанию 2026-10-01, меняется в «Настройки → Общие»). Локальный пробный
   прогон 2026-12-15: 412 неполных по истории, после отсечки — 4.
4. **Включение воркера.** `GANTT_SYNC_ENABLED=true` в `backend/.env.gantt`:
   ```
   docker compose --profile gantt up -d gantt-worker
   docker compose --profile gantt ps   # ждать healthy
   ```
5. **Включение экрана.** `GANTT_ENABLED=true` в `backend/.env`, затем
   `docker compose up -d --force-recreate backend` и сборка `frontend`.
6. Параллельная работа с Google-гантом; отключение Google-ганта и веток n8n —
   решение владельца после сверки.

Проверка, что токена нет в `backend` и `postgres` (печатает только количество,
ожидается `0` и `0`):
```
for s in backend postgres; do
  docker inspect "$(docker compose ps -q $s)" \
    --format '{{range .Config.Env}}{{println .}}{{end}}' \
    | grep -c '^GANTT_AMO_ACCESS_TOKEN=' ; done
```

### Эксплуатация

- **Расписание:** опрос изменённых сделок каждые 2 минуты
  (`GANTT_POLL_INTERVAL_SECONDS`, по умолчанию 120), справочники полей раз в
  час, сверка в 03:45 America/New_York с предохранителем 5% (статус `aborted`,
  ничего не пишет). Журнал циклов хранится 30 дней.
- **Поле amo пропало или сменило тип:** поток `reference` получает
  `config_error`, в счётчиках — `field_missing:<имя>` с id поля, на экране —
  блок «Поля amo не найдены» в «Проблемах». Остальной справочник при этом
  обновляется. Новые id полей задаются в `GanttFieldIds`
  (`app/gantt/config.py`).
- **Сделка, которую не удалось разобрать,** пропускается (счётчик
  `leads_failed` у потока), опрос идёт дальше.
- **Healthcheck** (`python -m app.gantt.healthcheck`): unhealthy, если
  heartbeat старше трёх интервалов опроса; при `GANTT_SYNC_ENABLED=false`
  всегда healthy.
- **Токен истёк / отозван:** потоки `auth_failed`, опрос на паузе, проверка
  раз в час; экран показывает время последней успешной синхронизации.
  Ротация — как у «Замеров»: новый токен в `backend/.env.gantt`, затем
  `docker compose --profile gantt up -d --force-recreate gantt-worker`, старый
  отозвать.
- **Коды выхода:** 0 — штатная остановка, 2 — неверные настройки
  (бэкфилл), 3 — lock занят.
- **Логи:** `docker compose --profile gantt logs gantt-worker`.

### Откат

1. `GANTT_ENABLED=false` (пересоздать `backend`) и `GANTT_SYNC_ENABLED=false`
   или `docker compose --profile gantt stop gantt-worker`. Google-гант всё это
   время продолжает работать.
2. При необходимости убрать таблицы: `docker compose run --rm backend alembic
   downgrade c7e2a9d40b15`.
3. `git revert` коммитов модуля.


## Закрытый запуск по ADR-0075

В Compose для API включены Гант и аналитика. GANTT_PUBLISHED и INSTALLATION_PUBLISHED
установлены в 1 (ADR-0088). Для Ганта флаг одинаков в API и gantt-writer.
Профиль gantt-live разрешает запись создателю, администраторам и менеджерам проектов.
При изменении публикации Ганта или логики записи пересоздать оба сервиса из одного образа.
Аналитика опубликована для бухгалтеров. При выкладке сначала сохранить резервную копию, применить
миграции, загрузить и сверить данные отдельно от действующих закупок и замеров.
Не заменять заполненные таблицы повторным импортом. Проверить GET /auth/me,
отказ другим ролям и отсутствие скрытых маршрутов в публичной схеме API.
