import { Link } from 'react-router-dom';
import { Area, AreaChart, ResponsiveContainer, ReferenceLine, XAxis } from 'recharts';
import s from './Installation.module.css';

type Value = number | string | null;
type Props = {
  months: { month: number; name: string; stats: Record<string, Value> }[];
  current: number;
  year: number;
  choose: (m: number) => void;
  fmt: (k: string, v: Value) => string;
  labels: Record<string, string>;
};

// Tremor Raw ProgressBar v0.0.3, adapted for CSS Modules and nullable ratios.
// Apache-2.0, see /tremor-license.txt.
function ProgressBar({ value, label, color }: { value: Value; label: string; color: string }) {
  if (value == null) return null;
  const safeValue = Math.min(100, Math.max(Number(value), 0));
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuenow={safeValue}
      aria-valuetext={value + '%'}
      aria-valuemax={100}
      className={s.track}
    >
      <div style={{ width: safeValue + '%', background: color }} />
    </div>
  );
}

export default function TremorOverview({ months, current, year, choose, fmt, labels }: Props) {
  const { name, stats } = months[current - 1];
  const data = months.map((m) => ({ ...m.stats, month: m.month }));
  const metrics = ['plan', 'L', 'progress', 'count', 'AG', 'AI', 'margin'];
  return (
    <>
      <div className={s.overview}>
        {[
          ['L', 'Доход', 'progress', 'Выполнение плана', '#4f46e5'],
          ['AG', 'Расход', 'AH', 'Доля в доходе', '#c36a23'],
          ['AI', 'Прибыль', 'margin', 'Маржа', Number(stats.AI) < 0 ? '#be3455' : '#058466'],
          ['count', 'Завершено проектов', '', '', '#1476bd'],
        ].map(([key, title, ratio, caption, color]) => (
          <section key={key} className={s.panel}>
            <header className={s.chartHeading}>
              {title}
              <span>{name}</span>
            </header>
            <strong style={{ color }}>{fmt(key, stats[key])}</strong>
            <div role="img" aria-label={title + ' за ' + year} className={s.spark}>
              <ResponsiveContainer initialDimension={{ width: 240, height: 60 }}>
                <AreaChart data={data} margin={{ left: 4, right: 4, top: 6, bottom: 2 }}>
                  <XAxis dataKey="month" hide />
                  <ReferenceLine x={current} stroke={color} strokeDasharray="3 2" />
                  <Area
                    type="linear"
                    dataKey={key}
                    stroke={color}
                    fill={color}
                    fillOpacity={0.1}
                    strokeWidth={2}
                    isAnimationActive={false}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
            {ratio ? (
              <div>
                {caption} <b>{fmt(ratio, stats[ratio])}</b>
              </div>
            ) : (
              <Link to={'/installation/projects?year=' + year + '&month=' + current}>
                Открыть реестр →
              </Link>
            )}
          </section>
        ))}
      </div>
      <div className={s.detail}>
        <section className={s.panel}>
          <h2>Результаты по месяцам · {year}</h2>
          <div className={s.matrix}>
            <table>
              <thead>
                <tr>
                  <th>Месяц</th>
                  {metrics.map((k) => (
                    <th key={k}>{labels[k]}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {months.map((m) => (
                  <tr key={m.month} className={m.month === current ? s.focusRow : ''}>
                    <th>
                      <button aria-pressed={current === m.month} onClick={() => choose(m.month)}>
                        {m.name}
                      </button>
                    </th>
                    {metrics.map((k) => (
                      <td key={k} className={Number(m.stats[k]) < 0 ? s.warning : ''}>
                        {fmt(k, m.stats[k])}
                        {k === 'progress' && (
                          <ProgressBar
                            label={m.name + ' · выполнение плана'}
                            value={m.stats[k]}
                            color={Number(m.stats[k]) >= 100 ? '#058466' : '#6366f1'}
                          />
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <section className={s.panel}>
          <h2>Затраты · {name.toLowerCase()}</h2>
          <p>Сумма и доля в доходе</p>
          {[
            ['Z', 'AA'],
            ['AB', 'AC'],
            ['V', 'W'],
            ['X', 'Y'],
            ['AG', 'AH'],
          ].map(([k, ratio]) => (
            <div className={s.cost} key={k}>
              <div>
                {labels[k]} <b>{fmt(k, stats[k])}</b> <span>{fmt(ratio, stats[ratio])}</span>
              </div>
              <ProgressBar
                value={stats[ratio]}
                label={labels[k]}
                color={k === 'AG' ? '#243859' : '#6366f1'}
              />
            </div>
          ))}
          <p>Комиссия отдельно · {fmt('AD', stats.AD)}</p>
        </section>
      </div>
    </>
  );
}
