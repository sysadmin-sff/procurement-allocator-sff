import { useEffect, useState } from 'react';
import { http } from '../../api/client';

const metrics = {
  total: 'Все сделки',
  ai: 'ИИ-разбор',
  urgent: 'Сначала',
  review: 'Разобрать',
  planned: 'По плану',
  old: 'Только прошлые сроки',
  repeated: '10+ продлений',
  new: 'Вошли в выборку',
  changed: 'Изменились',
  left: 'Вышли из выборки',
};
type Filter = keyof typeof metrics;
type PM = 'team' | 'Jackie' | 'Robert';
type Deal = { id: number; number: string; pm: PM; stage: string };
type Row = Deal & {
  ai?: {
    evidence: string;
    uncertainty: string;
    step: string;
    check: string;
    sources: string[];
    at: string;
    model: string;
  };
  pipe: string;
  entry: string | null;
  priority: 1 | 2 | 3;
  schedule: string[];
  materials: string | null;
  old: number;
  opened: number;
  onlyOld: boolean;
  next: string | null;
  earliest: string | null;
  repeats: number;
  topics: string[];
  evidence: string[];
  action: string;
  flags: string[];
  changes: string[];
  delta: string;
};
type Snapshot = {
  dates: string[];
  failed: string | null;
  at: string;
  previous: string | null;
  rows: Row[];
  left: Deal[];
  groups: Record<PM, Record<Filter, number>>;
};
const dates = (v: string | null) =>
  v ? v.split('-').reverse().join('.') : '—';
const link = (r: Deal) => (
  <a
    target="_blank"
    rel="noreferrer"
    href={'https://screenfactory.amocrm.ru/leads/detail/' + r.id}
  >
    #{r.number.replace(/^#/, '')} ↗
  </a>
);
const levels = ['', 'Сначала', 'Разобрать', 'По плану'];
const matches = (r: Row, k: Filter) =>
  ({
    total: true,
    ai: !!r.ai,
    urgent: r.priority === 1,
    review: r.priority === 2,
    planned: r.priority === 3,
    old: r.onlyOld,
    repeated: r.repeats >= 10,
    new: r.delta === 'new',
    changed: r.delta === 'changed',
    left: false,
  })[k];
export function Observer({ pilot = false }: { pilot?: boolean }) {
  const [data, setData] = useState<Snapshot>();
  const [on, setOn] = useState(pilot ? '2026-12-24' : '');
  const [pm, setPM] = useState<PM>('team');
  const [filter, choose] = useState<Filter>(pilot ? 'ai' : 'total');
  const [q, search] = useState('');
  const [pipe, pipeline] = useState('');
  const [failed, error] = useState(false);
  const [refresh, tick] = useState(0);
  useEffect(() => {
    let active = true;
    const load = () =>
      http
        .get<Snapshot>('/pm/observer' + (on ? '?on=' + on : ''))
        .then((v) => {
          if (active) {
            setData(v);
            error(false);
          }
        })
        .catch(() => {
          if (active) error(true);
        });
    void load();
    const timer = window.setInterval(load, 60000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [on, refresh]);
  function reset(k: Filter = 'total') {
    choose(k);
    search('');
    pipeline('');
  }
  const d = data;
  const comparison = !!d?.previous;
  const group = d?.groups?.[pm];
  const selected =
    !comparison && ['new', 'changed', 'left'].includes(filter)
      ? 'total'
      : filter;
  const visible = (r: Deal) => pm === 'team' || pm === r.pm;
  const contains = (values: unknown[]) =>
    values
      .flat()
      .join(' ')
      .toLowerCase()
      .includes(q.toLowerCase().trim().replace(/^#/, ''));
  const rows = (d?.rows ?? []).filter(
    (r) =>
      visible(r) &&
      matches(r, selected) &&
      (!pipe || r.pipe === pipe) &&
      contains([
        r.id,
        r.number,
        r.stage,
        r.pm,
        r.topics,
        r.evidence,
        r.flags,
        r.action,
        r.ai?.step,
        r.ai?.evidence,
        r.ai?.uncertainty,
        r.ai?.check,
        r.schedule,
        r.materials,
      ]),
  );
  const left = (d?.left ?? []).filter(
    (r) => visible(r) && contains([r.number, r.id, r.stage, r.pm]),
  );
  return (
    <div className="pm-scope">
      <div className="bound pm-main observer">
        <div className="heading">
          <div>
            <h1>Наблюдатель</h1>
            <div className="dates">
              Ежедневно с 07:00 · Флорида · Только чтение
            </div>
          </div>
          <div className="switch">
            {(['team', 'Jackie', 'Robert'] as const).map((k) => (
              <button
                aria-pressed={pm === k}
                key={k}
                onClick={() => {
                  setPM(k);
                  reset();
                }}
              >
                {k === 'team' ? 'Вся команда' : k}
              </button>
            ))}
          </div>
        </div>
        {failed && (
          <p role="alert">
            Не удалось обновить данные.{' '}
            <button onClick={() => tick((x) => x + 1)}>Повторить</button>
          </p>
        )}
        {d?.failed && (
          <p role="alert">
            Проверка {d.failed} не удалась. Следующая попытка в ближайший цикл
            синхронизации.
          </p>
        )}
        {!group || !d ? (
          <p role="status">
            {d
              ? 'Ожидаем первую успешную проверку. Данные появятся автоматически.'
              : failed
                ? 'Нет данных'
                : 'Загружаем проверку…'}
          </p>
        ) : (
          <>
            <div className="obs-period">
              <select
                aria-label="Дата проверки"
                value={on}
                onChange={(e) => {
                  setOn(e.target.value);
                  setData(undefined);
                  reset();
                }}
              >
                <option value="">Последняя проверка</option>
                {d.dates.map((x) => (
                  <option key={x} value={x}>
                    {dates(x)}
                  </option>
                ))}
              </select>
              <b>{d.at}</b>
              <span>
                {comparison
                  ? 'Сравнение с ' + d.previous
                  : 'За вчера нет среза. Изменения пока не рассчитываются.'}
              </span>
            </div>
            <div className="obs-metrics">
              {(Object.keys(metrics) as Filter[])
                .filter(
                  (k) => k !== 'ai' || !!d.groups.team.ai || selected === 'ai',
                )
                .filter(
                  (k) => comparison || !['changed', 'new', 'left'].includes(k),
                )
                .map((k) => (
                  <button
                    key={k}
                    aria-pressed={k === selected}
                    onClick={() => reset(k)}
                  >
                    <strong>{group[k]}</strong>
                    {metrics[k]}
                  </button>
                ))}
            </div>
            <details>
              <summary>Что проверено и как читать сигналы</summary>
              <p>
                ИИ-разбор — разовая проверка десяти сделок 24 декабря. Модель
                видит сокращённые фрагменты задач, результатов и обычных
                заметок, историю этапов и график. Сверяйте вывод с карточкой
                CRM. Рекомендации не влияют на KPI и не исполняются
                автоматически.
              </p>
              <p>
                Все активные сделки с Jackie или Robert в поле ответственного.
                Проверяем открытые задачи, привязанные к сделке, историю этапов,
                поля графика в CRM и ключевые слова из двух последних подходящих
                обычных заметок за месяц. Почта, SMS и звонки не анализируются.
              </p>
              <p>
                Сначала показаны близкие выезды, замеры на сегодня и возможные
                препятствия к разрешениям и инспекциям. «10+ продлений»
                означает, что одну из открытых задач переносили вперёд минимум
                десять раз за последние 30 дней. Это повод для проверки. На KPI
                он не влияет.
              </p>
              <p>
                Сравниваем с предыдущим календарным днём по ID сделки. Изменения
                касаются этапа, ответственного, задач, тем, графика или рисков.
                Выход из выборки может означать смену PM. Снятие сигнала не
                подтверждает выполнение работы.
              </p>
            </details>
            <div className="obs-tools">
              <h2>{metrics[selected]}</h2>
              {selected !== 'left' && (
                <select
                  aria-label="Воронка"
                  value={pipe}
                  onChange={(e) => pipeline(e.target.value)}
                >
                  <option value="">Все воронки</option>
                  {[...new Set(d.rows.map((r) => r.pipe))].map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
              )}
              <input
                type="search"
                aria-label="Поиск сделок"
                value={q}
                placeholder="Номер, этап или тема"
                onChange={(e) => search(e.target.value)}
              />
            </div>
            {selected === 'left'
              ? left.map((r) => (
                  <article className="panel departed" key={r.id}>
                    {link(r)} · {r.pm} · {r.stage} · Вышла из выборки
                  </article>
                ))
              : rows.map((r) => (
                  <article
                    key={r.id}
                    className={'panel lead level' + r.priority}
                  >
                    <div>
                      {link(r)}
                      <b>{r.pm}</b>
                      <small>{levels[r.priority]}</small>
                    </div>
                    <div>
                      <small>
                        {r.pipe} · с {dates(r.entry)}
                      </small>
                      <h3>{r.stage}</h3>
                      {r.flags.map((x) => (
                        <p key={x} className="signal">
                          {x}
                        </p>
                      ))}
                      {!!r.schedule.length && <p>{r.schedule.join(' · ')}</p>}
                      {r.materials && <p>Материалы · {r.materials}</p>}
                    </div>
                    <div>
                      <small>
                        {r.ai
                          ? 'Следующий шаг по версии ИИ'
                          : 'Предлагаемый шаг'}
                      </small>
                      <p>{r.ai?.step ?? r.action}</p>
                      {!!r.topics.length && (
                        <p className="context">
                          Задачи · {r.topics.join(', ')}
                        </p>
                      )}
                      {r.evidence.map((x, i) => (
                        <p className="context" key={i}>
                          Заметка {x}
                        </p>
                      ))}
                    </div>
                    {r.ai && (
                      <section className="ai-review">
                        <header>
                          <b>ИИ-разбор</b> · {r.ai.at} ET · {r.ai.model} ·
                          Разовая оценка
                        </header>
                        <div>
                          <strong>На чём основан вывод</strong>
                          <p>{r.ai.evidence}</p>
                        </div>
                        <div>
                          <strong>Что уточнить</strong>
                          <p>{r.ai.uncertainty}</p>
                        </div>
                        <div>
                          <strong>Как проверить результат</strong>
                          <p>{r.ai.check}</p>
                        </div>
                        <details>
                          <summary>
                            Источники в CRM и исходная рекомендация
                          </summary>
                          <ul>
                            {r.ai.sources.map((x) => (
                              <li key={x}>{x}</li>
                            ))}
                          </ul>
                          <p>{r.action}</p>
                        </details>
                      </section>
                    )}
                    <footer>
                      Открыто {r.opened} · С прошедшей датой {r.old} · Первый
                      срок {dates(r.earliest)} · Следующий срок {dates(r.next)}{' '}
                      · Макс. продлений одной задачи {r.repeats}
                    </footer>
                    {comparison && (
                      <aside>
                        {r.changes.join(' • ') || 'Без изменений по сигналам'}
                      </aside>
                    )}
                  </article>
                ))}
            {!(selected === 'left' ? left : rows).length && (
              <p role="status">
                Нет сделок по этому фильтру.{' '}
                <button onClick={() => reset()}>Сбросить фильтр</button>
              </p>
            )}
          </>
        )}
      </div>
    </div>
  );
}
