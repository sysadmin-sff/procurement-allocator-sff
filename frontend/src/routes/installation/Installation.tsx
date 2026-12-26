import { useLiveRefresh } from '../../hooks/useLiveRefresh';
import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { useParams, useSearchParams, Link } from 'react-router-dom';
import { http } from '../../api/client';
import s from './Installation.module.css';

type Values = Record<string, number | string | null>;
type Row = Values & { id: string; C: string; version: number };
type ReviewRow = Values & { id: string; review: string };
type SummaryValues = { stats: Values; types: Record<string, Values> };
type Period = SummaryValues & { combined?: SummaryValues; concrete?: Values };
type Month = Period & { month: number; name: string; rows: Row[] };
type Report = {
  year: number;
  years: number[];
  month: number;
  updated: string | null;
  stale: boolean;
  unmatched: number;
  crm?: boolean;
  months: Month[];
  annual?: Period;
  withConcrete?: boolean;
  undated: Row[];
  history?: Row[];
  can_manage?: boolean;
  trash?: Row[];
  comparisons?: Record<string, Values[]>;
  review?: (Row | ReviewRow)[];
};
const columns: Record<string, string> = {
  C: 'Проект',
  D: 'Начало',
  E: 'Окончание',
  F: 'Тип',
  K: 'Бригада',
  L: 'Доход',
  AG: 'Расход',
  AI: 'Прибыль',
  AH: 'Затраты, %',
  G: 'Площадь, ft²',
  H: 'Цена / ft²',
  I: 'Материалы / ft²',
  J: 'Монтаж / ft²',
  M: 'План материалов',
  N: 'План мат., %',
  O: 'План работ',
  P: 'План работ, %',
  Q: 'Закупка',
  R: 'Дозакупка',
  S: 'Освещение',
  T: 'Возврат',
  U: 'Итог закупки',
  V: 'Инж. план',
  W: 'Инж. план, %',
  X: 'Пермит',
  Y: 'Пермит, %',
  Z: 'Материалы',
  AA: 'Материалы, %',
  AB: 'Монтаж',
  AC: 'Монтаж, %',
  AD: 'Комиссия',
  AJ: 'Особенности монтажа',
};
const costSources: Record<string, string> = {
  V: 'Стоимость инж. плана',
  X: 'Стоимость пермита',
  Z: 'Факт закупки + дозакупка + освещение − возврат',
  AB: 'Монтаж · Итоговая сумма (Total)',
  AD: 'Финансы · Комиссии',
};
const manual = ['F', 'V', 'X', 'Z', 'AB', 'AD', 'AJ'];
const calculated = 'H I J N P U W Y AA AC AG AH AI'.split(' ');
const labels: Record<string, string> = {
  ...columns,
  plan: 'План',
  count: 'Проекты',
  progress: 'Выполнение',
  margin: 'Маржа',
};
const cash = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
});
function workLabel(type: string, overhead = false) {
  if (type !== 'Прочее') return type;
  return overhead ? 'Прочие расходы отдела' : 'Прочие типы работ';
}

function fmt(key: string, value: Values[string]) {
  if (value == null || value === '') return '—';
  if (typeof value === 'string')
    return ['D', 'E'].includes(key) ? value.split('-').reverse().join('.') : value;
  if (key.startsWith('n_') || ['count', 'G'].includes(key)) return value.toLocaleString('ru');
  return ['share', 'progress', 'margin', 'N', 'P', 'W', 'Y', 'AA', 'AC', 'AH'].includes(key)
    ? value + '%'
    : cash.format(value);
}
const colors = ['#147767', '#527ed2', '#ce7232', '#9366bb'];
function ClassicChart({
  title,
  keys,
  months,
  current,
  choose,
  bars = false,
}: {
  title: string;
  keys: string[];
  months: Month[];
  current: number;
  choose: (m: number) => void;
  bars?: boolean;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const [hidden, setHidden] = useState<string[]>([]);
  const selected = months[(hover ?? current) - 1];
  const visible = keys.filter((k) => !hidden.includes(k));
  const vals = months.flatMap((m) => visible.map((k) => Number(m.stats[k] ?? 0)));
  const max = Math.max(1, ...vals),
    min = Math.min(0, ...vals);
  const y = (v: number) => 140 - (125 * (v - min)) / (max - min);
  const x = (i: number) => 58 + i * 40;
  return (
    <section className={s.panel}>
      <h2>{title}</h2>
      <div className={s.legend}>
        <strong>{selected.name}</strong>
        {keys.map((key, i) => (
          <button
            key={key}
            aria-pressed={!hidden.includes(key)}
            onClick={() =>
              setHidden(hidden.includes(key) ? hidden.filter((k) => k !== key) : [...hidden, key])
            }
          >
            <i style={{ background: colors[i] }} />
            {labels[key]} <b>{fmt(key, selected.stats[key])}</b>
          </button>
        ))}
      </div>
      <svg viewBox="0 0 530 170" role="img" aria-label={title}>
        {[max, (max + min) / 2, min].map((v, i) => (
          <g key={i}>
            <line x1="40" x2="528" y1={y(v)} y2={y(v)} stroke="#e2e8ea" />
            <text x="36" textAnchor="end" y={y(v) + 4}>
              {v.toLocaleString('en-US', { notation: 'compact', maximumFractionDigits: 1 })}
            </text>
          </g>
        ))}
        <rect x={x(selected.month - 1) - 19} y="6" width="38" height="140" rx="4" fill="#eef3f4" />
        {keys.map((key, i) =>
          hidden.includes(key) ? null : (
            <g key={key} fill={colors[i]}>
              {!bars && (
                <path
                  stroke={colors[i]}
                  fill="none"
                  strokeWidth="2.3"
                  d={months
                    .map((m, j) =>
                      m.stats[key] == null
                        ? ''
                        : (j === 0 || months[j - 1].stats[key] == null ? 'M' : 'L') +
                          x(j) +
                          ' ' +
                          y(Number(m.stats[key])),
                    )
                    .join(' ')}
                />
              )}
              {months.map((m, j) => {
                const v = m.stats[key];
                if (v == null) return null;
                return bars ? (
                  <rect
                    key={j}
                    x={x(j) - 8 + i * 10}
                    y={Math.min(y(Number(v)), y(0))}
                    width={keys.length === 1 ? 16 : 9}
                    height={Math.abs(y(Number(v)) - y(0))}
                    rx="2"
                  />
                ) : (
                  <circle key={j} cx={x(j)} cy={y(Number(v))} r="3" />
                );
              })}
            </g>
          ),
        )}
        {months.map((m, i) => (
          <g key={m.month}>
            <text x={x(i)} y="162" textAnchor="middle">
              {m.name.slice(0, 3)}
            </text>
            <rect
              x={x(i) - 19}
              width="39"
              y="0"
              height="168"
              fill="transparent"
              cursor="pointer"
              onMouseEnter={() => setHover(m.month)}
              onMouseLeave={() => setHover(null)}
              onClick={() => choose(m.month)}
            />
          </g>
        ))}
      </svg>
    </section>
  );
}
const Tremor = lazy(() => import('./TremorOverview'));
const Chart = lazy(() => import('./MonthlyChart'));
function SheetDashboard({
  report,
  month,
  annual,
  choose,
}: {
  report: Report;
  month: Month;
  annual: boolean;
  choose: (m: number) => void;
}) {
  const period = annual && report.annual ? report.annual : month;
  const rows: [string, Values][] = [
    ['Всего', period.stats],
    ...Object.entries(period.types).filter(
      ([type, v]) => !['Доп. работы', 'Без типа', 'Прочее'].includes(type) || v.rows,
    ),
  ];
  const names = ['New Cage', 'Repair', 'Motorized', ...(report.withConcrete ? ['Бетон'] : [])];
  for (const type of ['Доп. работы', 'Прочее', 'Без типа']) {
    if (report.months.some((m) => m.types[type]?.count)) names.push(type);
  }
  const series = ['New Cage', 'Repair', 'Бетон', 'Доп. работы', 'Прочее', 'Без типа', 'Motorized'];
  const counts = names.map((name) => 'n_' + series.indexOf(name));
  const months = report.months.map((m) => ({
    ...m,
    stats: {
      ...m.stats,
      ...Object.fromEntries(names.map((name, i) => [counts[i], m.types[name]?.count ?? 0])),
    },
  }));
  const chartLabels = { ...labels, ...Object.fromEntries(names.map((name, i) => [counts[i], workLabel(name)])) };
  const chart = (title: string, keys: string[]) => (
    <Chart
      key={title}
      title={title}
      keys={keys}
      months={months}
      current={annual ? 0 : month.month}
      choose={choose}
      fmt={fmt}
      labels={chartLabels}
      sheet
    />
  );
  const concrete = period.concrete;
  return (
    <Suspense fallback={<div>Загрузка графиков…</div>}>
      <div className={s.sheetGrid}>
        {chart('План-факт выполнения проектов, $', ['plan', 'L'])}
        <section className={s.sheetSummary}>
          <h2>
            {annual ? 'Весь год' : month.name} · {report.year}
          </h2>
          <div className={s.scroll}>
            <table>
              <thead>
                <tr>
                  <th>План на период</th>
                  <th>Факт за период</th>
                  <th>Проекты</th>
                  <th>Профит</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(([type, v], i) => (
                  <tr key={type}>
                    <th>{i ? workLabel(type) : fmt('plan', v.plan)}</th>
                    <td>
                      {fmt('L', v.L)}
                      <small>
                        {v.overhead && !v.L
                          ? 'Общие расходы'
                          : i
                          ? fmt('share', v.share) + ' от факта'
                          : fmt('progress', v.progress) + ' от плана'}
                      </small>
                    </td>
                    <td>{v.overhead ? '—' : fmt('count', v.count)}</td>
                    <td>
                      {fmt('AI', v.AI)}
                      <small>{v.overhead ? 'Влияние на прибыль' : 'Маржа ' + fmt('margin', v.margin)}</small>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <table>
              <thead>
                <tr>
                  <th>Тип</th>
                  <th>Общие затраты</th>
                  <th>Пермит</th>
                  <th>Материалы</th>
                  <th>Монтаж</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(([type, v]) => (
                  <tr key={type}>
                    <th>
                      {workLabel(type)}
                      {!!v.overhead && <small>от выручки периода</small>}
                    </th>
                    {[
                      ['AH', 'AG'],
                      ['Y', 'X'],
                      ['AA', 'Z'],
                      ['AC', 'AB'],
                    ].map(([pct, key]) => (
                      <td key={key}>
                        {fmt(pct, v[pct])}
                        <small>{fmt(key, v[key])}</small>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {concrete && !report.withConcrete && (
            <details className={s.separate}>
              <summary>Бетон отдельно · вне итогов</summary>
              <div>
                {['count', 'L', 'AG', 'AI', 'margin'].map((k) => (
                  <span key={k}>
                    {labels[k]} <b>{fmt(k, concrete[k])}</b>
                  </span>
                ))}
              </div>
            </details>
          )}
        </section>
        {chart('Количество выполненных проектов', counts)}
        {chart('Динамика доли затрат, %', ['AH', 'Y', 'AA', 'AC'])}
        {chart('Динамика дохода, расхода и профита, $', ['L', 'AG', 'AI'])}
        {chart('Динамика затрат, $', ['AG', 'X', 'Z', 'AB'])}
      </div>
    </Suspense>
  );
}

function Summary({ month }: { month: Month }) {
  const keys = ['L', 'count', 'AG', 'X', 'Z', 'AB', 'AI', 'margin'];
  return (
    <section className={s.panel}>
      <h2>Структура затрат · {month.name.toLowerCase()}</h2>
      <div className={s.scroll}>
        <table>
          <thead>
            <tr>
              <th>Тип проекта</th>
              {keys.map((k) => (
                <th key={k}>{labels[k]}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {[...Object.entries(month.types), ['Всего', month.stats] as [string, Values]].map(
              ([name, stats]) => (
                <tr key={name} className={name === 'Всего' ? s.total : undefined}>
                  <th>{workLabel(name)}</th>
                  {keys.map((k) => (
                    <td key={k}>{fmt(k, stats[k])}</td>
                  ))}
                </tr>
              ),
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
type SaveCell = (row: Row, field: string, value: string) => Promise<number>;

function EditableCell({ row, field, save }: { row: Row; field: string; save: SaveCell }) {
  const [draft, setDraft] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<{ version: number; value: string } | null>(null);
  const original = useRef(row);
  const cancel = useRef(false);

  const label = columns[field] + ' · ' + row.C;
  const awaiting = pending && row.version < pending.version ? pending : null;
  const raw = awaiting?.value ?? String(row[field] ?? '');
  const options = field === 'F' ? ['New Cage', 'Repair', 'Motorized', 'Бетон', 'Доп. работы', 'Прочее'] : null;

  async function commit(value: string) {
    if (busy || cancel.current) return;
    if (value === String(original.current[field] ?? '')) {
      setDraft(null);
      setError('');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const version = await save(original.current, field, value);
      setPending({ version, value });
      setDraft(null);
    } catch (err) {
      setDraft(value);
      setError(err instanceof Error ? err.message : 'Не удалось сохранить');
    } finally {
      setBusy(false);
    }
  }
  const common = {
    'aria-label': label,
    'aria-invalid': !!error,
    'data-field': field,
    'data-editing': draft !== null || undefined,
    className: s.cellEdit,
    disabled: busy,
    onFocus: (e: React.FocusEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => {
      cancel.current = false;
      if (draft === null) {
        original.current = awaiting ? { ...row, [field]: raw, version: awaiting.version } : row;
        setDraft(raw);
      }
      if (e.currentTarget instanceof HTMLInputElement && e.currentTarget.type !== 'date')
        e.currentTarget.select();
    },
    onKeyDown: (e: React.KeyboardEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => {
      if (e.nativeEvent.isComposing) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        cancel.current = true;
        setDraft(null);
        setError('');
        e.currentTarget.blur();
      } else if (e.key === 'Enter' && !e.shiftKey && !options) {
        e.preventDefault();
        const cell = e.currentTarget;
        const inputs = Array.from(
          cell.closest('table')!.querySelectorAll<HTMLElement>('[data-field="' + field + '"]'),
        );
        const next = inputs[inputs.indexOf(cell) + 1];
        if (next) next.focus();
        else cell.blur();
      }
    },
  };
  const dateField = field === 'D' || field === 'E';
  const textProps = {
    ...common,
    value: dateField ? (draft ?? raw) : (draft ?? awaiting?.value ?? fmt(field, row[field])),
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setDraft(e.target.value),
    onBlur: (e: React.FocusEvent<HTMLInputElement | HTMLTextAreaElement>) => {
      if (draft !== null) void commit(e.target.value);
    },
  };
  return (
    <>
      {options ? (
        <select
          {...common}
          value={draft ?? raw}
          onBlur={() => {
            if (!error && !busy) setDraft(null);
          }}
          onChange={(e) => {
            setDraft(e.target.value);
            void commit(e.target.value);
          }}
        >
          <option value="">—</option>
          {raw && !options.includes(raw) && <option>{raw}</option>}
          {options.map((t) => (
            <option key={t} value={t}>{workLabel(t, !!row.other)}</option>
          ))}
        </select>
      ) : dateField ? (
        <input {...textProps} type="date" required={field === 'E' && !row.manual} />
      ) : field === 'C' || field === 'K' ? (
        <input {...textProps} type="text" maxLength={2000} required={field === 'C'} placeholder="—" />
      ) : field === 'AJ' ? (
        <textarea
          {...textProps}
          value={draft ?? raw}
          rows={draft === null ? 1 : 3}
          maxLength={2000}
          placeholder="—"
        />
      ) : (
        <input {...textProps} inputMode="decimal" placeholder="—" />
      )}
      {error && (
        <small className={s.cellError} role="alert">
          {error} · Esc для отмены
        </small>
      )}
    </>
  );
}
function isReview(row: Row | ReviewRow): row is ReviewRow {
  return typeof row.review === 'string';
}
function editable(row: Row | ReviewRow, key: string): row is Row {
  return (
    !isReview(row) &&
    !row.deleted_at &&
    !(key === 'F' && row.id.endsWith('_motorized')) &&
    !row['origin_' + key] &&
    (manual.includes(key) || ((!!row.other || !!row.manual) && !calculated.includes(key)))
  );
}
const reasons: Record<string, string> = {
  same: 'Совпали номер, окончание и выручка',
  number: 'Совпал номер · сверить даты и суммы',
  similar: 'Похожий номер · разные пометки',
  ready: 'Есть окончание · проверить суммы',
  closed: 'Сделка закрыта · проверить дату окончания',
  started: 'Есть начало · нет окончания',
  undated: 'Нет обеих дат',
  unnumbered: 'Нет номера сделки',
  lost: 'Закрыто без реализации',
  missing: 'CRM не вернула сделку по ID',
};

function gaps(row: Values) {
  return ['L', 'Z', 'AB'].filter((k) => row[k] == null).map((k) => columns[k]).join(', ');
}

function normalizeSearch(text: string) {
  return text.trim().toLowerCase().replace(/^#\s*/, '').replace(/\s+/g, ' ')
    .replace(/^(\d{2})-(\d{2})(?=$|\s)/, '$1$2');
}

function searchLink(row: Values) {
  const name = String(row.C ?? '').trim();
  const number = normalizeSearch(name).match(/^#?\s*(\d+)(?=$|[ /-])/);
  const q = number ? '#' + number[1]
    : !name || name.includes('без номера') ? String(row.A ?? '').split('_')[0] : name;
  return '/installation/projects?' + new URLSearchParams({ month: 'search', q });
}

function searchGroups(report: Report) {
  const years = new Map<string, Row[]>();
  for (const row of [...report.months.flatMap((m) => m.rows), ...(report.history ?? [])]) {
    const year = String(row.E || report.year).slice(0, 4);
    if (!years.has(year)) years.set(year, []);
    years.get(year)!.push(row);
  }
  return [
    ...Array.from(years.keys()).sort().reverse().map((year) => ({
      name: 'В реестре · ' + year, rows: years.get(year)!, stats: null,
    })),
    { name: 'В реестре · без окончания', rows: report.undated, stats: null },
    { name: 'На проверке · все годы', rows: report.review ?? [], stats: null },
    { name: 'Корзина · вне итогов', rows: report.trash ?? [], stats: null },
  ];
}

const receiptDate = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'America/New_York', day: '2-digit', month: '2-digit', year: 'numeric',
  hour: '2-digit', minute: '2-digit',
});

function workPeriod(row: Row | ReviewRow) {
  const date = String(row.E || row.D || '');
  if (!date) return <span>Без дат</span>;
  const [year, month] = date.split('-');
  return (
    <Link target="_blank" rel="noopener noreferrer"
      to={'/installation/projects?year=' + year + '&month=' + Number(month)}>
      {row.E ? 'Окончание' : 'Начало'} · {month}.{year} ↗
    </Link>
  );
}

function projectLists(report: Report) {
  const all = [...report.months.flatMap((m) => m.rows), ...(report.history ?? []),
    ...report.undated, ...(report.review ?? [])];
  const permit = all.filter((r) => r.permit).sort((a, b) => String(a.A).localeCompare(String(b.A)));
  const repeated = all.filter((r) => r.repeat_key).sort((a, b) =>
    Number(b.repeat_kind === 'same') - Number(a.repeat_kind === 'same') ||
    String(a.repeat_key).localeCompare(String(b.repeat_key), 'ru', { numeric: true }));
  const incoming = all.filter((row) => row.origin_queue === 'crm')
    .sort((a, b) => String(b.received_at ?? '').localeCompare(String(a.received_at ?? '')));
  return { permit, repeated, incoming };
}

function TrashDialog({ row, close, done }: {
  row: Row;
  close: () => void;
  done: (message: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const restore = !!row.deleted_at;
  const action = restore ? 'Восстановить' : 'Удалить';
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    node.querySelector('button')?.focus();
    return () => node.close();
  }, []);
  async function submit() {
    if (busy || error) return;
    setBusy(true);
    try {
      await http.post('/installation/projects/' + encodeURIComponent(row.id) +
        (restore ? '/restore' : '/trash'), { version: row.version, confirmed: true });
      done(restore ? 'Строка восстановлена' : 'Строка перенесена в корзину');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Обновите список и проверьте строку.');
      setBusy(false);
    }
  }
  return (
    <dialog ref={dialog} className={s.trashDialog} data-editing="true"
      aria-labelledby="trash-title" onCancel={(event) => {
        event.preventDefault();
        if (!busy) close();
      }}>
      <h2 id="trash-title">{action} строку?</h2>
      <h3>{row.C}</h3>
      <p>{workLabel(String(row.F || 'Без типа'))} · {row.A ? 'ID ' + row.A : row.id}</p>
      <p>Окончание · {fmt('E', row.E)}</p>
      <dl>
        <div><dt>Выручка</dt><dd>{fmt('L', row.L)}</dd></div>
        <div><dt>Затраты</dt><dd>{fmt('AG', row.AG)}</dd></div>
        <div><dt>Прибыль</dt><dd>{fmt('AI', row.AI)}</dd></div>
      </dl>
      <p className={s.notice}>
        {row.motor_disabled ? 'Статус Motorized скрывает работу. Она останется вне итогов.'
          : row.pending ? 'Строка на проверке. Итоги не изменятся.'
          : !row.E ? 'Нет даты окончания. Итоги не изменятся.'
          : (restore ? 'Суммы снова войдут в отчёт' : 'Суммы будут исключены из отчёта') +
            (row.concrete ? ' с бетоном.' : '.')}
      </p>
      <p>Действие касается только этой строки аналитики. CRM, Гант и связанные работы не изменятся.
        {!restore && ' Строку можно восстановить из корзины.'}</p>
      {error && <p role="alert">{error}</p>}
      <footer>
        <button disabled={busy} onClick={close}>{error ? 'Закрыть' : 'Отмена'}</button>
        <button className={restore ? s.primary : s.danger} disabled={busy || !!error}
          onClick={submit}>{busy ? 'Сохранение…' : restore ? 'Восстановить строку' : 'Переместить в корзину'}</button>
      </footer>
    </dialog>
  );
}

function Projects({
  report,
  month,
  scope,
  reload,
}: {
  report: Report;
  month: Month;
  scope: string;
  reload: () => void;
}) {
  const [params, navigate] = useSearchParams();
  const [adding, setAdding] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState('');
  const [created, setCreated] = useState('');
  useEffect(() => {
    if (!created) return;
    const row = document.getElementById(created);
    if (row) {
      row.scrollIntoView?.({ block: 'center' });
      row.querySelector<HTMLInputElement>('[data-field="D"]')?.focus();
      setCreated('');
    }
  }, [created, report]);
  function showPeriod(end: string) {
    const next = new URLSearchParams(params);
    next.delete('q');
    next.delete('subset');
    next.delete('origin');
    next.set('year', end.slice(0, 4) || String(report.year));
    next.set('month', end ? String(Number(end.slice(5, 7))) : 'waiting');
    navigate(next);
  }
  const globalSearch = scope === 'search';
  const [localQuery, setQuery] = useState(params.get('q') ?? '');
  const query = globalSearch ? params.get('q') ?? '' : localQuery;
  function changeQuery(value: string) {
    if (!globalSearch) return setQuery(value);
    const next = new URLSearchParams(params);
    if (value) next.set('q', value);
    else next.delete('q');
    navigate(next, { replace: true });
  }
  const [differences, setDifferences] = useState(false);
  const [saved, setSaved] = useState('');
  const [target, setTarget] = useState<Row | null>(null);
  // Serialize edits per project so fast Tab navigation never reuses a consumed version.
  const writes = useRef(new Map<string, Promise<number>>());
  const save: SaveCell = async (row, field, value) => {
    setSaved('Сохранение…');
    const previous = writes.current.get(row.id);
    const job = (async () => {
      const version = previous
        ? Math.max(row.version, await previous.catch(() => row.version))
        : row.version;
      const result = await http.patch<{ version: number }>(
        '/installation/projects/' + encodeURIComponent(row.id),
        {
          version,
          changes: { [field]: value },
        },
      );
      return result.version;
    })();
    writes.current.set(row.id, job);
    try {
      const version = await job;
      if (row.manual && field === 'E') showPeriod(value || '');
      setSaved('Изменения сохранены');
      reload();
      return version;
    } catch (err) {
      setSaved('Не удалось сохранить · ' + row.C + ' · ' + columns[field]);
      throw err;
    }
  };
  const review = report.review ?? [];
  type Group = { name: string; rows: (Row | ReviewRow)[]; stats: Values | null };
  const { permit, repeated, incoming } = projectLists(report);
  const queue = params.get('reason') || '';
  const origin = params.get('origin') || '';
  const reviewGroups = Object.entries(reasons).map(([key, name]) => ({
    key, name, rows: review.filter((r) => r.reason === key && (!origin || r.origin_queue === origin)),
    stats: null,
  }));
  const search = normalizeSearch(query);
  const periodView = scope === 'year' || scope === 'month';
  const periodKey = scope === 'year'
    ? String(report.year) : report.year + '-' + String(month.month).padStart(2, '0');
  const inPeriod = (r: Row | ReviewRow) => String(r.E || r.D || '').startsWith(periodKey + '-');
  const closed = scope === 'year' ? report.months : [month];
  const openRows = [...report.undated, ...review.filter((r) => !r.E)];
  const noDates = openRows.filter((r) => !r.D);
  const openPeriod = openRows.filter(inPeriod).sort((a, b) =>
    String(a.D).localeCompare(String(b.D)) ||
    String(a.A ?? a.C).localeCompare(String(b.A ?? b.C), 'ru', { numeric: true }));
  const periodReview = review.filter(inPeriod);
  const subset = params.get('subset') ?? '';
  const selected = ['all', 'closed', 'open', 'pending'].includes(subset)
    ? subset : scope === 'year' ? 'closed' : 'all';
  const periodGroups: Group[] = [];
  if (selected === 'all' || selected === 'closed') periodGroups.push(...closed);
  if (selected === 'all' || selected === 'open') {
    periodGroups.push({ name: 'Без окончания · по дате начала', rows: openPeriod, stats: null });
  }
  if (selected === 'all' || selected === 'pending') {
    periodGroups.push({
      name: selected === 'all' ? 'На проверке · есть окончание' : 'На проверке · выбранный период',
      rows: selected === 'all' ? periodReview.filter((r) => r.E) : periodReview, stats: null,
    });
  }
  function setFilter(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key === 'origin') next.delete('reason');
    navigate(next);
  }
  const groups: Group[] = globalSearch
    ? search ? searchGroups(report) : []
    : scope === 'incoming'
      ? [
          { name: 'Новые поступления · сначала последние', rows: incoming.filter((r) => r.received_at), stats: null },
          { name: 'После импорта · время неизвестно', rows: incoming.filter((r) => !r.received_at), stats: null },
        ]
    : scope === 'undated'
      ? [{ name: 'Без начала и окончания · все годы', rows: noDates, stats: null }]
    : scope === 'trash'
      ? [{ name: 'Корзина · все годы', rows: report.trash ?? [], stats: null }]
    : scope === 'permit'
      ? [{ name: 'Пермит · активные сделки', rows: permit, stats: null }]
    : scope === 'repeated'
      ? [{ name: 'Совпадения внутри реестра', rows: repeated, stats: null }]
    : scope === 'waiting'
      ? [
          { name: 'Есть начало · без окончания', rows: openRows.filter((r) => r.D)
            .sort((a, b) => String(b.D).localeCompare(String(a.D))), stats: null },
          { name: 'Без начала и окончания · все годы', rows: noDates, stats: null },
        ]
    : scope === 'review'
      ? review.every((r) => r.reason)
        ? reviewGroups.filter((g) => !queue || !reasons[queue] || g.key === queue)
        : [{ name: 'На проверке · все годы', rows: review, stats: null }]
    : periodGroups;
  const filtered = groups
    .map((group) => ({
      ...group,
      rows: group.rows.filter(
        (r) =>
          (!differences || Object.keys(costSources).some((k) => r['comparison_' + k] != null)) &&
          (query.trim().startsWith('#') && /^\d+$/.test(search)
            ? normalizeSearch(String(r.C ?? '')).match(/^\d+/)?.[0] === search
            : [
                r.C, r.K, r.pipeline, r.stage, r.A, r.F,
                workLabel(String(r.F ?? ''), !!r.other),
                String(r.deal_url ?? '').split('/').pop(),
              ].some((value) => normalizeSearch(String(value ?? '')).includes(search))),
      ),
    }))
    .filter((g) => g.rows.length);
  return (
    <section className={s.panel}>
      <div className={s.head}>
        <h2>{globalSearch ? 'Поиск по всем годам' : scope === 'incoming' ? 'Поступления CRM'
          : scope === 'month' ? month.name + ' · ' + report.year
          : scope === 'year' ? 'Реестр за ' + report.year + ' год' : 'Реестр проектов'}</h2>
        {target && <TrashDialog row={target} close={() => { setTarget(null); reload(); }}
          done={(message) => { setTarget(null); setSaved(message); reload(); }} />}
        <button
          className={s.primary}
          disabled={adding}
          onClick={() => {
            setCreateError('');
            setAdding(true);
          }}
        >
          + Доп. работа
        </button>
        {report.crm && (
          <button
            className={s.compare}
            aria-pressed={differences}
            onClick={() => setDifferences(!differences)}
          >
            Только расхождения расходов
          </button>
        )}
        <span className={s.saveStatus} role="status">
          {saved}
        </span>
        <form
          className={s.searchBox}
          role="search"
          action="/installation/projects"
          target="_blank"
          rel="noopener noreferrer"
          onSubmit={(e) => { if (globalSearch) e.preventDefault(); }}
        >
          <input type="hidden" name="month" value="search" />
          <input
            type="search"
            name="q"
            aria-label={globalSearch ? 'Поиск по всем годам' : 'Поиск в списке'}
            placeholder="Проект, ID, тип или бригада"
            value={query}
            onChange={(e) => changeQuery(e.target.value)}
          />
          {!globalSearch && (
            <button type="submit" title="Открыть результаты в новой вкладке">
              Искать за все годы ↗
            </button>
          )}
        </form>
      </div>
      {report.crm && (
        <nav className={s.lists} aria-label="Разбор проектов">
          {[
            ['year', 'Реестр за год'],
            ['incoming', 'Поступления CRM · ' + incoming.length],
            ['waiting', 'Без окончания за все годы · ' + openRows.length],
            ['undated', 'Без дат · ' + noDates.length],
            ['permit', 'Пермит · ' + new Set(permit.map((r) => String(r.A).split('_')[0])).size],
            ['review', 'На проверке · ' + review.length],
            ...(report.can_manage ? [['trash', 'Корзина · ' + (report.trash?.length ?? 0)]] : []),
            ['repeated', 'Повтор номера в реестре · ' + new Set(repeated.map((r) => r.repeat_key)).size],
          ].map(([key, label]) => (
            <button key={key} aria-pressed={scope === key} onClick={() => {
              const next = new URLSearchParams(params);
              next.set('month', key);
              next.delete('reason');
              next.delete('origin');
              next.delete('subset');
              next.delete('q');
              setQuery('');
              setDifferences(false);
              navigate(next);
            }}>{label}</button>
          ))}
        </nav>
      )}
      {globalSearch && (
        <p className={s.searchInfo}>
          {search && <strong>Найдено строк · {filtered.flatMap((g) => g.rows).length}. </strong>}
          Введите номер, ID сделки, тип работы или бригаду. Для точного номера добавьте #,
          например #4711. Поиск включает связанные работы и все причины проверки.
        </p>
      )}
      {periodView && (
        <>
          <div className={s.lists} role="group" aria-label="Строки периода">
            {[
              ['all', 'Все за период'],
              ['closed', 'В реестре с окончанием · ' + closed.flatMap((m) => m.rows).length],
              ['open', 'Без окончания за период · ' + openPeriod.length],
              ['pending', 'На проверке за период · ' + periodReview.length],
            ].map(([key, name]) => (
              <button key={key} aria-pressed={selected === key} onClick={() => setFilter('subset', key)}>
                {name}
              </button>
            ))}
          </div>
          <p className={s.searchInfo}>
            Завершённые работы показаны по дате окончания, остальные — по дате начала.
            Для итогов нужны окончание и подтверждение. Строки без обеих дат собраны в «Без дат».
          </p>
        </>
      )}
      {scope === 'incoming' && (
        <p className={s.searchInfo}>
          Работы, поступившие из CRM после импорта таблицы, за все годы. Время первого поступления
          указано по Флориде. Изменения в CRM не меняют порядок поступления.
        </p>
      )}
      {scope === 'review' && report.crm && (
        <div className={s.lists}>
        <label className={s.filter}>Источник
          <select value={origin} onChange={(e) => setFilter('origin', e.target.value)}>
            <option value="">Все источники</option>
            <option value="crm">Поступления CRM ({review.filter((r) => r.origin_queue === 'crm').length})</option>
            <option value="import">Исходная таблица ({review.filter((r) => r.origin_queue === 'import').length})</option>
          </select>
        </label>
        <label className={s.filter}>Причина
          <select value={queue} onChange={(e) => {
            const next = new URLSearchParams(params);
            if (e.target.value) next.set('reason', e.target.value);
            else next.delete('reason');
            navigate(next);
          }}>
            <option value="">Все причины ({review.filter((r) => !origin || r.origin_queue === origin).length})</option>
            {reviewGroups.map((g) => <option key={g.key} value={g.key}>{g.name} ({g.rows.length})</option>)}
          </select>
        </label>
        </div>
      )}
      {scope === 'trash' && <p className={s.notice}>
        Удалённые строки не входят в итоги. При восстановлении сохраняются правки и актуальные данные CRM.
      </p>}
      {scope === 'permit' && <p className={s.notice}>Активные сделки в воронке «Пермит» за все годы. Бетон и Motorized показаны отдельными строками. Этап указан под номером сделки.</p>}
      {scope === 'repeated' && <p className={s.notice}>Строки основного реестра с одинаковыми номерами за все годы. Сначала проверьте совпадения по дате окончания и выручке. У одного номера могут быть разные работы.</p>}
      {adding && (
        <form
          className={s.newWork}
          onSubmit={async (event) => {
            event.preventDefault();
            if (creating) return;
            const data = new FormData(event.currentTarget);
            const end = String(data.get('end') || '');
            setCreating(true);
            setCreateError('');
            try {
              const result = await http.post<{ id: string }>('/installation/projects/manual', {
                name: String(data.get('name')).trim(),
                end: end || null,
              });
              setCreated(result.id);
              setAdding(false);
              setQuery('');
              setDifferences(false);
              showPeriod(end);
              setSaved(end ? 'Работа добавлена' : 'Работа добавлена в раздел без окончания');
              reload();
            } catch (e) {
              setCreateError(e instanceof Error ? e.message : 'Не удалось добавить работу');
            } finally {
              setCreating(false);
            }
          }}
        >
          <label>
            Название работы
            <input
              name="name"
              autoFocus
              required
              maxLength={2000}
              placeholder="Например, замена сетки"
            />
          </label>
          <label>
            Окончание · необязательно
            <input name="end" type="date" min="2000-01-01" max="2100-12-31" />
          </label>
          <button className={s.primary} disabled={creating}>
            {creating ? 'Добавление…' : 'Добавить строку'}
          </button>
          <button type="button" disabled={creating} onClick={() => setAdding(false)}>
            Отмена
          </button>
          {createError && <span role="alert">{createError}</span>}
        </form>
      )}
      <p>
        Ссылка на проект открывает amoCRM. Enter — сохранить и перейти вниз, Tab — дальше, Esc —
        отменить. <strong className={s.manual}>Зелёный</strong> — ручной ввод, ƒ — расчёт,{' '}
        {report.crm ? (
          <>
            {' '}
            <strong className={s.automatic}>Синий</strong> — расходы из amoCRM. Для проектов из книги
            с датой окончания с 01.01.2026 и прямой привязкой к сделке заполняются и пустые ячейки.
            Материалы = {costSources.Z}. Ручные правки и суммы бухгалтерии имеют приоритет.
            Под суммой бухгалтерии показаны отличия из CRM для сверки.
          </>
        ) : (
          'остальные поля из книги.'
        )}{' '}
        В допработах без сделки и месячной строке «Прочее» все исходные поля вводятся вручную.
      </p>
      {search && periodView && (
        <p>Поиск в выбранном списке. Чтобы проверить другие периоды и строки без дат, нажмите «Искать за все годы».</p>
      )}
      {review.length > 0 && (
        <p>
          {report.crm
            ? 'Строки на проверке не входят в выручку, расходы и прибыль до подтверждения. Совпадение номера отмечается отдельно. Без даты окончания работа не попадает в итог месяца.'
            : 'Архивные строки без связи доступны только для просмотра.'}
        </p>
      )}

      {filtered.length === 0 ? (
        <p>{globalSearch && !search ? 'Введите запрос для поиска.' : 'Проектов по этим условиям нет.'}</p>
      ) : (
        <div key={scope + report.year + month.month} className={s.scroll}>
          <table>
            <thead>
              <tr>
                {Object.entries(columns).map(([k, label]) => (
                  <th className={manual.includes(k) && !costSources[k] ? s.manual : ''} key={k}>
                    {calculated.includes(k) ? 'ƒ ' : ''}
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            {filtered.map((group) => (
              <tbody key={group.name}>
                <tr>
                  <th title={group.name}>
                    {group.name} · {group.rows.length}
                  </th>
                  <td colSpan={Object.keys(columns).length - 1} />
                </tr>
                {group.rows.map((r) => (
                  <tr key={r.id} id={r.id} className={r.other ? s.other : ''}>
                    {Object.keys(columns).map((k) =>
                      k === 'C' ? (
                        <th key={k}>
                          {!isReview(r) && !r.other && report.can_manage && (
                            <button type="button" className={r.deleted_at ? s.restore : s.remove}
                              aria-label={(r.deleted_at ? 'Восстановить ' : 'Удалить ') + r.C}
                              title={r.deleted_at ? 'Восстановить строку' : 'Удалить строку из аналитики'}
                              onClick={() => setTarget(r)}>
                              {r.deleted_at ? 'Восстановить' : (
                                <svg aria-hidden="true" width="15" height="15" viewBox="0 0 24 24"
                                  fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
                                  <path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7" />
                                </svg>
                              )}
                            </button>
                          )}
                          {r.deleted_at ? (
                            <span>{r.C}<small className={s.stage}>Удалено · {new Date(String(r.deleted_at)).toLocaleDateString('ru-RU')}</small></span>
                          ) : isReview(r) ? (
                            <span className={s.reviewLabel}>{r.C || 'Без номера'} · Только архив</span>
                          ) : r.other || r.manual ? (
                            <EditableCell row={r} field={k} save={save} />
                          ) : typeof r.deal_url === 'string' ? (
                            <a
                              href={r.deal_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className={s.deal}
                              title="Открыть сделку в amoCRM"
                            >
                              {r.C} ↗
                            </a>
                          ) : (
                            <span title={r.other ? undefined : 'Нет однозначной ссылки на сделку'}>
                              {r.C}
                            </span>
                          )}
                          {!r.deleted_at && !r.other && (
                            <small className={s.stage}>
                              {r.pending || isReview(r) ? 'На проверке' : 'В реестре'}
                              {!r.E && r.D ? ' · без окончания' : ''}
                              {!periodView && <> · {workPeriod(r)}</>}
                            </small>
                          )}
                          {typeof r.received_at === 'string' && (
                            <small className={s.stage}>Поступило · {receiptDate.format(new Date(r.received_at))}</small>
                          )}
                          {!!r.income_marker && (
                            <small className={s.stage}>Служебный $1 из таблицы исключён</small>
                          )}
                          {typeof r.motor_status === 'string' && (
                            <small className={s.reason}>{r.motor_status}</small>
                          )}
                          {!!r.concrete && !report.withConcrete && (
                            <small className={s.reason}>Бетон · вне итогов</small>
                          )}
                          {!!r.pipeline && (
                            <small className={s.stage}>{[r.pipeline, r.stage].filter(Boolean).join(' · ')}</small>
                          )}
                          {!r.pending && !r.E && !!r.won && (
                            <small className={s.reason}>Проверить дату окончания в CRM</small>
                          )}
                          {(r.reason === 'ready' || scope === 'permit' || scope === 'repeated') && gaps(r) && (
                            <small className={s.reason}>Не заполнено · {gaps(r)}</small>
                          )}
                          {!!r.repeat_kind && <small className={s.reason}>{reasons[String(r.repeat_kind)]}</small>}
                          {!isReview(r) && !r.manual && (r.C.includes('без номера') || !!r.unavailable) && (
                            <small> · ID {String(r.A).split('_')[0]}</small>
                          )}
                          {!isReview(r) && !r.deleted_at && r.pending && (
                            <small className={s.reason}>
                              {reasons[String(r.reason)] || 'Ожидает подтверждения'}
                              {!globalSearch && (
                                <Link className={s.findProject} target="_blank" rel="noopener noreferrer"
                                  to={searchLink(r)}>Найти за все годы ↗</Link>
                              )}
                            </small>
                          )}
                          {report.comparisons?.[r.id]?.map((m) => (
                            <details key={String(m.id)} className={s.match}>
                              <summary>Реестр · {fmt('E', m.E)} · {fmt('L', m.L)}</summary>
                              {r.E && r.E === m.E && r.L != null && r.L === m.L && (
                                <div>Окончание и выручка совпадают</div>
                              )}
                              <div>{gaps(m) ? 'Не заполнено · ' + gaps(m) : 'Выручка, материалы и монтаж внесены'}</div>
                              <b>{m.C} · {workLabel(String(m.F || 'Без типа'))}</b>
                              <div>Начало {fmt('D', m.D)}</div>
                              <div>Окончание {fmt('E', m.E)}</div>
                              <div>Выручка {fmt('L', m.L)}</div>
                              <div>Материалы {fmt('Z', m.Z)}</div>
                              <div>Монтаж {fmt('AB', m.AB)}</div>
                              <div>Прибыль {fmt('AI', m.AI)}</div>
                              <Link to={searchLink(m)} target="_blank" rel="noopener noreferrer">
                                Найти в реестре ↗
                              </Link>
                            </details>
                          ))}
                          {!isReview(r) &&
                            !r.deleted_at &&
                            r.pending &&
                            r.E &&
                            !r.lost &&
                            !r.duplicate &&
                            !r.unavailable &&
                            !r.C.includes('без номера') && (
                              <button
                                className={s.include}
                                onClick={async () => {
                                  if (
                                    !window.confirm(
                                      (r.reason === 'similar' ? 'Есть похожий номер. Сверьте запись в реестре. ' : '') +
                                      'Включить ' +
                                        r.C +
                                        ' в отчёт за ' +
                                        fmt('E', r.E) +
                                        '? Проверьте, что этот проект не учтён ранее.',
                                    )
                                  )
                                    return;
                                  try {
                                    await http.post(
                                      '/installation/projects/' + encodeURIComponent(r.id) + '/include',
                                      { version: r.version },
                                    );
                                    setSaved('Проект включён в отчёт');
                                    reload();
                                  } catch (err) {
                                    setSaved(
                                      err instanceof Error ? err.message : 'Не удалось включить проект',
                                    );
                                  }
                                }}
                              >
                                Включить в отчёт
                              </button>
                            )}
                        </th>
                      ) : (
                        <td
                          key={k}
                          title={
                            r['origin_' + k]
                              ? 'amoCRM · ' + (r.id.endsWith('_motorized')
                                  ? k === 'Z' ? 'Motorized · Цена закупки $' : 'Motorized · Цена монтажа $'
                                  : costSources[k])
                              : k === 'F' ? workLabel(String(r.F ?? ''), !!r.other) : String(r[k] ?? '')
                          }
                          className={
                            k === 'E' && !r.E
                              ? s.missing
                              : editable(r, k)
                                ? s.manual
                                : r['origin_' + k]
                                  ? s.automatic
                                  : ''
                          }
                        >
                          {editable(r, k) ? (
                            <>
                              <EditableCell row={r} field={k} save={save} />
                              {r['comparison_' + k] != null && (
                                <small className={s.previous}>CRM {fmt(k, r['comparison_' + k])}</small>
                              )}
                            </>
                          ) : r['origin_' + k] ? (
                            <>
                              {r['origin_' + k] === 'formula' ? 'ƒ ' : ''}
                              {fmt(k, r[k])}
                            </>
                          ) : k === 'E' && !r.E ? (
                            r.won || r.lost || r.unavailable ? 'Нет даты' : 'В работе'
                          ) : (
                            k === 'F' ? workLabel(fmt(k, r[k]), !!r.other) : fmt(k, r[k])
                          )}
                        </td>
                      ),
                    )}
                  </tr>
                ))}
                {group.stats && !query && !differences && (
                  <tr className={s.total}>
                    <th>Итого за месяц</th>
                    {Object.keys(columns)
                      .slice(1)
                      .map((k) => (
                        <td key={k}>{fmt(k, group.stats![k])}</td>
                      ))}
                  </tr>
                )}
              </tbody>
            ))}
          </table>
        </div>
      )}
    </section>
  );
}
function ExportButton({ combined }: { combined: boolean }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function download() {
    setBusy(true);
    setError('');
    try {
      const file = await http.getBlob('/installation/export.xlsx?include_concrete=' + combined);
      const url = URL.createObjectURL(file);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'Монтаж — все годы.xlsx';
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Выгрузка не удалась');
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button className={s.primary} onClick={download} disabled={busy}>
        {busy ? 'Подготовка…' : 'Скачать XLSX · все годы'}
      </button>
      {error && <span role="alert">{error}</span>}
    </>
  );
}
export function Installation() {
  const { view } = useParams();
  const [params, setParams] = useSearchParams();
  const [combined, setCombined] = useState(
    () => sessionStorage.getItem('installation.concrete') === '1',
  );
  const [source, setReport] = useState<Report | null>(null),
    [error, setError] = useState(''),
    [revision, setRevision] = useState(0);
  const year = params.get('year');
  const reload = () => setRevision((r) => r + 1);
  useLiveRefresh('installation', reload);
  useEffect(() => {
    let alive = true;
    setError('');
    const filters = new URLSearchParams();
    if (year) filters.set('year', year);
    if (view === 'projects') filters.set('include_history', 'true');
    http
      .get<Report>('/installation/report' + (filters.size ? '?' + filters.toString() : ''))
      .then((v) => {
        if (alive) setReport(v);
      })
      .catch((e) => {
        if (alive) setError(e.message);
      });
    return () => {
      alive = false;
    };
  }, [year, revision, view]);
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible' && !document.querySelector('[data-editing]'))
        setRevision((r) => r + 1);
    }, 120000);
    return () => window.clearInterval(timer);
  }, []);
  if (error)
    return (
      <div className={s.page} role="alert">
        {error}
        <button onClick={reload}>Повторить</button>
      </div>
    );
  const report = source && {
    ...source,
    withConcrete: combined,
    months: source.months.map((m) => (combined && m.combined ? { ...m, ...m.combined } : m)),
    annual:
      combined && source.annual?.combined
        ? { ...source.annual, ...source.annual.combined }
        : source.annual,
  };
  if (!report || (year && Number(year) !== report.year)) return <div className={s.page}>Загрузка…</div>;
  const month = report.months[Number(params.get('month')) - 1] ?? report.months[report.month - 1];
  const period = params.get('month');
  const scope =
    view === 'projects' && (!period || ['year', 'waiting', 'review', 'permit', 'repeated', 'trash', 'search', 'incoming', 'undated'].includes(period))
      ? period || 'year'
      : 'month';
  const choose = (m: number | string, y = report.year) => {
    const next = new URLSearchParams(params);
    next.set('year', String(y));
    next.delete('reason');
    next.delete('origin');
    next.delete('subset');
    if (scope === 'search' && m !== 'search') next.delete('q');
    next.set('month', String(m));
    setParams(next);
  };
  const title = view === 'projects' ? 'Проекты' : view === 'data' ? 'Data' : 'Показатели монтажа';
  const dashboard = params.get('dashboard') || 'sheet';
  const sheet = dashboard === 'sheet' && view !== 'projects' && view !== 'data';
  const allYear = sheet && period === 'year' && !!report.annual;
  const classic = dashboard === 'classic';
  const metrics = ['plan', 'L', 'count', 'AI'];
  return (
    <div className={s.page}>
      <div className={s.head}>
        <h1>{title}</h1>
        {view !== 'projects' && view !== 'data' && (
          <div className={s.variants} role="group" aria-label="Вид дашборда">
            {[
              ['sheet', 'Как в таблице'],
              ['classic', 'Классика'],
              ['shadcn', 'shadcn/ui'],
              ['tremor', 'Tremor'],
            ].map(([key, name]) => (
              <button
                key={key}
                aria-pressed={dashboard === key}
                onClick={() => {
                  const next = new URLSearchParams(params);
                  next.set('dashboard', key);
                  setParams(next);
                }}
              >
                {name}
              </button>
            ))}
          </div>
        )}
        <select
          aria-label="Год"
          value={report.year}
          disabled={['waiting', 'review', 'permit', 'repeated', 'trash', 'search', 'incoming', 'undated'].includes(scope)}
          onChange={(e) => choose(scope === 'year' ? scope : month.month, Number(e.target.value))}
        >
          {report.years.map((y) => (
            <option key={y}>{y}</option>
          ))}
        </select>
        <select
          aria-label="Месяц"
          value={allYear ? 'year' : scope === 'month' ? month.month : scope}
          onChange={(e) => choose(e.target.value)}
        >
          {sheet && report.annual && <option value="year">Весь год</option>}
          {view === 'projects' && (
            <>
              <option value="year">Весь год</option>
              {report.crm && <option value="incoming">Поступления CRM</option>}
              <option value="undated">Без дат · все годы</option>
              <option value="search">Поиск по всем годам</option>
              <option value="waiting">
                Без окончания · все годы (
                {report.undated.length + (report.review ?? []).filter((r) => !r.E).length})
              </option>
              {report.crm && <option value="permit">Пермит · активные сделки</option>}
              {report.crm && <option value="repeated">Повтор номера в реестре</option>}
              {report.can_manage && <option value="trash">Корзина ({report.trash?.length ?? 0})</option>}
              <option value="review">На проверке · все годы ({report.review?.length ?? 0})</option>
            </>
          )}
          {report.months.map((m) => (
            <option key={m.month} value={m.month}>
              {m.name}
            </option>
          ))}
        </select>
        <button
          title="Перечитать локальную базу без импорта из Google Sheets или amoCRM"
          onClick={reload}
        >
          Обновить
        </button>
        <ExportButton combined={combined} />
      </div>
      <div className={s.info}>
        <label className={s.concreteToggle}>
          <input
            type="checkbox"
            checked={combined}
            onChange={(e) => {
              setCombined(e.target.checked);
              sessionStorage.setItem('installation.concrete', e.target.checked ? '1' : '0');
            }}
          />
          Учитывать бетон
        </label>
        <strong>{combined ? 'Итоги с бетоном' : 'Итоги без бетона'}</strong>
        {view === 'projects' && <span>Все строки остаются в реестре</span>}
        {report.updated ? (
          <>
            <span className={report.stale ? s.warning : ''}>
              {report.stale ? 'Данные устарели · ' : ''}
              {report.crm ? 'amoCRM · синхронизация' : 'Импорт книги'}{' '}
              {new Date(report.updated).toLocaleString('ru-RU')}
            </span>
            {report.unmatched > 0 && <span>На проверке · {report.unmatched}</span>}
          </>
        ) : (
          'Снимок книги ещё не загружен'
        )}
      </div>
      {view === 'projects' ? (
        <Projects scope={scope} report={report} month={month} reload={reload} />
      ) : view === 'data' ? (
        <>
          <section className={s.panel}>
            <h2>Помесячные показатели · {report.year}</h2>
            <div className={s.scroll}>
              <table>
                <thead>
                  <tr>
                    <th>Показатель</th>
                    {report.months.map((m) => (
                      <th key={m.name}>
                        <button onClick={() => choose(m.month)}>{m.name}</button>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {[
                    'plan',
                    'L',
                    'progress',
                    'count',
                    'AG',
                    'AI',
                    'margin',
                    'V',
                    'X',
                    'Z',
                    'AB',
                    'AD',
                    'AH',
                    'Y',
                    'AA',
                    'AC',
                    'M',
                    'O',
                    'U',
                  ].map((k) => (
                    <tr key={k}>
                      <th>{labels[k]}</th>
                      {report.months.map((m) => (
                        <td key={m.name} className={month === m ? s.manual : ''}>
                          {fmt(k, m.stats[k])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <Summary month={month} />
        </>
      ) : (
        <>
          {sheet ? (
            <SheetDashboard report={report} month={month} annual={allYear} choose={choose} />
          ) : dashboard === 'tremor' ? (
            <Suspense fallback={<div>Загрузка сводки…</div>}>
              <Tremor
                months={report.months}
                current={month.month}
                year={report.year}
                choose={choose}
                fmt={fmt}
                labels={labels}
              />
            </Suspense>
          ) : (
            <>
              <section className={classic ? s.kpis + ' ' + s.original : s.kpis}>
                {metrics.map((k, i) => (
                  <div key={k} className={k === 'AI' && Number(month.stats.AI) < 0 ? s.loss : undefined}>
                    <span>{['План на месяц', 'Факт за месяц', 'Завершено проектов', 'Прибыль'][i]}</span>
                    <strong>{fmt(k, month.stats[k])}</strong>
                    {i === 2 ? (
                      <Link to={'/installation/projects?year=' + report.year + '&month=' + month.month}>
                        Открыть реестр →
                      </Link>
                    ) : (
                      <small>
                        {
                          [
                            month.name,
                            month.stats.progress == null
                              ? 'Нет данных о выполнении'
                              : fmt('progress', month.stats.progress) + ' от плана',
                            '',
                            month.stats.margin == null
                              ? 'Маржа не рассчитана'
                              : 'Маржа ' + fmt('margin', month.stats.margin),
                          ][i]
                        }
                      </small>
                    )}
                  </div>
                ))}
              </section>
              {classic ? (
                <>
                  <div className={s.legacy}>
                    <ClassicChart
                      title="План и факт, $"
                      keys={['plan', 'L']}
                      months={report.months}
                      current={month.month}
                      choose={choose}
                      bars
                    />
                    <ClassicChart
                      title="Выполненные проекты"
                      keys={['count']}
                      months={report.months}
                      current={month.month}
                      choose={choose}
                      bars
                    />
                  </div>
                  <Summary month={month} />
                  <div className={s.legacy + ' ' + s.trio}>
                    {[
                      ['Доход, расход и прибыль, $', 'L', 'AG', 'AI'],
                      ['Доля затрат, %', 'AH', 'Y', 'AA', 'AC'],
                      ['Затраты по статьям, $', 'AG', 'X', 'Z', 'AB'],
                    ].map(([title, ...keys]) => (
                      <ClassicChart
                        key={title}
                        title={title}
                        keys={keys}
                        months={report.months}
                        current={month.month}
                        choose={choose}
                      />
                    ))}
                  </div>
                </>
              ) : (
                <Suspense fallback={<div>Загрузка графиков…</div>}>
                  <div className={s.charts}>
                    {[
                      ['План и факт', 'plan', 'L'],
                      ['Завершённые проекты', 'count'],
                      ['Доход, расход и прибыль', 'L', 'AG', 'AI'],
                      ['Доля затрат в доходе', 'AH', 'Y', 'AA', 'AC'],
                      ['Затраты по статьям', 'AG', 'X', 'Z', 'AB'],
                    ].map(([title, ...keys]) => (
                      <Chart
                        key={title}
                        title={title}
                        keys={keys}
                        months={report.months}
                        current={month.month}
                        choose={choose}
                        labels={labels}
                        fmt={fmt}
                      />
                    ))}
                  </div>
                </Suspense>
              )}
            </>
          )}
          {!sheet && !classic && <Summary month={month} />}
        </>
      )}
      <p>
        По дате окончания проекта · USD. Проекты без указанного типа показаны в группе «Без типа».
        «Прочие расходы отдела» — строка «Прочее» за месяц. Доля расходов считается от выручки периода.
        Комиссия показана отдельно от затрат.
      </p>
    </div>
  );
}
