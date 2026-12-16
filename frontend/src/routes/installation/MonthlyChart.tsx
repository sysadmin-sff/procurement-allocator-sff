import { useEffect, useRef, useState, type CSSProperties, type ComponentProps } from 'react';
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  LabelList,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import s from './Installation.module.css';

type Value = number | string | null;
type Props = {
  sheet?: boolean;
  title: string;
  keys: string[];
  months: { month: number; name: string; stats: Record<string, Value> }[];
  current: number;
  choose: (month: number) => void;
  labels: Record<string, string>;
  fmt: (key: string, value: Value) => string;
};

const colors: Record<string, string> = {
  plan: '#96b4ea',
  L: '#315ed1',
  count: '#0c9486',
  AI: '#078369',
  AG: '#d97232',
  AH: '#d97232',
  X: '#8961c6',
  Y: '#8961c6',
  Z: '#315ed1',
  AA: '#315ed1',
  AB: '#078369',
  AC: '#078369',
};
const compact = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 });

// Adapted from shadcn/ui ChartContainer (MIT), scoped with CSS Modules.
function ChartContainer({
  title,
  keys,
  palette,
  children,
}: Pick<Props, 'title' | 'keys'> & {
  palette: Record<string, string>;
  children: ComponentProps<typeof ResponsiveContainer>['children'];
}) {
  const style = Object.fromEntries(keys.map((k) => ['--color-' + k, palette[k]]));
  return (
    <div
      data-slot="chart"
      className={s.plot}
      role="img"
      aria-label={title}
      style={style as CSSProperties}
    >
      <ResponsiveContainer initialDimension={{ width: 540, height: 172 }}>
        {children}
      </ResponsiveContainer>
    </div>
  );
}

export default function MonthlyChart({
  title,
  keys,
  months,
  current,
  choose,
  labels,
  fmt,
  sheet,
}: Props) {
  const [hidden, setHidden] = useState<string[]>([]);
  const timeline = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = timeline.current;
    if (el && el.scrollWidth > el.clientWidth) {
      el.scrollLeft =
        ((el.scrollWidth - 76) * (current - 0.5)) / months.length - (el.clientWidth - 76) / 2;
    }
  }, [current, months.length]);
  const selected = months[current - 1];
  const palette: Record<string, string> = sheet
    ? {
        plan: '#407ebd',
        L: '#cc5856',
        AG: '#397fbd',
        AI: '#8060b7',
        AH: '#397fbd',
        AA: '#b14f84',
        Z: '#b14f84',
        AB: '#7752af',
        AC: '#7752af',
        X: '#c07b24',
        Y: '#c07b24',
        n_0: '#397fbd',
        n_1: '#b14f84',
        n_2: '#7752af',
        n_3: '#258078',
        n_4: '#b76521',
        n_5: '#546886',
        n_6: '#167b91',
      }
    : colors;
  const counts = keys[0] === 'count' || keys[0].startsWith('n_');
  const percent = keys[0] === 'AH';
  const bars = !sheet && (counts || keys[0] === 'plan');
  const visible = keys.every((k) => hidden.includes(k)) ? keys : keys.filter((k) => !hidden.includes(k));
  const data = months.map((m) => ({ ...m.stats, name: m.name }));
  const unit = counts ? '' : percent ? 'проценты' : 'USD';
  const short = (v: number) => compact.format(v) + (percent ? '%' : '');
  const label = (k: string) => (k === 'L' && keys[0] === 'plan' ? 'Факт' : labels[k].replace(', %', ''));
  return (
    <section className={s.panel}>
      <header className={s.chartHeading}>
        <h2>{title}</h2>
        <span>
          {selected?.name ?? 'Весь год'}
          {unit && ' · ' + unit}
        </span>
      </header>
      <div className={s.legend}>
        {keys.map((k) => (
          <button
            key={k}
            aria-pressed={visible.includes(k)}
            disabled={visible.length === 1 && visible.includes(k)}
            onClick={() =>
              setHidden(hidden.includes(k) ? hidden.filter((h) => h !== k) : [...hidden, k])
            }
          >
            <i aria-hidden="true" style={{ background: palette[k] }}>
              {sheet && visible.includes(k) ? '✓' : ''}
            </i>
            {label(k)} {selected && <b>{fmt(k, selected.stats[k])}</b>}
          </button>
        ))}
      </div>
      <div ref={timeline} className={s.timeline}>
        <div className={s.year}>
          <ChartContainer title={title} keys={keys} palette={palette}>
            <ComposedChart
              data={data}
              margin={{ top: 20, right: 0, bottom: 4, left: 0 }}
              onClick={({ activeTooltipIndex }) => {
                const target =
                  activeTooltipIndex == null ? undefined : months[Number(activeTooltipIndex)];
                if (target) choose(target.month);
              }}
            >
              <CartesianGrid vertical={false} stroke="#e7ecf3" />
              <XAxis dataKey="name" scale="band" hide />
              <YAxis
                width={76}
                tickFormatter={short}
                tickLine={false}
                axisLine={false}
                tick={{ fill: '#64748b', fontSize: 11 }}
                allowDecimals={!counts}
              />
              <ReferenceLine y={0} stroke="#ccd7e3" />
              {selected && <ReferenceLine x={selected.name} stroke="#9aaac3" strokeDasharray="3 3" />}
              <Tooltip
                cursor={{ fill: '#eef3fc' }}
                isAnimationActive={false}
                contentStyle={{ borderRadius: 10, fontSize: 12 }}
                formatter={(value, key) => [fmt(String(key), Number(value)), label(String(key))]}
              />
              {visible.map((k) =>
                bars ? (
                  <Bar
                    key={k}
                    dataKey={k}
                    fill={'var(--color-' + k + ')'}
                    radius={[4, 4, 0, 0]}
                    maxBarSize={32}
                    isAnimationActive={false}
                  >
                    {counts && <LabelList dataKey={k} position="top" fill="#215654" fontSize={12} />}
                  </Bar>
                ) : (
                  <Line
                    type={sheet ? 'monotone' : 'linear'}
                    key={k}
                    dataKey={k}
                    stroke={'var(--color-' + k + ')'}
                    strokeWidth={2.5}
                    dot={{ r: 3, fill: palette[k], stroke: 'white', strokeWidth: 1.5 }}
                    isAnimationActive={false}
                  />
                ),
              )}
            </ComposedChart>
          </ChartContainer>
          <div className={s.readings}>
            <div aria-hidden="true">
              <span />
              {(!counts || sheet) &&
                visible.map((k) => (
                  <b key={k} style={{ borderColor: palette[k] }}>
                    {label(k)}
                  </b>
                ))}
            </div>
            {months.map((m) => (
              <button
                key={m.month}
                aria-pressed={current === m.month}
                aria-label={
                  m.name + ', ' + visible.map((k) => label(k) + ' ' + fmt(k, m.stats[k])).join(', ')
                }
                onClick={() => choose(m.month)}
              >
                <span>{m.name.slice(0, 3)}</span>
                {(!counts || sheet) &&
                  visible.map((k) => (
                    <span key={k}>{m.stats[k] == null ? '—' : short(Number(m.stats[k]))}</span>
                  ))}
              </button>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
