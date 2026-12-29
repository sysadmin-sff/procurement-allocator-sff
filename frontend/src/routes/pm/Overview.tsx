import { useState, type ReactNode, type ComponentType } from 'react';
import type { PmSnapshot } from './Panel';
import './overview.css';

type PM = keyof PmSnapshot['work'];
type Lead = {
  id: number;
  number: string;
  stage: string;
  pipe: string;
  priority: number;
  flags: string[];
  next: string | null;
  pm: string;
  action: string;
  schedule: string[];
};
type Point = { date: string; score: number | null; size: number };
export type Summary = {
  trend: Point[];
  deals: Lead[] | null;
  active: number | null;
  planned: number | null;
  attention: { rank: number; task?: number; lead?: number }[];
  count: number;
  deviations: number[];
  violations: number;
  rejected: PmSnapshot['cases'];
  events: { at: string; task: number; label: string }[];
};
const labels = {
  deal: 'Контроль сделок',
  task: 'Сроки задач',
  response: 'Ответы клиентам',
  risk: 'Эскалация рисков',
};
const dt = (s: string) => s.split('-').reverse().join('.');
const short = (s: string) =>
  new Date(s + 'T12:00Z').toLocaleDateString('ru', {
    day: 'numeric',
    month: 'short',
    timeZone: 'UTC',
  });
const mark = (n: number) => n.toFixed(1).replace('.', ',');
const number = (l: Lead) => '#' + l.number.replace(/^#/, '');
function Trend({ points }: { points: Point[] }) {
  const x = (i: number) =>
    points.length < 2 ? 200 : 5 + (390 * i) / (points.length - 1);
  const y = (s: number) => 46 - s * 4;
  if (!points.some((p) => p.score !== null))
    return <small>Нет оценок для графика</small>;
  return (
    <div className="pm-trend">
      <svg
        viewBox="0 0 400 50"
        preserveAspectRatio="none"
        role="img"
        aria-label="Динамика оценки по дням"
      >
        <defs>
          <linearGradient id="pm-fill" x2="0" y2="1">
            <stop stopColor="#73edc6" stopOpacity=".28" />
            <stop offset="1" stopColor="#73edc6" stopOpacity="0" />
          </linearGradient>
        </defs>
        {[6, 26, 46].map((h) => (
          <path key={h} stroke="#ffffff19" d={'M0 ' + h + 'h400'} />
        ))}
        {points.map(({ date, score, size }, i) => {
          if (score === null) return null;
          const prev = points[i - 1]?.score;
          const segment =
            prev == null
              ? ''
              : 'M' + x(i - 1) + ' ' + y(prev) + ' L' + x(i) + ' ' + y(score);
          return (
            <g key={date}>
              {segment && (
                <>
                  <path
                    d={segment + ' V49 H' + x(i - 1) + ' Z'}
                    fill="url(#pm-fill)"
                  />
                  <path
                    d={segment}
                    fill="none"
                    stroke="#74ebc4"
                    strokeWidth="2"
                  />
                </>
              )}
              <circle
                cx={x(i)}
                cy={y(score)}
                r={i === points.length - 1 ? 3.4 : 2.2}
                fill="#b2fbe3"
              >
                <title>
                  {dt(date)} · {mark(score)} / 10 · обязательств {size}
                </title>
              </circle>
            </g>
          );
        })}
      </svg>
      <div>
        <span>{short(points[0].date)}</span>По дням
        <span>{short(points[points.length - 1].date)}</span>
      </div>
    </div>
  );
}

export function Overview({
  d,
  pm,
  setPM,
  select,
  review,
  tasks,
  channels,
  dates,
  loading,
  Drawer,
}: {
  d: PmSnapshot;
  pm: PM;
  setPM: (p: PM) => void;
  select: (id: number) => void;
  review?: () => void;
  tasks: () => void;
  channels: () => void;
  dates?: (close: () => void) => ReactNode;
  loading: boolean;
  Drawer: ComponentType<{ close: () => void; children: ReactNode }>;
}) {
  const [tab, setTab] = useState(0),
    [all, expand] = useState(false);
  const [detail, show] = useState<
    Lead | 'formula' | 'dates' | 'mail' | 'history' | null
  >(null);
  const g = d.panels.day[pm],
    o = g.overview!,
    k = g.kpi!,
    w = d.work[pm],
    p = d.period;
  const incomplete = d.sync?.ok === false || d.missing > 0;
  const pick = (i: number) => {
    setTab(i);
    expand(false);
  };
  const dateLabel =
    p.since === p.until
      ? (p.until === p.max ? 'День среза · ' : '') + dt(p.until)
      : dt(p.since) + ' – ' + dt(p.until);
  const tabs = [
    'К разбору · ' + o.count,
    'Нарушения · ' + o.violations,
    'Сделки',
    'Лента',
  ];
  function row(
    key: string,
    ref: string,
    title: string,
    context: string,
    status: string,
    when: string,
    open: () => void,
    tone = '',
  ) {
    return (
      <button className="pm-row" key={key} onClick={open}>
        <span>
          <small className={tone}>◆</small> <small>{ref}</small> <b>{title}</b>
        </span>
        <small>{context}</small>
        <span>
          <em className={tone}>{status}</em>
          <small>{when}</small>
        </span>
      </button>
    );
  }
  const taskRow = (id: number, key: string, at?: string, label?: string) => {
    const t = d.rows[id],
      s = t.dayInfo.state;
    return row(
      key,
      'Задача №' + id,
      label ? label + ' · ' + t.kind : t.kind,
      t.dayInfo.pm + ' · amoCRM',
      t.dayInfo.other && s === 'ok' ? 'Закрыл другой сотрудник' : d.labels[s],
      at ?? t.day,
      () => select(id),
      s === 'open' ? 'hot' : s === 'ok' ? '' : 'warm',
    );
  };
  const leadRow = (l: Lead) =>
    row(
      'l' + l.id,
      number(l),
      l.flags[0] || l.stage,
      l.pm + ' · ' + l.pipe + ' / ' + l.stage,
      ['', 'В приоритете', 'Проверить', 'По плану'][l.priority],
      l.next ? 'до ' + dt(l.next) : 'Нет следующего срока',
      () => show(l),
      ['', 'hot', 'warm', ''][l.priority],
    );
  const items =
    tab === 0
      ? o.attention
      : tab === 1
        ? [...o.rejected, ...o.deviations]
        : tab === 2
          ? (o.deals ?? [])
          : o.events;
  const limit = tab === 0 ? 3 : 8;
  const strip = [
    [
      'Сделки',
      o.active,
      o.active == null ? 'Нет среза' : 'Со сроком · ' + o.planned,
      () => pick(2),
    ],
    ['Задачи', g.total, 'Остаток дня · ' + g.pending, tasks],
    [
      'Звонки',
      w.call?.total,
      w.call ? 'Исх. · ' + w.call.outgoing : 'Нет данных',
      channels,
    ],
    [
      'SMS',
      w.sms?.total,
      w.sms ? 'Исх. · ' + w.sms.outgoing : 'Нет данных',
      channels,
    ],
    [
      'Email',
      w.gmail?.total,
      w.gmail ? 'Исх. · ' + w.gmail.outgoing : 'Нет данных',
      () => show('mail'),
    ],
    [
      'Встречи',
      w.calendar?.total,
      w.calendar ? 'В календаре' : 'Нет данных',
      channels,
    ],
  ] as const;
  return (
    <div className="pm-overview">
      <div className="pm-controls">
        <div>
          <h1>Контроль работы PM</h1>
          <small>Флорида · Синхронизация {d.synced} ET</small>
        </div>
        <select
          aria-label="Сотрудник"
          value={pm}
          onChange={(e) => {
            setPM(e.target.value as PM);
            pick(0);
          }}
        >
          <option value="team">Вся команда</option>
          <option value="Jackie">Jackie Kori</option>
          <option value="Robert">Robert Brown</option>
        </select>
        <button disabled={!dates || loading} onClick={() => show('dates')}>
          {loading ? 'Загрузка…' : dateLabel}
        </button>
      </div>
      {incomplete && (
        <p role="alert">
          {d.sync?.ok === false
            ? 'Сбой синхронизации ' + d.sync.attempt + '. '
            : ''}
          История неполная. Расчёт приостановлен.
        </p>
      )}
      <div className="pm-pair">
        <section className="pm-grade">
          <div>
            <b>Оценка PM</b>
            <small>Предварительно</small>
          </div>
          <button onClick={() => show('formula')}>
            {incomplete ? (
              'Данные неполные'
            ) : k.score === null ? (
              'Нет оценки'
            ) : (
              <>
                <strong>{mark(k.score)}</strong> / 10
              </>
            )}
          </button>
          <span>
            Обязательств · {k.size}　 Категорий · {k.coverage} из 4
          </span>
          {!incomplete && (
            <button className="pm-chart" onClick={() => show('history')}>
              <Trend points={o.trend} />
            </button>
          )}
        </section>
        <section className="panel pm-rates">
          <div>
            <h2>Выполнение KPI</h2>
            <button onClick={() => show('formula')}>Расчёт</button>
          </div>
          {(Object.keys(labels) as (keyof typeof labels)[]).map((key) => {
            const v = k.items[key];
            return (
              <button
                key={key}
                onClick={
                  key === 'task' ? tasks : (review ?? (() => show('formula')))
                }
              >
                <span>{labels[key]}</span>
                <i>
                  <i style={{ width: (v.score ?? 0) + '%' }} />
                </i>
                <small>
                  {v.total ? v.ok + ' / ' + v.total : 'Нет проверок'}
                </small>
                <b>
                  {v.score === null ? '—' : v.score.toLocaleString('ru') + '%'}
                </b>
              </button>
            );
          })}
        </section>
      </div>
      <section className="panel pm-work">
        {strip.map(([name, value, hint, go]) => (
          <button key={name} onClick={go}>
            <small>{name}</small>
            <strong>{value ?? '—'}</strong>
            <small>{hint}</small>
          </button>
        ))}
      </section>
      <section className="panel pm-queue">
        <nav>
          {tabs.map((s, i) => (
            <button key={i} aria-pressed={tab === i} onClick={() => pick(i)}>
              {s}
            </button>
          ))}
          {review && (
            <button className="pm-add" onClick={review}>
              Добавить проверку
            </button>
          )}
        </nav>
        {tab === 1 && (
          <p>
            Отклонения по срокам задач и вручную подтверждённые нарушения.
            Решения доступны в журнале.
          </p>
        )}
        {tab === 2 && d.observed && <p>Активные сделки на {d.observed} ET</p>}
        {tab === 3 && <p>События задач со сроками в выбранном периоде · ET</p>}
        {(all ? items : items.slice(0, limit)).map((item, i) => {
          if (typeof item === 'number') return taskRow(item, 'd' + item);
          if ('seq' in item)
            return row(
              'v' + item.seq,
              item.ref,
              item.proof,
              item.pm ?? '',
              'Нарушение',
              item.due ?? '',
              () => review?.(),
              'hot',
            );
          if ('stage' in item) return leadRow(item);
          if ('at' in item)
            return taskRow(item.task, 'e' + i, item.at, item.label);
          return item.task
            ? taskRow(item.task, 't' + item.task)
            : leadRow(o.deals!.find((l) => l.id === item.lead)!);
        })}
        {!items.length && (
          <p>
            {tab === 2 && !o.deals
              ? 'На эту дату нет среза сделок.'
              : 'Нет записей по выбранным условиям.'}
          </p>
        )}
        <footer>
          <small>
            {tab === 0
              ? (d.observed ? 'Сделки на ' + d.observed : 'Нет среза сделок') +
                ' · Риск и потери в долларах не учтены'
              : d.start + ' – ' + d.end + ' ET'}
          </small>
          {review && <button onClick={review}>Журнал ↗</button>}
          {items.length > limit && (
            <button onClick={() => expand(!all)}>
              {all ? 'Свернуть' : 'Показать все · ' + items.length}
            </button>
          )}
        </footer>
      </section>
      {detail && (
        <Drawer close={() => show(null)}>
          {detail === 'dates' ? (
            <>
              <h2>Период · Флорида</h2>
              <p>
                Доступны данные с {dt(p.min)} по {dt(p.max)} включительно.
              </p>
              {dates?.(() => show(null))}
            </>
          ) : detail === 'mail' ? (
            <>
              <h2>Email</h2>
              <p>{dateLabel}</p>
              {w.gmail ? (
                <p>
                  Всего {w.gmail.total} · Входящие {w.gmail.incoming} · Отправлено{' '}
                  {w.gmail.outgoing}
                </p>
              ) : (
                <p>За выбранный период нет данных Gmail.</p>
              )}
              <p>
                Учитываем отдельные письма, включая архив. Черновики, спам и
                корзину пропускаем. Темы, тексты и вложения не загружаем.
              </p>
            </>
          ) : detail === 'history' ? (
            <>
              <h2>Динамика оценки</h2>
              <p>
                По датам обязательств. Для одного дня показано до двух недель
                истории. Выходные без обязательств пропущены.
              </p>
              {o.trend.map((t) => (
                <p key={t.date}>
                  {dt(t.date)} ·{' '}
                  {t.score === null ? 'Нет оценки' : mark(t.score) + ' / 10'} ·
                  обязательств {t.size}
                </p>
              ))}
            </>
          ) : detail === 'formula' ? (
            <>
              <h2>Расчёт KPI</h2>
              <p>
                Доля выполненных в срок умножается на вес категории. Итог равен
                сумме этих значений, делённой на сумму применимых весов и
                умноженной на 10. Округляем только итог.
              </p>
              {(Object.keys(labels) as (keyof typeof labels)[]).map((key) => {
                const v = k.items[key];
                return (
                  <p key={key}>
                    <b>
                      {labels[key]} · вес {v.weight}
                    </b>
                    <br />
                    {v.total
                      ? v.ok +
                        ' из ' +
                        v.total +
                        (incomplete
                          ? ''
                          : ' · вклад ' +
                            v.points?.toLocaleString('ru') +
                            ' балла')
                      : 'Нет проверок, вес исключён'}
                  </p>
                );
              })}
              <p>
                У задач учитывается результат до конца дня во Флориде. Остаток
                дня и спорные переносы не входят в балл. Сделки, ответы и
                эскалации оцениваются вручную. Объём активности на балл не
                влияет.
              </p>
            </>
          ) : (
            <>
              <h2>
                {number(detail)} · {detail.pm}
              </h2>
              <p>
                {detail.pipe} / {detail.stage} · срез {d.observed}
              </p>
              <p>{detail.flags.join(' · ') || 'Нет сигналов для проверки'}</p>
              <b>Следующее действие</b>
              <p>{detail.action}</p>
              <p>
                {detail.next
                  ? 'Ближайший срок ' + dt(detail.next)
                  : 'Нет следующего срока'}
                <br />
                {detail.schedule.join(' · ')}
              </p>
              <a
                href={
                  'https://screenfactory.amocrm.ru/leads/detail/' + detail.id
                }
                target="_blank"
                rel="noreferrer"
              >
                Открыть сделку в amoCRM ↗
              </a>
              {g.ids
                .filter(
                  (i) =>
                    d.rows[i].entity === 'leads' &&
                    d.rows[i].entityId === detail.id,
                )
                .map((i) => (
                  <p key={i}>
                    <button
                      onClick={() => {
                        show(null);
                        select(i);
                      }}
                    >
                      {d.rows[i].kind} · {d.rows[i].day} ↗
                    </button>
                  </p>
                ))}
            </>
          )}
        </Drawer>
      )}
    </div>
  );
}
