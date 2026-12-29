import { useEffect, useRef, useState } from 'react';
import '@fontsource/manrope/latin-500.css';
import '@fontsource/manrope/cyrillic-500.css';
import '@fontsource/manrope/latin-700.css';
import '@fontsource/manrope/cyrillic-700.css';
import './pm.css';
import { Overview, type Summary } from './Overview';

type Mode = 'day' | 'first' | 'last';
type PM = 'team' | 'Jackie' | 'Robert';
type State = 'pending' | 'review' | 'ok' | 'late' | 'open' | 'empty';
type Filter = State | 'all' | 'other' | 'past' | 'moved' | 'before' | 'notes';
type Info = { pm: string; state: State; other: boolean; before: boolean };
type Task = {
  id: number;
  entity: string;
  entityId: number;
  kind: string;
  created: string;
  actor: string | null;
  result: string | null;
  closed: string | null;
  changes: number;
  past: number;
  day: string;
  dayInfo: Info;
  moveKey?: string;
  decision?: Entry;
  first: string;
  last: string;
  moves: string[][];
  transfers: string[][];
  firstInfo: Info;
  lastInfo: Info;
};
type Group = Record<State, number> & {
  overview?: Summary;
  total: number;
  rated: number;
  kpi?: {
    score: number | null;
    coverage: number;
    size: number;
    items: Record<
      Category,
      {
        weight: number;
        ok: number;
        total: number;
        score: number | null;
        points?: number | null;
      }
    >;
  };
  ids: number[];
  score: number | null;
  bars: number[];
  other: number;
  moved: number;
  past: number;
  before: number;
  personal: number;
  closed: number;
};
type Activity = {
  total: number;
  incoming: number;
  outgoing: number;
  uniqueNumbers?: number;
  external?: number;
  internal?: number;
  unknown?: number;
  connected?: number;
  accepted?: number;
  missed?: number;
  voicemail?: number;
  otherInbound?: number;
  delivered?: number;
  failed?: number;
  unconfirmed?: number;
};
type Period = {
  since: string;
  until: string;
  min: string;
  max: string;
  week: string;
};
type Category = 'task' | 'deal' | 'response' | 'risk';
type Decision = {
  kind: Exclude<Category, 'task'> | 'move';
  ref: string;
  due?: string;
  pm?: string;
  proof: string;
  action: 'accept' | 'reject' | 'undo';
  previous: number;
};
type Entry = Decision & { seq: number; author: string; created: string };
type Snapshot = {
  synced?: string;
  observed?: string | null;
  period: Period;
  cases: Entry[];
  journal: Entry[];
  start: string;
  end: string;
  snapshot: number;
  missing: number;
  rows: Record<number, Task>;
  labels: Record<State, string>;
  panels: Record<Mode, Record<PM, Group>>;
  work: Record<PM, Partial<Record<'call' | 'sms' | 'gmail' | 'calendar', Activity>>>;
  notes: Record<number, { note: string; created: string; author?: string }[]>;
  sync?: { attempt: string; ok: boolean };
};
export type PanelApi = {
  decide?: (body: Decision, query: string) => Promise<Snapshot>;
  load: (query?: string) => Promise<Snapshot>;
  addNote: (
    task: number,
    snapshot: number,
    note: string,
    query: string,
  ) => Promise<Snapshot>;
};
export type { Snapshot as PmSnapshot };
const localApi: PanelApi = {
  decide: async (body, query) => {
    const r = await fetch('/api/pm/verdict' + query, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-PM': 'review' },
      body: JSON.stringify(body),
    });
    if (!r.ok) throw Error();
    return r.json();
  },
  load: (query = '') =>
    fetch('/api/pm' + query).then((r) => {
      if (!r.ok) throw Error();
      return r.json();
    }),
  addNote: async (task, snapshot, note, query) => {
    const r = await fetch('/api/pm/' + task + '/notes' + query, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-PM': 'review' },
      body: JSON.stringify({ snapshot, note }),
    });
    if (!r.ok) throw Error();
    return r.json();
  },
};
declare global {
  interface Window {
    PM_DATA?: Snapshot;
  }
}
const people: PM[] = ['team', 'Jackie', 'Robert'];
const names = {
  team: 'Вся команда',
  Jackie: 'Jackie Kori',
  Robert: 'Robert Brown',
};
const states: State[] = ['ok', 'late', 'open', 'empty', 'pending', 'review'];
const icons = {
  gmail: 'M3 5h18v14H3zM3 6l9 7 9-7',
  call: 'M6 3h3l2 5-2 2a15 15 0 0 0 5 5l2-2 5 2v3q0 3-3 3C10 20 4 14 3 6q0-3 3-3Z',
  sms: 'M4 4h16a1 1 0 0 1 1 1v12H9l-6 4V5a1 1 0 0 1 1-1ZM7 9h10M7 13h6',
  calendar: 'M4 5h16v16H4zM4 10h16M8 3v4m8-4v4M8 14h1m4 0h1m-6 3h1',
  arrow: 'M5 12h14m-6-6 6 6-6 6',
  close: 'M6 6l12 12M6 18 18 6',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6',
  info: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 11v5m0-9v1',
};
function Icon({ name }: { name: keyof typeof icons }) {
  return (
    <svg
      width="19"
      height="19"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      viewBox="0 0 24 24"
      aria-hidden
    >
      <path d={icons[name]} />
    </svg>
  );
}
function pct(v: number | null) {
  return v === null ? '—' : v.toFixed(1).replace('.', ',') + '%';
}
function num(v: number) {
  return v.toLocaleString('ru-RU');
}
export function Panel({
  api = localApi,
  embedded = false,
}: {
  api?: PanelApi;
  embedded?: boolean;
}) {
  const [data, setData] = useState(window.PM_DATA);
  const [failed, setFailed] = useState(false);
  const [pm, setPM] = useState<PM>('team');
  const [mode, setMode] = useState<Mode>('day');
  const [filter, setFilter] = useState<Filter>('all');
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<number>();
  const [info, setInfo] = useState(false);
  const [checking, setChecking] = useState(false);
  const [loading, setLoading] = useState(false);
  async function change(query: string) {
    setLoading(true);
    setFailed(false);
    try {
      setData(await api.load(query));
      reset();
    } catch {
      setFailed(true);
    } finally {
      setLoading(false);
    }
  }
  const list = useRef<HTMLElement>(null);
  const activity = useRef<HTMLElement>(null);
  const breakdown = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!window.PM_DATA)
      api
        .load()
        .then(setData)
        .catch(() => setFailed(true));
  }, [api]);
  if (!data)
    return (
      <div className="pm-scope">
        <p className="pm-main bound pm-status" role="status">
          {failed
            ? embedded
              ? 'Данные ещё не загружены или недоступны. Первая синхронизация занимает несколько минут.'
              : 'Не удалось открыть базу. Проверьте локальный сервер.'
            : 'Загружаем задачи…'}
        </p>
      </div>
    );
  const d = data,
    g = d.panels[mode][pm],
    a = d.work[pm],
    field = `${mode}Info` as const;
  const filters: Record<Filter, string> = {
    all: 'Все задачи',
    ...d.labels,
    other: 'Закрыл другой',
    past: 'Продлили после срока',
    moved: 'Менялся срок',
    before: 'Срок до создания',
    notes: 'С заметками',
  };
  function reset(f: Filter = 'all') {
    setFilter(f);
    setQuery('');
  }
  function focus(f: Filter) {
    reset(f);
    list.current?.scrollIntoView({ behavior: 'smooth' });
  }
  const results = g.ids
    .map((id) => d.rows[id])
    .filter((t) => {
      const meta = t[field];
      const match =
        filter === 'all' ||
        filter === meta.state ||
        (filter === 'other' && meta.other) ||
        (filter === 'past' && t.past > 0) ||
        (filter === 'moved' && t.changes > 0) ||
        (filter === 'before' && meta.before) ||
        (filter === 'notes' && d.notes[t.id]);
      return (
        match &&
        [t.id, t.kind, t.actor, t[field].pm, t.entityId, t[mode]]
          .join(' ')
          .toLowerCase()
          .includes(query.toLowerCase().trim().replace('#', ''))
      );
    });
  return (
    <div className="pm-scope">
      {!embedded && (
        <header>
          <div className="bound">
            <div className="brand">
              <span className="logo">SFF</span> Screen Factory Florida
            </div>
            <div className="context">
              {window.PM_DATA ? 'Копия для просмотра' : 'Локальная база'}
              <span className="dot" />
              Пилот
            </div>
          </div>
        </header>
      )}
      <div className="pm-main bound">
        {d.panels.day[pm].overview ? (
          <Overview
            Drawer={Drawer}
            key={params(d.period)}
            d={d}
            pm={pm}
            setPM={(p) => {
              setPM(p);
              reset();
            }}
            select={setSelected}
            review={
              !window.PM_DATA && api.decide
                ? () => setChecking(true)
                : undefined
            }
            tasks={() => {
              setMode('day');
              reset();
              breakdown.current?.scrollIntoView({ behavior: 'smooth' });
            }}
            channels={() =>
              activity.current?.scrollIntoView({ behavior: 'smooth' })
            }
            dates={
              !window.PM_DATA
                ? (close) => (
                    <Dates
                      p={d.period}
                      change={(q) => {
                        close();
                        void change(q);
                      }}
                      busy={loading}
                    />
                  )
                : undefined
            }
            loading={loading}
          />
        ) : (
          <>
            <div className="heading">
              <div>
                <h1>Контроль работы PM</h1>
                <div className="dates">
                  {d.start} — {d.end} · Флорида
                  {d.sync && !d.sync.ok && (
                    <span role="alert">
                      {' '}
                      · последняя синхронизация {d.sync.attempt} не удалась,
                      показан прежний срез
                    </span>
                  )}
                </div>
              </div>
              <div className="switch">
                {people.map((p) => (
                  <button
                    key={p}
                    aria-pressed={pm === p}
                    onClick={() => {
                      setPM(p);
                      reset();
                    }}
                  >
                    {names[p]}
                  </button>
                ))}
              </div>
            </div>
            {!window.PM_DATA && (
              <Dates
                key={params(d.period)}
                p={d.period}
                change={change}
                busy={loading}
              />
            )}
          </>
        )}
        {failed && (
          <p role="alert">
            Не удалось изменить период. Обновите страницу, чтобы получить
            доступные даты.
          </p>
        )}
        {!d.panels.day[pm].overview && mode === 'day' && g.kpi && (
          <section className="metrics panel">
            <div>
              <small>Предварительный KPI</small>
              <strong>
                {d.sync?.ok === false || d.missing > 0
                  ? 'Данные неполные'
                  : g.kpi.score === null
                    ? 'Нет оценки'
                    : g.kpi.score.toFixed(1).replace('.', ',') + ' / 10'}
              </strong>
              <small>
                {g.kpi.coverage} из 4 · случаев {g.kpi.size}
              </small>
            </div>
            {(Object.keys(g.kpi.items) as Category[]).map((k) => {
              const item = g.kpi!.items[k];
              return (
                <div key={k}>
                  <small>
                    {titles[k]} · вес {item.weight}
                  </small>
                  <strong>{pct(item.score)}</strong>
                  <small>
                    {item.total
                      ? item.ok + ' из ' + item.total
                      : k === 'task'
                        ? 'Нет оценённых задач'
                        : 'Нет проверок'}
                  </small>
                </div>
              );
            })}
            {!window.PM_DATA && api.decide && (
              <button disabled={loading} onClick={() => setChecking(true)}>
                Проверки
                <br />и журнал ↗
              </button>
            )}
          </section>
        )}
        <div className="top" ref={breakdown}>
          <section className="score panel">
            <div className="line">
              <h2>
                Задачи в срок{' '}
                <button
                  className="ico"
                  aria-label="Как считаем"
                  onClick={() => setInfo(true)}
                >
                  <Icon name="info" />
                </button>
              </h2>
              <div className="switch small">
                {(['day', 'last', 'first'] as const).map((m) => (
                  <button
                    key={m}
                    aria-pressed={mode === m}
                    onClick={() => {
                      setMode(m);
                      reset();
                    }}
                  >
                    {m === 'day'
                      ? 'До конца дня'
                      : m === 'last'
                        ? 'Последний'
                        : 'Первый'}
                  </button>
                ))}
              </div>
            </div>
            <div className="big">
              <strong>{pct(g.score)}</strong>
              <span>
                {g.ok} из {g.rated}
                <br />
                {mode === 'day' ? 'оценено за период' : 'по минутам'}
              </span>
              <div className="compare">
                {(['Jackie', 'Robert'] as const).map((p) => (
                  <button
                    key={p}
                    onClick={() => {
                      setPM(p);
                      reset();
                    }}
                  >
                    {p}
                    <b>{pct(d.panels[mode][p].score)}</b>
                  </button>
                ))}
              </div>
            </div>
            <div className="bar">
              {states.map((k, i) => (
                <span key={k} className={k} style={{ flexGrow: g.bars[i] }} />
              ))}
            </div>
            <div className="legend">
              {states.map((k) => (
                <button key={k} onClick={() => focus(k)}>
                  <i className={k} />
                  {d.labels[k]} <b>{g[k]}</b>
                </button>
              ))}
            </div>
          </section>
          <section className="panel risk">
            <h2>Требуют проверки</h2>
            {(mode === 'day'
              ? (['open', 'review', 'other'] as const)
              : (['open', 'past', 'other'] as const)
            ).map((k, i) => (
              <button key={k} onClick={() => focus(k)}>
                <b>{g[k]}</b>
                <span>
                  {
                    [
                      'Открыты после дедлайна',
                      mode === 'day'
                        ? 'Уточнить перенос или дату'
                        : 'Срок продлили после истечения',
                      'Закрыл другой сотрудник',
                    ][i]
                  }
                </span>
                <Icon name="arrow" />
              </button>
            ))}
          </section>
        </div>
        <div className="notice">
          <Icon name="info" />
          <span>
            {mode === 'day'
              ? 'Остаток дня, задачи на проверке и количество писем не влияют на балл. Сделки, ответы и риски проверяются вручную.'
              : 'Сравнение по точному времени срока. На KPI не влияет.'}
            {d.missing > 0 &&
              ' Неполная история во всём срезе — ' + d.missing + '.'}
          </span>
          <button onClick={() => setInfo(true)}>Методика</button>
        </div>
        <section ref={activity} className="activity panel">
          {(['call', 'sms', 'gmail', 'calendar'] as const).map((k) => {
            const v = a[k];
            return (
              <div key={k}>
                <span className="tile">
                  <Icon name={k} />
                </span>
                <div className="channel">
                  <span>
                    {{ call: 'Звонки', sms: 'SMS', gmail: 'Email', calendar: 'Календарь' }[k]}
                    {v && k !== 'calendar' && ' · всего ' + num(v.total)}
                  </span>
                  {!v ? (
                    <strong>Нет данных</strong>
                  ) : k === 'gmail' ? (
                    <>
                      <strong>Отправлено {num(v.outgoing)}</strong>
                      <small>Входящие {num(v.incoming)}</small>
                    </>
                  ) : k === 'calendar' ? (
                    <>
                      <strong>{num(v.total)}</strong>
                      <small>События за период</small>
                    </>
                  ) : (
                    <Communication kind={k} v={v} />
                  )}
                </div>
              </div>
            );
          })}
        </section>
        <section ref={list} className="panel list">
          <div className="tools">
            <h2>
              Задачи <span>{results.length}</span>
            </h2>
            <select
              aria-label="Фильтр задач"
              value={filter}
              onChange={(e) => setFilter(e.target.value as Filter)}
            >
              {(Object.keys(filters) as Filter[])
                .filter((k) => k !== 'notes' || !window.PM_DATA)
                .map((k) => (
                  <option value={k} key={k}>
                    {filters[k]}
                  </option>
                ))}
            </select>
            <label>
              <Icon name="search" />
              <input
                type="search"
                aria-label="Поиск"
                placeholder="Номер, тип, сотрудник"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
          </div>
          <div className="row captions">
            <span>Тип и номер</span>
            <span>Ответственный</span>
            <span>Срок · ET</span>
            <span>Переносы</span>
            <span>Кто закрыл</span>
            <span>Результат</span>
          </div>
          {results.map((t) => (
            <button
              key={t.id}
              disabled={loading}
              className="row task"
              onClick={() => setSelected(t.id)}
            >
              <span>
                <b>{t.kind}</b>{' '}
                <small>
                  #{t.id}
                  {d.notes[t.id] ? ' • заметка' : ''}
                </small>
              </span>
              <span>{t[field].pm}</span>
              <span>{t[mode].replace(/\.\d{4} /, ' · ')}</span>
              <span>{t.changes || '—'}</span>
              <span>{t.actor || '—'}</span>
              <span>
                <em className={t[field].state}>{d.labels[t[field].state]}</em>
              </span>
              <Icon name="arrow" />
            </button>
          ))}
          {!results.length && (
            <p className="no">
              По этому фильтру задач нет.{' '}
              <button onClick={() => reset()}>Показать все</button>
            </p>
          )}
        </section>
      </div>
      {checking && (
        <Drawer close={() => setChecking(false)}>
          <h2>Проверки и журнал</h2>
          <Review d={d} api={api} pm={pm} save={setData} />
        </Drawer>
      )}
      {selected && d.rows[selected] && (
        <Details
          d={d}
          t={d.rows[selected]}
          api={api}
          embedded={embedded}
          onClose={() => setSelected(undefined)}
          onSave={(v) => {
            setData(v);
            if (!v.rows[selected]) setSelected(undefined);
          }}
        />
      )}
      {info && (
        <Drawer close={() => setInfo(false)}>
          <h2>Как считаем сроки</h2>
          <p>
            В выборке {g.total} задач. По выбранному правилу закрыты с непустым
            результатом {g.ok}. Доля выполнения — {pct(g.score)}. Содержание
            результата не оценивалось.
          </p>
          <p>
            Из {g.closed} закрытых задач {g.other} закрыл другой сотрудник.
            Самостоятельно и в срок с результатом закрыто {g.personal}.
          </p>
          <p>
            Ответственного определяем на дату выбранного срока. При смене срока
            задачи могут попасть в другой период. Первый срок восстановлен из
            истории, последний учитывает все переносы к моменту среза.
          </p>
          <p>
            Задачи без результата выделены отдельно, если их закрыли вовремя.
            Причины для проверки могут пересекаться. Срок менялся хотя бы раз у{' '}
            {g.moved} задач. У {g.before} срок предшествует созданию.
          </p>
          <p>
            Внешний вызов идёт на телефонный номер, внутренний — на добавочный.
            Соединение может включать автоответчик. Входящие учитываем отдельно.
            SMS считаем по сообщениям, включая неудачные отправки. Разные номера
            считаем один раз за выбранный период по исходящим событиям каждого
            канала. Календарь показывает события, факт встречи требует
            подтверждения. Активность баллов не добавляет.
          </p>
          <p>
            В остаток дня включены и задачи на сегодня с ещё не наступившим
            сроком. В режиме «До конца дня» закрытие и результат до полуночи во
            Флориде считаются своевременными. Перенос на другой день требует
            основания. После подтверждения учитываем новый срок, при отказе
            сохраняем прежний. До решения спорная задача вне расчёта.
          </p>
          <p>
            Берём долю выполненных обязательств каждого вида, умножаем на вес,
            делим сумму на сумму весов видов с данными и умножаем на 10. Для
            команды складываем случаи обоих PM. Оценка предварительная, особенно
            при выборке меньше 10. Связанные со сделками задачи пока не отделены
            от самостоятельных. Состояние задач показано на конец периода,
            решения проверяющего — на сегодня.
          </p>
        </Drawer>
      )}
    </div>
  );
}

function Drawer({
  close,
  children,
}: {
  close: () => void;
  children: React.ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      onCancel={close}
      onClick={(e) => {
        if (e.target === dialog.current) close();
      }}
    >
      <article>
        <button className="exit ico" aria-label="Закрыть" onClick={close}>
          <Icon name="close" />
        </button>
        {children}
      </article>
    </dialog>
  );
}

function Details({
  d,
  t,
  api,
  embedded,
  onClose,
  onSave,
}: {
  d: Snapshot;
  t: Task;
  api: PanelApi;
  embedded: boolean;
  onClose: () => void;
  onSave: (v: Snapshot) => void;
}) {
  const [note, setNote] = useState(''),
    [error, setError] = useState(false),
    [busy, setBusy] = useState(false);
  async function save() {
    setBusy(true);
    setError(false);
    try {
      onSave(await api.addNote(t.id, d.snapshot, note, params(d.period)));
      setNote('');
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Drawer close={onClose}>
      <h2>
        {t.kind} · #{t.id}
      </h2>
      {['leads', 'contacts'].includes(t.entity) && t.entityId && (
        <a
          href={
            'https://screenfactory.amocrm.ru/' +
            t.entity +
            '/detail/' +
            t.entityId
          }
          target="_blank"
          rel="noreferrer"
        >
          {t.entity === 'leads' ? 'Сделка' : 'Контакт'} #{t.entityId} в amoCRM
          ↗
        </a>
      )}
      <dl>
        {Object.entries({
          Создана: t.created,
          'Первый срок': t.first,
          'Последний срок': t.last,
          'Ответственный на первый срок': t.firstInfo.pm || 'Другой сотрудник',
          'На последний срок': t.lastInfo.pm || 'Другой сотрудник',
          Закрыта: t.closed || 'Открыта',
          'Кто закрыл': t.actor || '—',
          'Результат сохранён': t.result || '—',
          'Продлений после срока': t.past,
        }).map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {!window.PM_DATA && (
        <>
          {t.moveKey && api.decide && (
            <>
              <h3>Проверка переносов</h3>
              <Review
                key={t.decision?.seq}
                d={d}
                api={api}
                task={t}
                save={onSave}
              />
            </>
          )}
          <h3>Заметки к обсуждению</h3>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void save();
            }}
          >
            <textarea
              value={note}
              placeholder="Что уточнить у руководителя?"
              onChange={(e) => setNote(e.target.value)}
              maxLength={1200}
            />
            <button disabled={!note.trim() || busy}>
              {embedded ? 'Сохранить' : 'Сохранить локально'}
            </button>
            {error && (
              <p role="alert">
                Не удалось сохранить. Обновите страницу и проверьте срез.
              </p>
            )}
          </form>
          {d.notes[t.id]?.map((n, i) => (
            <p className="note" key={i}>
              {n.note}
              <small>
                {n.created} UTC{n.author ? ' · ' + n.author : ''}
              </small>
            </p>
          ))}
        </>
      )}
      <h3>Передача ответственности</h3>
      {t.transfers.length ? (
        t.transfers.map(([at, from, to], i) => (
          <p key={i}>
            {at} · {from} → {to}
          </p>
        ))
      ) : (
        <p>Передач не было.</p>
      )}
      <h3>История сроков · {t.changes}</h3>
      {t.changes === 0 ? (
        <p>Срок не менялся.</p>
      ) : (
        t.moves.map(([at, who, from, to], i) => (
          <p className="event" key={i}>
            <b>
              {at} · {who}
            </b>
            <br />
            {from} → {to}
          </p>
        ))
      )}
    </Drawer>
  );
}
const titles = {
  deal: 'Контроль сделок',
  task: 'Задачи',
  response: 'Ответы клиентам',
  risk: 'Эскалации',
  move: 'Перенос',
};
const actions = {
  accept: 'Подтверждено',
  reject: 'Отклонено',
  undo: 'Отменено',
};
function params(p: Pick<Period, 'since' | 'until'>) {
  return '?since=' + p.since + '&until=' + p.until;
}
function Dates({
  p,
  change,
  busy,
}: {
  p: Period;
  change: (q: string) => void;
  busy: boolean;
}) {
  const [since, setSince] = useState(p.since),
    [until, setUntil] = useState(p.until);
  const previous = new Date(Date.parse(p.max) - 86400000)
    .toISOString()
    .slice(0, 10);
  const month = p.max.slice(0, 7) + '-01';
  const year = p.max.slice(0, 4) + '-01-01';
  return (
    <form
      className="period"
      onSubmit={(e) => {
        e.preventDefault();
        change(params({ since, until }));
      }}
    >
      <label>
        С{' '}
        <input
          type="date"
          required
          min={p.min}
          max={p.max}
          value={since}
          onChange={(e) => setSince(e.target.value)}
        />
      </label>
      <label>
        По{' '}
        <input
          type="date"
          required
          min={since || p.min}
          max={p.max}
          value={until}
          onChange={(e) => setUntil(e.target.value)}
        />
      </label>
      <button disabled={busy}>{busy ? 'Загрузка…' : 'Применить'}</button>
      {[
        [p.max, 'День среза', p.max],
        ...(p.min < p.max ? [[previous, 'Вчера', previous]] : []),
        [p.week, '7 дней'],
        ...(p.min <= month ? [[month, 'Этот месяц']] : []),
        ...(p.min <= year ? [[year, 'Этот год']] : []),
        [p.min, 'Весь период'],
      ].map(([from, name, to = p.max]) => (
        <button
          className="preset"
          disabled={busy}
          type="button"
          key={name}
          onClick={() => {
            setSince(from);
            setUntil(to);
            change(
              from === p.min && to === p.max
                ? ''
                : params({ since: from, until: to }),
            );
          }}
        >
          {name}
        </button>
      ))}
    </form>
  );
}
function Review({
  d,
  api,
  pm,
  task,
  save,
}: {
  d: Snapshot;
  api: PanelApi;
  pm?: PM;
  task?: Task;
  save: (d: Snapshot) => void;
}) {
  const [entry, setEntry] = useState<Entry>();
  const [error, setError] = useState(false),
    [busy, setBusy] = useState(false);
  const current = task?.decision ?? entry;
  const matches = (x: Entry) =>
    task ? x.ref === task.moveKey : pm === 'team' || pm === x.pm;
  const [kind, setKind] = useState('deal');
  const guide: Record<string, string> = {
    deal: 'Проверьте результат или этап сделки. Для ожидания укажите причину, ответственного и дату следующего шага.',
    response:
      'Проверьте, дан ли содержательный ответ в течение 4 рабочих часов.',
    risk: 'Проверьте, передан ли риск руководителю в течение часа.',
    move: 'Подтвердите всю цепочку переносов, если причина и согласование до срока подтверждены. При отказе действует прежний срок.',
  };
  return (
    <>
      {!task && (
        <>
          <p>
            Добавьте одно обязательство с наступившим сроком. Используйте
            уникальный номер события. Не дублируйте уже учтённую задачу.
          </p>
          {d.cases.filter(matches).map((x) => (
            <button className="case" key={x.seq} onClick={() => setEntry(x)}>
              {titles[x.kind]} №{x.ref} · {x.pm} · {x.due} · {actions[x.action]}{' '}
              ↗
            </button>
          ))}
          {entry && (
            <button onClick={() => setEntry(undefined)}>
              + Новая проверка
            </button>
          )}
        </>
      )}
      <form
        className="verdict"
        key={current?.seq ?? 0}
        onSubmit={async (e) => {
          e.preventDefault();
          const form = e.currentTarget,
            f = new FormData(form);
          setBusy(true);
          setError(false);
          try {
            const body = {
              ...Object.fromEntries(f),
              kind: task ? 'move' : (entry?.kind ?? kind),
              ref: task?.moveKey ?? entry?.ref ?? f.get('ref'),
              previous: current?.seq ?? 0,
            } as Decision;
            const next = await api.decide!(body, params(d.period));
            save(next);
            form.reset();
            setEntry(undefined);
            setKind('deal');
          } catch {
            setError(true);
          } finally {
            setBusy(false);
          }
        }}
      >
        {!task && (
          <>
            {entry ? (
              <b>
                {titles[entry.kind]} №{entry.ref}
              </b>
            ) : (
              <>
                <select
                  aria-label="Вид обязательства"
                  value={kind}
                  onChange={(e) => setKind(e.target.value)}
                >
                  {(['deal', 'response', 'risk'] as const).map((k) => (
                    <option key={k} value={k}>
                      {titles[k]}
                    </option>
                  ))}
                </select>
                <input
                  required
                  name="ref"
                  maxLength={100}
                  placeholder="Номер события"
                />
              </>
            )}
            <select
              name="pm"
              aria-label="Ответственный"
              defaultValue={entry?.pm ?? (pm === 'team' ? '' : pm)}
              required
            >
              <option value="">Выберите PM</option>
              <option>Jackie</option>
              <option>Robert</option>
            </select>
            <label>
              Дата срока{' '}
              <input
                type="date"
                required
                name="due"
                min={d.period.since}
                max={d.period.until}
                defaultValue={entry?.due}
              />
            </label>
          </>
        )}
        <small>{guide[task ? 'move' : (entry?.kind ?? kind)]}</small>
        <select name="action" aria-label="Решение" required defaultValue="">
          <option value="" disabled>
            Решение
          </option>
          <option value="accept">
            {task ? 'Подтвердить перенос' : 'Выполнено в срок'}
          </option>
          <option value="reject">
            {task ? 'Отклонить перенос' : 'Нарушение'}
          </option>
          {current && current.action !== 'undo' && (
            <option value="undo">Отменить решение</option>
          )}
        </select>
        <textarea
          required
          name="proof"
          maxLength={1200}
          placeholder="Основание и источник проверки"
        />
        <button disabled={busy}>Сохранить решение</button>
        {error && (
          <p role="alert">
            Проверьте заполнение и уникальность номера. Если решение изменилось,
            обновите страницу.
          </p>
        )}
      </form>
      <h3>История решений</h3>
      {d.journal.filter(matches).map((x) => (
        <p className="note" key={x.seq}>
          {titles[x.kind]} №{x.ref.split('/')[0]} · {x.pm} · {x.due}
          <br />
          <b>{actions[x.action]}</b> · {x.proof}
          <br />
          <small>
            {x.author} · {x.created} UTC
          </small>
        </p>
      ))}
    </>
  );
}
function Communication({ kind, v }: { kind: 'call' | 'sms'; v: Activity }) {
  return (
    <>
      <strong>
        {kind === 'call' ? 'Исходящие' : 'Отправлено'} {num(v.outgoing)}
      </strong>
      {v.uniqueNumbers === undefined ? (
        <small>Входящие — {num(v.incoming)} · без разбивки</small>
      ) : kind === 'call' ? (
        <>
          <small>
            Внешние <b>{v.external}</b> · Внутренние <b>{v.internal}</b>
            {!!v.unknown && ' · Не определено ' + v.unknown}
          </small>
          <small>
            Соединений {v.connected} · Внешних номеров {v.uniqueNumbers}
          </small>
          <div className="inbound">
            Входящие <b>{v.incoming}</b>
          </div>
          <small>
            Принято {v.accepted} · Пропущено {v.missed} · Голосовая почта{' '}
            {v.voicemail}
            {!!v.otherInbound && ' · Прочие ' + v.otherInbound}
          </small>
        </>
      ) : (
        <>
          <small>
            Доставлено <b>{v.delivered}</b> · Ошибки <b>{v.failed}</b>
            {!!v.unconfirmed && ' · Без подтверждения ' + v.unconfirmed}
          </small>
          <small>Разных номеров получателей {v.uniqueNumbers}</small>
          <div className="inbound">
            Получено <b>{v.incoming}</b>
          </div>
        </>
      )}
    </>
  );
}
