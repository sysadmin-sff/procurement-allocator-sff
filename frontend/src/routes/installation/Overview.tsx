import { useState } from 'react';
import { Link } from 'react-router-dom';
import type { Month, Report, Values } from './Installation';
import { fmt, workLabel } from './format';
import s from './Overview.module.css';

const costs = [
  ['Z', 'AA', 'Материалы', '#088579'],
  ['AB', 'AC', 'Монтаж', '#547dcc'],
  ['V', 'W', 'Инж. план', '#e6ac49'],
  ['X', 'Y', 'Пермит', '#9572c9'],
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
const compact = new Intl.NumberFormat('en-US', {
  notation: 'compact',
  maximumFractionDigits: 0,
});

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
function Bars({
  months,
  current,
  choose,
  keys,
  color,
  scale,
}: ChartProps & { keys: string[]; color: string; scale?: number[] }) {
  // Scale only the bar geometry. Labels and tooltips use the report values.
  const domain = scale ?? months.flatMap((m) => keys.map((k) => Number(m.stats[k] ?? 0)));
  const low = Math.min(0, ...domain),
    high = Math.max(0, ...domain);
  const height = (v: number) => (100 * Math.abs(v)) / (high - low || 1) + '%';
  return (
    <div className={s.scroll}>
      <div className={s.bars}>
        {months.map((m) => {
          const title = [
            m.name,
            ...keys.map((k) => seriesNames[k] + ' ' + fmt(k, m.stats[k])),
          ].join(', ');
          const value = m.stats[keys[0]];
          return (
            <button
              key={m.month}
              title={title}
              aria-label={title}
              aria-pressed={current === m.month}
              onClick={() => choose(m.month)}
            >
              <b>
                {typeof value === 'number'
                  ? keys[0] === 'AA' || keys[0] === 'AC'
                    ? fmt(keys[0], value)
                    : compact.format(value)
                  : '—'}
              </b>
              <span className={s.plot}>
                {keys.map((k) => {
                  const v = Number(m.stats[k] ?? 0);
                  return (
                    <span key={k}>
                      <i
                        style={{
                          background: v < 0 ? '#b64839' : k === 'plan' ? '#b4c6e7' : color,
                          height: height(v),
                          bottom: height(Math.min(0, v) - low),
                        }}
                      />
                    </span>
                  );
                })}
              </span>
              {m.name.slice(0, 3)}
            </button>
          );
        })}
      </div>
    </div>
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
}: {
  report: Report;
  month: Month;
  annual: boolean;
  choose: ChartProps['choose'];
}) {
  const [metric, setMetric] = useState('L');
  const [product, setProduct] = useState('New Cage');
  const [rates, setRates] = useState(true);
  const [expanded, setExpanded] = useState('');
  const { stats, types, concrete } = annual && report.annual ? report.annual : month;
  const current = annual ? 0 : month.month;
  const chart = { months: report.months, current, choose };
  const products = Object.keys(types).filter((k) => !types[k].overhead);
  const selected = product === 'all' || products.includes(product) ? product : products[0];
  const months = report.months.map((m) => ({
    ...m,
    stats: selected === 'all' ? m.stats : (m.types[selected] ?? {}),
  }));
  const trends = costs.slice(0, 2).reverse();
  const scale = months.flatMap((m) =>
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
          <div className={s.tabs}>
            {metrics.map(([k, name]) => (
              <button key={k} aria-pressed={metric === k} onClick={() => setMetric(k)}>
                {name}
              </button>
            ))}
          </div>
          <div className={s.legend}>
            {report.year} · {metric === 'count' ? 'шт.' : 'USD'}{' '}
            {metric === 'L' && (
              <>
                <span>● Факт</span>
                <span>● План</span>
              </>
            )}
          </div>
          <Bars
            {...chart}
            keys={metric === 'L' ? ['L', 'plan'] : [metric]}
            color={metric === 'AG' ? '#456ac1' : '#07896b'}
          />
        </section>
        <section>
          <header>
            <h2>Расходы по статьям</h2>
            <details>
              <summary aria-label="Как считаются расходы">?</summary>Доли показаны от дохода за
              период {report.withConcrete ? 'с бетоном' : 'без бетона'}. Комиссия не входит в
              расходы.
            </details>
          </header>
          <div className={s.strip}>
            {costs.map(([k, , name, color]) => (
              <i
                key={k}
                title={name + ' ' + fmt(k, stats[k])}
                style={{
                  flexGrow: Math.max(0, Number(stats[k] ?? 0)),
                  background: color,
                }}
              />
            ))}
          </div>
          {costs.map(([k, r, name, color]) => (
            <div className={s.row} key={k}>
              <span>
                <i style={{ background: color }} />
                {name}
              </span>
              <b>{fmt(k, stats[k])}</b>
              {fmt(r, stats[r])}
            </div>
          ))}
          <div className={s.row}>
            <b>Всего</b>
            <b>{fmt('AG', stats.AG)}</b>
            <b>{fmt('AH', stats.AH)}</b>
          </div>
          <div className={s.commission}>
            Комиссия отдельно <b>{fmt('AD', stats.AD)}</b>
          </div>
        </section>
      </div>
      <section>
        <header>
          <h2>Продукты</h2>
          {annual ? 'Весь год' : month.name} · {report.year}
        </header>
        <div className={s.scroll}>
          <table>
            <thead>
              <tr>
                {['Продукт', 'Количество', 'Объём работ', 'Доля работ', 'Прибыль', 'Маржа'].map(
                  (k) => (
                    <th key={k}>{k}</th>
                  ),
                )}
              </tr>
            </thead>
            {Object.entries(types).map(([name, v]) => (
              <tbody key={name}>
                <tr>
                  <th>
                    <button
                      aria-expanded={expanded === name}
                      onClick={() => setExpanded(expanded === name ? '' : name)}
                    >
                      {expanded === name ? '−' : '+'} {workLabel(name, !!v.overhead)}
                    </button>
                  </th>
                  <td>{v.overhead ? '—' : fmt('count', v.count)}</td>
                  <td>{fmt('L', v.L)}</td>
                  <td>
                    {fmt('share', v.share)}
                    <span className={s.track}>
                      <i
                        style={{
                          width: Math.min(100, Math.max(0, Number(v.share ?? 0))) + '%',
                        }}
                      />
                    </span>
                  </td>
                  <td className={Number(v.AI) < 0 ? s.loss : undefined}>{fmt('AI', v.AI)}</td>
                  <td>{fmt('margin', v.margin)}</td>
                </tr>
                {expanded === name && (
                  <>
                    <tr>
                      <td colSpan={6}>
                        <div className={s.scroll}>
                          <table aria-label={'Показатели по месяцам · ' + workLabel(name)}>
                            <thead>
                              <tr>
                                <th>Месяц</th>
                                {detailFields.map(([k, label]) => (
                                  <th key={k}>{label}</th>
                                ))}
                              </tr>
                            </thead>
                            <tbody>
                              {report.months.map((m) => {
                                const item = m.types[name];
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
                                    {detailFields.map(([k]) => (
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
            ))}
            <tfoot>
              <tr>
                <th>Всего</th>
                <td>{fmt('count', stats.count)}</td>
                <td>{fmt('L', stats.L)}</td>
                <td />
                <td>{fmt('AI', stats.AI)}</td>
                <td>{fmt('margin', stats.margin)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
        {concrete && !report.withConcrete && (
          <Breakdown title="Бетон отдельно · вне итогов" values={concrete} fields={results} />
        )}
        <Breakdown title="План и закупки за период" values={stats} fields={purchases} />
      </section>
      {selected && (
        <section>
          <header>
            <h2>Динамика расходов</h2>
            <select
              aria-label="Продукт для графиков"
              value={selected}
              onChange={(e) => setProduct(e.target.value)}
            >
              <option value="all">Весь отдел</option>
              {products.map((k) => (
                <option key={k} value={k}>
                  {workLabel(k)}
                </option>
              ))}
            </select>
            <div className={s.tabs}>
              <button aria-pressed={rates} onClick={() => setRates(true)}>
                % от работ
              </button>
              <button aria-pressed={!rates} onClick={() => setRates(false)}>
                Сумма, $
              </button>
            </div>
          </header>
          <div className={s.trends}>
            {trends.map(([k, r, name, color]) => (
              <div key={k}>
                <h3>{name}</h3>
                <Bars
                  {...chart}
                  months={months}
                  keys={[rates ? r : k]}
                  color={color}
                  scale={scale}
                />
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
