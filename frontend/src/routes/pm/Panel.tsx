import { useEffect, useRef, useState } from 'react';
import '@fontsource/manrope/latin-500.css';
import '@fontsource/manrope/cyrillic-500.css';
import '@fontsource/manrope/latin-700.css';
import '@fontsource/manrope/cyrillic-700.css';
import './pm.css';

type Mode = 'first' | 'last';
type PM = 'team' | 'Jackie' | 'Robert';
type State = 'ok' | 'late' | 'open' | 'empty';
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
  first: string;
  last: string;
  moves: string[][];
  transfers: string[][];
  firstInfo: Info;
  lastInfo: Info;
};
type Group = Record<State, number> & {
  total: number;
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
type Activity = { total: number; incoming: number; outgoing: number };
type Snapshot = {
  start: string;
  end: string;
  snapshot: number;
  missing: number;
  rows: Record<number, Task>;
  labels: Record<State, string>;
  panels: Record<Mode, Record<PM, Group>>;
  work: Record<
    PM,
    Partial<Record<'call' | 'sms' | 'calendar' | 'gmail', Activity>>
  >;
  notes: Record<number, { note: string; created: string; author?: string }[]>;
  sync?: { attempt: string; ok: boolean };
};
export type PanelApi = {
  load: () => Promise<Snapshot>;
  addNote: (task: number, snapshot: number, note: string) => Promise<Snapshot>;
};
export type { Snapshot as PmSnapshot };
const localApi: PanelApi = {
  load: () =>
    fetch('/api/pm').then((r) => {
      if (!r.ok) throw Error();
      return r.json();
    }),
  addNote: async (task, snapshot, note) => {
    const r = await fetch('/api/pm/' + task + '/notes', {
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
const states: State[] = ['ok', 'late', 'open', 'empty'];
const icons = {
  call: 'M6 3h3l2 5-2 2a15 15 0 0 0 5 5l2-2 5 2v3q0 3-3 3C10 20 4 14 3 6q0-3 3-3Z',
  sms: 'M4 4h16a1 1 0 0 1 1 1v12H9l-6 4V5a1 1 0 0 1 1-1ZM7 9h10M7 13h6',
  calendar: 'M4 5h16v16H4zM4 10h16M8 3v4m8-4v4M8 14h1m4 0h1m-6 3h1',
  gmail: 'M3 5h18v14H3zM3 6l9 7 9-7',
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
  const [mode, setMode] = useState<Mode>('last');
  const [filter, setFilter] = useState<Filter>('all');
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<number>();
  const [info, setInfo] = useState(false);
  const list = useRef<HTMLElement>(null);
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
    field = mode === 'last' ? 'lastInfo' : 'firstInfo';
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
        <div className="heading">
          <div>
            <h1>Контроль работы PM</h1>
            <div className="dates">
              {d.start} — {d.end} · Флорида
              {d.sync && !d.sync.ok && (
                <span role="alert">
                  {' '}
                  · последняя синхронизация {d.sync.attempt} не удалась, показан
                  прежний срез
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
        <div className="top">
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
                {(['last', 'first'] as const).map((m) => (
                  <button
                    key={m}
                    aria-pressed={mode === m}
                    onClick={() => {
                      setMode(m);
                      reset();
                    }}
                  >
                    {m === 'last' ? 'Последний срок' : 'Первый срок'}
                  </button>
                ))}
              </div>
            </div>
            <div className="big">
              <strong>{pct(g.score)}</strong>
              <span>
                {g.ok} из {g.total}
                <br />
                цель 95%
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
            {(['open', 'past', 'other'] as const).map((k, i) => (
              <button key={k} onClick={() => focus(k)}>
                <b>{g[k]}</b>
                <span>
                  {
                    [
                      'Открыты после дедлайна',
                      'Срок продлили после истечения',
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
            Общая оценка пока недоступна. Согласования переносов и качество
            ответов не проверены.
            {d.missing > 0 && ' Неполная история задач — ' + d.missing + '.'}
          </span>
          <button onClick={() => setInfo(true)}>Методика</button>
        </div>
        <section className="activity panel">
          {(['call', 'sms', 'calendar', 'gmail'] as const).map((k) => {
            const v = a[k];
            return (
              <div key={k}>
                <span className="tile">
                  <Icon name={k} />
                </span>
                <div>
                  <span>
                    {
                      {
                        call: 'Звонки',
                        sms: 'SMS',
                        calendar: 'Календарь',
                        gmail: 'Gmail',
                      }[k]
                    }
                  </span>
                  <strong>
                    {!v
                      ? 'Нет данных'
                      : k === 'gmail'
                        ? 'Подключён'
                        : num(v.total)}
                  </strong>
                  <small>
                    {!v
                      ? 'Проверьте источник'
                      : k === 'calendar'
                        ? 'События за период'
                        : k === 'gmail'
                          ? 'Ответы не оценены'
                          : v.incoming + ' вх. · ' + v.outgoing + ' исх.'}
                  </small>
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
      {selected && (
        <Details
          d={d}
          t={d.rows[selected]}
          api={api}
          embedded={embedded}
          onClose={() => setSelected(undefined)}
          onSave={setData}
        />
      )}
      {info && (
        <Drawer close={() => setInfo(false)}>
          <h2>Как считаем сроки</h2>
          <p>
            В выборке {g.total} задач. До дедлайна закрыты с непустым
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
            В звонки входят все попытки и голосовая почта. SMS включают попытки
            доставки. Календарь показывает события, факт встречи требует
            подтверждения. Активность баллов не добавляет.
          </p>
          <p>
            Показан один компонент из четырёх. Для оценки из десяти нужны также
            контроль сделок, ответы клиентам и эскалация рисков.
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
      onSave(await api.addNote(t.id, d.snapshot, note));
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
