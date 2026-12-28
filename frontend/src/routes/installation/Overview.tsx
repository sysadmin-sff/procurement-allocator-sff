import { useState } from 'react';
import { Link } from 'react-router-dom';
import type { Month, Report, Values } from './Installation';
import { fmt, workLabel } from './format';
import s from './Overview.module.css';

const costs = [
  ['Z', 'AA', 'Материалы', '#088579'],
  ['AB', 'AC', 'Монтаж', '#547dcc'],
  ['X', 'Y', 'Пермит', '#e6ac49'],
  ['V', 'W', 'Инж. план', '#9572c9'],
];
const metrics = [
  ['L', 'План и факт'],
  ['AG', 'Расходы'],
  ['AI', 'Прибыль'],
  ['count', 'Проекты'],
];
const seriesNames: Record<string, string> = {
  plan: 'План',
  L: 'Факт',
  AG: 'Расходы',
  AI: 'Прибыль',
  count: 'Проекты',
  Z: 'Материалы',
  AA: 'Материалы',
  AB: 'Монтаж',
  AC: 'Монтаж',
};
function Ring({ value, large = false }: { value: Values[string]; large?: boolean }) {
  return (
    <span className={large ? s.dial : s.ring}>
      <svg viewBox="0 0 44 44" aria-hidden="true">
        <circle cx="22" cy="22" r="19" opacity=".17" />
        <circle
          cx="22"
          cy="22"
          r="19"
          pathLength="100"
          strokeDasharray={Math.max(0, Math.min(100, Number(value))) + ' 100'}
          transform="rotate(-90 22 22)"
        />
      </svg>
      {large && (
        <span>
          {value == null ? 'Нет плана' : fmt('progress', value)}
          {value != null && <small>{Number(value) > 100 ? 'Сверх плана' : 'от плана'}</small>}
        </span>
      )}
    </span>
  );
}

type ChartProps = {
  months: Month[];
  current: number;
  choose: (m: number) => void;
};
const teal = '#087c70';
const blue = '#416ad5';
const products = ['New Cage', 'Repair', 'Motorized', 'Бетон'];
const inks = [teal, '#d68120', blue, '#8059bd'];
const glyphs = [
  'M3 20V9l4-5h10l4 5v11H3ZM3 9h18M9 20V9l1-5m5 16V9l-1-5',
  'M14 4a6 6 0 0 0-3 7l-8 8 2 2 8-8a6 6 0 0 0 7-7l-4 4-3-3 3-4Z',
  'M3 4h18v4H3ZM5 8v11h12V8M5 12h12M20 8v12',
  'M2 9l11-5 9 4-11 5-9-4Zm0 0v6l9 5 11-6V8m-11 5v7',
  'M2 7l10-4 10 4-10 5L2 7Zm0 5 10 5 10-5M2 17l10 5 10-5',
];

function Plot({
  months,
  current,
  choose,
  metric,
  line = false,
  color,
  average,
  domain,
  openMonth,
}: ChartProps & {
  openMonth?: number | null;
  metric: string;
  line?: boolean;
  color: string;
  average?: Values[string];
  domain?: number[];
}) {
  const plan = metric === 'L';
  const series = months.map((m) => m.stats[plan ? 'plan' : metric]);
  const values = months.map((m) => m.stats[metric]);
  const percent = ['AC', 'AA'].includes(metric);
  const numbers = domain ?? [...series, ...values].map(Number).filter(Number.isFinite);
  const max = Math.max(0, ...numbers);
  const min = Math.min(0, ...numbers);
  const raw = (max - min || 1) / (percent ? 5 : 4);
  const unit = 10 ** Math.floor(Math.log10(raw));
  const step = Math.max(
    metric === 'count' ? 1 : 0,
    ([1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find((v) => v * unit >= raw) ?? 10) * unit,
  );
  const low = Math.floor(min / step) * step;
  const high = Math.max(low + step, Math.ceil(max / step) * step);
  const y = (v: Values[string]) => (100 * (high - Number(v))) / (high - low);
  const x = (i: number) => (100 * (i + 0.5)) / months.length;
  const label = (v: Values[string]) =>
    v == null
      ? '—'
      : percent
        ? fmt(metric, v)
        : metric === 'count'
          ? String(v)
          : String(Math.round(Number(v) / 1000));
  return (
    <div className={s.scroll}>
      <div className={s.frame}>
        <div className={s.plot}>
          {Array.from({ length: Math.round((high - low) / step) + 1 }, (_, i) => {
            const tick = low + step * i;
            return (
              <div
                key={i}
                className={s.grid}
                style={{ top: y(tick) + '%', borderTopStyle: tick === 0 ? 'solid' : 'dashed' }}
              >
                <span>
                  {Number((tick / (percent || metric === 'count' ? 1 : 1000)).toFixed(3))}
                  {percent ? '%' : ''}
                </span>
              </div>
            );
          })}
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {average != null && (
              <line
                x1="0"
                x2="100"
                y1={y(average)}
                y2={y(average)}
                stroke={color}
                strokeDasharray="5 4"
                strokeWidth="1.5"
                vectorEffect="non-scaling-stroke"
              />
            )}
            {(plan || line) &&
              series.map(
                (v, i) =>
                  i > 0 &&
                  v != null &&
                  series[i - 1] != null && (
                    <line
                      key={i}
                      x1={x(i - 1)}
                      y1={y(series[i - 1])}
                      x2={x(i)}
                      y2={y(v)}
                      stroke={plan ? blue : color}
                      strokeDasharray={line && months[i].month === openMonth ? '5 4' : undefined}
                      strokeWidth="2.4"
                      vectorEffect="non-scaling-stroke"
                    />
                  ),
              )}
          </svg>
          {months.map((m, i) => {
            const v = values[i];
            const tone = Number(v) < 0 ? '#b54838' : color;
            const title = [
              m.name,
              ...(plan ? [metric, 'plan'] : [metric]).map(
                (k) => seriesNames[k] + ' ' + fmt(k, m.stats[k]),
              ),
            ].join(', ');
            const below = line && v != null && y(v) < 88 && Number(v) < Number(average);
            const nearPlan =
              plan && series[i] != null && y(v) >= y(series[i]) && y(v) - y(series[i]) < 15;
            return (
              <button
                key={i}
                title={title}
                aria-label={title}
                aria-pressed={current === m.month}
                onClick={() => choose(m.month)}
              >
                {!line && v != null && (
                  <i
                    className={s.bar}
                    style={{
                      background: tone,
                      top: Math.min(y(v), y(0)) + '%',
                      height: Math.abs(y(v) - y(0)) + '%',
                    }}
                  />
                )}
                {(plan || line) && series[i] != null && (
                  <i
                    className={s.point}
                    style={{
                      top: y(series[i]) + '%',
                      background: plan ? 'white' : tone,
                      borderColor: plan ? blue : 'white',
                    }}
                  />
                )}
                {v != null && (
                  <b
                    style={{
                      color: tone,
                      top: y(nearPlan ? series[i] : v) + '%',
                      transform:
                        below || (Number(v) < 0 && y(v) < 88)
                          ? 'translate(-50%, 7px)'
                          : 'translate(-50%, -23px)',
                    }}
                  >
                    {label(v)}
                  </b>
                )}
                <span>
                  {m.name.slice(0, 3)}
                  {m.month === openMonth ? '*' : ''}
                </span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function Share({ value, color }: { value: Values[string]; color: string }) {
  return value == null ? null : (
    <>
      <span className={s.pct}>
        {' '}
        (<span>{fmt('share', value)}</span>)
      </span>
      <span className={s.track}>
        <i
          style={{
            width: Math.min(100, Math.abs(Number(value))) + '%',
            background: Number(value) < 0 ? '#bc493d' : color,
          }}
        />
      </span>
    </>
  );
}

const results = [
  ['count', 'Проекты'],
  ['L', 'Объём работ'],
  ['AG', 'Расходы'],
  ['AI', 'Прибыль'],
  ['margin', 'Маржа'],
];
const detailFields = [
  ...results,
  ['AH', 'Затраты, %'],
  ...costs.flatMap(([key, ratio, name]) => [
    [key, name],
    [ratio, name + ', %'],
  ]),
  ['AD', 'Комиссия'],
];
const purchases = [
  ['M', 'План материалов'],
  ['N', 'План материалов, %'],
  ['O', 'План работ'],
  ['P', 'План работ, %'],
  ['Q', 'Закупка'],
  ['R', 'Дозакупка'],
  ['S', 'Освещение'],
  ['T', 'Возврат'],
  ['U', 'Итог закупки'],
  ['G', 'Площадь, ft²'],
];

function Breakdown({
  title,
  values,
  fields,
}: {
  title: string;
  values: Values;
  fields: string[][];
}) {
  return (
    <details className={s.breakdown}>
      <summary>{title}</summary>
      <dl>
        {fields.map(([key, label]) => (
          <div key={key}>
            <dt>{label}</dt>
            <dd>{fmt(key, values[key])}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

export function Overview({
  report,
  month,
  annual,
  choose,
  toggleConcrete,
}: {
  toggleConcrete: (value: boolean) => void;
  report: Report;
  month: Month;
  annual: boolean;
  choose: ChartProps['choose'];
}) {
  const [metric, setMetric] = useState('L');
  const [picked, setPicked] = useState(['New Cage']);
  const [rates, setRates] = useState(true);
  const [basis, setBasis] = useState('revenue');
  const [cumulative, setCumulative] = useState(false);
  const [expanded, setExpanded] = useState('');
  const period = annual && report.annual ? report.annual : month;
  const { stats, concrete, costs: split } = period;
  const types = period.products ?? period.types;
  const current = annual ? 0 : month.month;
  const chart = { months: report.months, current, choose, openMonth: report.open_month };
  const articles = [...costs, ['other', '', 'Прочее', '#899fac']].map(([k, r, name, color]) => ({
    k,
    name,
    color,
    value: split?.[k]?.value ?? stats[k],
    share: split ? split[k]?.[basis] : stats[r],
  }));
  const available = products.filter((k) => report.months.some((m) => m.types[k]));
  const active = available.filter((k) => picked.includes(k));
  const selection = active.join('|') || 'all';
  const series = report.annual?.trends?.[selection];
  const months = report.months.map((m, i) => ({
    ...m,
    stats: series?.months[i] ?? (selection === 'all' ? m.stats : (m.types[selection] ?? {})),
  }));
  const trends = costs.slice(0, 2).reverse();
  const domain = months.flatMap((m) =>
    trends.map((row) => Number(m.stats[row[rates ? 1 : 0]] ?? 0)),
  );
  const peak = Math.max(1, ...report.months.map((m) => Number(m.stats.count ?? 0)));
  return (
    <div className={s.board}>
      <section className={s.cards} aria-label="Итоги за период">
        <article className={s.hero}>
          <div>
            Выполнено работ<strong>{fmt('L', stats.L)}</strong>
            <span>
              План <b>{fmt('plan', stats.plan)}</b>
            </span>
          </div>
          <Ring large value={stats.progress} />
        </article>
        {['AI', 'AG'].map((key, i) => {
          const ratio = i ? 'AH' : 'margin';
          return (
            <article key={key}>
              {i ? 'Расходы' : 'Прибыль'}
              <strong className={Number(stats[key]) < 0 ? s.loss : undefined}>
                {fmt(key, stats[key])}
              </strong>
              <div className={s.share}>
                <Ring value={stats[ratio]} />
                <span>
                  <b>{fmt(ratio, stats[ratio])}</b>
                  {i ? ' от объёма работ' : ' маржа'}
                </span>
              </div>
            </article>
          );
        })}
        <article>
          Выполнено проектов
          <div className={s.count}>
            <strong>{fmt('count', stats.count)}</strong>
            <span aria-hidden="true">
              {report.months.map((m) => (
                <i
                  key={m.month}
                  style={{
                    height: (100 * Number(m.stats.count ?? 0)) / peak + '%',
                    background: !current || current === m.month ? '#07896b' : '#c8dedb',
                  }}
                />
              ))}
            </span>
          </div>
          <Link
            to={
              '/installation/projects?year=' +
              report.year +
              '&month=' +
              (annual ? 'year' : month.month)
            }
          >
            Открыть реестр
          </Link>
        </article>
      </section>
      <div className={s.split}>
        <section>
          <header>
            <div className={s.tabs}>
              {metrics.map(([k, name]) => (
                <button key={k} aria-pressed={metric === k} onClick={() => setMetric(k)}>
                  {name}
                </button>
              ))}
            </div>
            <div className={s.segment}>
              {['По месяцам', 'С начала года'].map((t, i) => (
                <button
                  key={t}
                  aria-pressed={cumulative === !!i}
                  onClick={() => setCumulative(!!i)}
                >
                  {t}
                </button>
              ))}
            </div>
          </header>
          <div className={s.legend}>
            {cumulative ? 'Итого за год' : 'В среднем за месяц'}
            {(metric === 'L' ? ['L', 'plan'] : [metric]).map((k) => (
              <span key={k}>
                <i />
                {seriesNames[k]}{' '}
                <b>{fmt(k, (cumulative ? report.annual?.stats : report.annual?.average)?.[k])}</b>
              </span>
            ))}
            <small>{metric === 'count' ? 'шт.' : 'тыс. $'}</small>
          </div>
          <Plot
            {...chart}
            months={
              cumulative
                ? report.months.map((m) => ({ ...m, stats: m.cumulative ?? m.stats }))
                : report.months
            }
            metric={metric}
            color={metric === 'AG' ? blue : teal}
          />
        </section>
        <section>
          <header>
            <h2>Расходы по статьям</h2>
            <select
              aria-label="Показывать доли расходов"
              value={basis}
              onChange={(e) => setBasis(e.target.value)}
            >
              <option value="revenue">% от работ</option>
              <option value="expense">% от расходов</option>
            </select>
          </header>
          <div className={s.strip}>
            {articles.map((a) => (
              <i
                key={a.k}
                style={{ flexGrow: Math.max(0, Number(a.value ?? 0)), background: a.color }}
              />
            ))}
          </div>
          {articles.map((a) => (
            <div className={s.row} key={a.k}>
              <span>
                <i style={{ background: a.color }} />
                {a.name}
              </span>
              <span>{fmt('L', a.value)}</span>
              <span>{fmt('share', a.share)}</span>
            </div>
          ))}
          <div className={s.row}>
            <b>Всего</b>
            <b>{fmt('AG', stats.AG)}</b>
            <b>{basis === 'expense' ? (stats.AG ? '100%' : '—') : fmt('AH', stats.AH)}</b>
          </div>
          <div className={s.commission}>
            Комиссия отдельно <b>{fmt('AD', stats.AD)}</b>
          </div>
        </section>
      </div>
      <section className={s.products}>
        <header>
          <h2>Продукты</h2>
          <span>
            {annual ? '' : month.name + ' · '}
            {report.year} год
          </span>
          <div className={s.segment} aria-label="Учёт бетона">
            <button aria-pressed={!!report.withConcrete} onClick={() => toggleConcrete(true)}>
              Все работы
            </button>
            <button aria-pressed={!report.withConcrete} onClick={() => toggleConcrete(false)}>
              Без бетона
            </button>
          </div>
        </header>
        <div className={s.scroll}>
          <table aria-label="Продукты" className={s.productTable}>
            <thead>
              <tr>
                {['Продукт', 'Количество', 'Объём работ', 'Прибыль', 'Маржа'].map((k) => (
                  <th key={k}>{k}</th>
                ))}
              </tr>
            </thead>
            {Object.entries(types)
              .filter(([name, v]) => products.includes(name) || v.rows !== 0)
              .map(([name, v]) => {
                const index = products.indexOf(name);
                const color = inks[index] ?? '#8096a5';
                const fields = name === 'New Cage'
                  ? [...detailFields, ['allocated', 'В т. ч. прочее']]
                  : detailFields;
                return (
                  <tbody key={name}>
                    <tr>
                      <th>
                        <button
                          aria-expanded={expanded === name}
                          onClick={() => setExpanded(expanded === name ? '' : name)}
                        >
                          <svg
                            width="28"
                            height="28"
                            viewBox="-5 -5 34 34"
                            style={{ background: color + '18' }}
                            fill="none"
                            stroke={color}
                            strokeWidth="1.8"
                            strokeLinejoin="round"
                            aria-hidden="true"
                          >
                            <path d={glyphs[index] ?? glyphs[4]} />
                          </svg>
                          {workLabel(name, !!v.overhead)}
                          <span aria-hidden="true">{expanded === name ? '−' : '+'}</span>
                        </button>
                      </th>
                      <td>
                        {v.overhead ? '—' : fmt('count', v.count) + ' шт.'}
                        {!v.overhead && <Share value={v.countShare} color={color} />}
                      </td>
                      <td>
                        {fmt('L', v.L)}
                        <Share value={v.share} color={color} />
                      </td>
                      <td>
                        <b className={Number(v.AI) < 0 ? s.loss : undefined}>{fmt('AI', v.AI)}</b>
                        <Share value={v.AIShare} color={color} />
                      </td>
                      <td>{fmt('margin', v.margin)}</td>
                    </tr>
                    {expanded === name && (
                      <>
                        <tr>
                          <td colSpan={5}>
                            <div className={s.scroll}>
                              <table aria-label={'Показатели по месяцам · ' + workLabel(name)}>
                                <thead>
                                  <tr>
                                    <th>Месяц</th>
                                    {fields.map(([k, label]) => (
                                      <th key={k}>{label}</th>
                                    ))}
                                  </tr>
                                </thead>
                                <tbody>
                                  {report.months.map((m) => {
                                    const item = (m.products ?? m.types)[name];
                                    return (
                                      <tr key={m.month}>
                                        <th>
                                          <button
                                            aria-pressed={current === m.month}
                                            onClick={() => choose(m.month)}
                                          >
                                            {m.name}
                                          </button>
                                        </th>
                                        {fields.map(([k]) => (
                                          <td key={k}>
                                            {k === 'count' && v.overhead ? '—' : fmt(k, item?.[k])}
                                          </td>
                                        ))}
                                      </tr>
                                    );
                                  })}
                                </tbody>
                              </table>
                            </div>
                          </td>
                        </tr>
                      </>
                    )}
                  </tbody>
                );
              })}
            <tfoot>
              <tr>
                <th>Всего</th>
                <td>{fmt('count', stats.count)}</td>
                <td>{fmt('L', stats.L)}</td>

                <td>{fmt('AI', stats.AI)}</td>
                <td>{fmt('margin', stats.margin)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
        {!!types['New Cage']?.allocated && (
          <p className={s.allocation}>
            В расходах New Cage учтено {fmt('AG', types['New Cage'].allocated)} из статьи «Прочее».
          </p>
        )}
        {concrete && !report.withConcrete && (
          <Breakdown title="Бетон отдельно · вне итогов" values={concrete} fields={results} />
        )}
        <Breakdown title="План и закупки за период" values={stats} fields={purchases} />
      </section>
      <div className={s.dynamics}>
        <header>
          <h2>Динамика расходов</h2>
          <div className={s.filters} role="group" aria-label="Продукты для графиков">
            {available.map((k) => (
              <label key={k}>
                <input
                  type="checkbox"
                  checked={active.includes(k)}
                  onChange={() =>
                    setPicked(active.includes(k) ? active.filter((t) => t !== k) : [...active, k])
                  }
                />
                {k}
              </label>
            ))}
            <button aria-pressed={!active.length} onClick={() => setPicked([])}>
              Весь отдел
            </button>
          </div>
          <div className={s.segment}>
            <button aria-pressed={rates} onClick={() => setRates(true)}>
              % от работ
            </button>
            <button aria-pressed={!rates} onClick={() => setRates(false)}>
              Сумма, тыс. $
            </button>
          </div>
        </header>
        <div className={s.trends}>
          {trends.map(([k, r, , color]) => {
            const key = rates ? r : k;
            return (
              <section key={k}>
                <header>
                  <h2>
                    <i style={{ background: color }} />
                    Расходы на {k === 'AB' ? 'монтаж' : 'материалы'}
                  </h2>
                  <span>{report.year} год</span>
                </header>
                <div className={s.summary}>
                  <div>
                    Доля за год
                    <div>
                      <b style={{ color }}>{fmt(r, series?.annual[r])}</b>{' '}
                      {fmt(k, series?.annual[k])}
                    </div>
                  </div>
                  <div style={{ background: color + '10', color, borderColor: color + '35' }}>
                    Среднее за {series?.samples[key] ?? 0} мес.
                    <div>
                      <b>{fmt(r, series?.average[r])}</b> {fmt(k, series?.average[k])}
                    </div>
                  </div>
                </div>
                <Plot
                  {...chart}
                  months={months}
                  metric={key}
                  color={color}
                  line
                  average={series?.average[key]}
                  domain={domain}
                />
              </section>
            );
          })}
        </div>
        <p>
          Горизонтальный пунктир показывает среднее за месяцы с работами.
          {report.open_month && (
            <span className={s.partial}>
              * {report.months[report.open_month - 1].name} ещё не завершён
            </span>
          )}
        </p>
      </div>
    </div>
  );
}
