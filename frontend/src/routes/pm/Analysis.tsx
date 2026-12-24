import { useEffect, useState } from 'react';
import { http } from '../../api/client';

const labels = {
  total: 'Все активные',
  compared: 'Со сравнением',
  first: 'Первый разбор',
  entered: 'Вошли в выборку',
  left: 'Вышли из выборки',
  failed: 'Без ответа ИИ',
};
const states = {
  running: 'В работе',
  done: 'Завершён',
  failed: 'Ошибка запуска',
  partial: 'Частичный результат',
  interrupted: 'Прерван',
};
type Filter = keyof typeof labels;
type PM = 'team' | 'Jackie' | 'Robert';
type Run = {
  id: number;
  at: string;
  state: keyof typeof states;
  total: number | null;
};
type Answer = {
  evidence: string;
  uncertainty: string;
  step: string;
  check: string;
  difference: string;
  sources: string[];
  model: string;
};
type Card = {
  id: number;
  number: string;
  stage: string;
  pipe: string;
  priority: number;
  pm: PM;
  entered: boolean;
  status: 'ok' | 'pending' | 'failed';
  answer: Answer | null;
  previous: {
    at: string;
    answer: Answer;
    stage?: string;
    pm?: string;
    pilot?: boolean;
  } | null;
};
type Report = {
  runs: Run[];
  current?: Run;
  groups: Record<PM, Record<Filter | 'done', number>>;
  cards: Card[];
  left: Card[] | null;
};

function Review({
  row: r,
  left,
  running,
}: {
  row: Card;
  left: boolean;
  running: boolean;
}) {
  const a = r.answer,
    p = r.previous;
  const link = (
    <a
      target="_blank"
      rel="noreferrer"
      href={'https://screenfactory.amocrm.ru/leads/detail/' + r.id}
    >
      #{r.number.replace(/^#/, '')} ↗
    </a>
  );
  if (left)
    return (
      <article className="panel departed">
        {link} · {r.pm} · {r.pipe} / {r.stage}
      </article>
    );
  return (
    <article className={'panel lead level' + r.priority}>
      <div>
        {link}
        <b>{r.pm}</b>
        <small>{['', 'Сначала', 'Разобрать', 'По плану'][r.priority]}</small>
        <span className="context">
          {r.pipe} / {r.stage}
        </span>
        {r.entered && <strong>Вошла в выборку</strong>}
      </div>
      {a ? (
        <>
          <div>
            <b>Что известно</b>
            <p>{a.evidence}</p>
            <span className="context">{a.uncertainty}</span>
          </div>
          <div>
            <b>Следующий шаг</b>
            <p>{a.step}</p>
            <span className="context">{a.check}</span>
          </div>
          {p ? (
            <aside>
              <b>
                Изменения с {p.at} ET {p.pilot ? '· пилот' : ''}
              </b>
              {a.difference}
            </aside>
          ) : (
            <aside>Первый анализ этой сделки</aside>
          )}
          <footer>
            {a.sources.join(' · ')} · {a.model}
          </footer>
        </>
      ) : (
        <p>
          {r.status === 'failed'
            ? 'Нет проверенного ответа ИИ'
            : running
              ? 'Ожидает анализа…'
              : 'Анализ не завершён'}
        </p>
      )}
      {p && (
        <footer>
          <details>
            <summary>
              Предыдущий разбор · {p.at} ET {p.pm} {p.stage}
            </summary>
            <p>
              {p.answer.evidence} {p.answer.uncertainty}
            </p>
            <b>{p.answer.step}</b>
            {p.answer.check}
          </details>
        </footer>
      )}
    </article>
  );
}

export function Analysis() {
  const [data, setData] = useState<Report>();
  const [selected, select] = useState(0);
  const [pm, setPm] = useState<PM>('team');
  const [filter, choose] = useState<Filter>('total');
  const [q, search] = useState('');
  const [refresh, reload] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [notice, setNotice] = useState('');
  useEffect(() => {
    let alive = true,
      timer: number;
    const load = async () => {
      try {
        const d = await http.get<Report>(
          '/pm/analysis' + (selected ? '?run=' + selected : ''),
        );
        if (!alive) return;
        setData(d);
        setError(false);
        if (d.runs[0]?.state === 'running')
          timer = window.setTimeout(load, 4500);
      } catch {
        if (alive) setError(true);
      }
    };
    void load();
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [selected, refresh]);
  const latest = data?.runs[0];
  const run = data?.current;
  const running = latest?.state === 'running';
  function open(id: number) {
    setData(undefined);
    select(id);
    choose('total');
    search('');
    reload((x) => x + 1);
  }
  async function launch() {
    setBusy(true);
    setNotice('');
    try {
      await http.post('/pm/analysis', { latest: latest?.id ?? 0 });
      setPm('team');
    } catch {
      setNotice(
        'Сервер не подтвердил запуск. Проверьте последний результат перед повтором.',
      );
    } finally {
      open(0);
      setBusy(false);
    }
  }
  const counts = data?.groups?.[pm];
  const left = filter === 'left';
  const rows = ((left ? data?.left : data?.cards) ?? []).filter(
    (r) =>
      (pm === 'team' || r.pm === pm) &&
      [r.number, r.id, r.stage, r.pipe, r.answer?.step, r.answer?.difference]
        .join(' ')
        .toLowerCase()
        .includes(q.trim().toLowerCase().replace(/^#/, '')) &&
      {
        total: true,
        left: true,
        compared: !!r.previous && !!r.answer,
        first: !r.previous && !!r.answer,
        failed: r.status === 'failed',
        entered: r.entered,
      }[filter],
  );
  return (
    <div className="pm-scope">
      <div className="bound pm-main observer">
        <div className="heading">
          <div>
            <h1>ИИ-анализ сделок</h1>
            <div className="dates">
              Все активные сделки Jackie и Robert · Время Флориды
            </div>
          </div>
          <button
            className="run-ai"
            disabled={!data || busy || running || error}
            onClick={launch}
          >
            {busy
              ? 'Запускаем…'
              : running
                ? 'Идёт анализ…'
                : latest
                  ? 'Запустить новый анализ'
                  : 'Запустить ИИ-анализ'}
          </button>
        </div>
        <p className="ai-hint">
          Каждый запуск оплачивается через OpenAI и охватывает обоих PM при
          любых фильтрах. Используются этапы, задачи и отфильтрованные заметки.
          Без почты, SMS, звонков, изменений в CRM и отправки сообщений.
        </p>
        {notice && <p role="alert">{notice}</p>}
        {error ? (
          <p role="alert">
            Не удалось обновить данные.{' '}
            <button onClick={() => open(0)}>Обновить список</button>
          </p>
        ) : !data ? (
          <p role="status">Загружаем историю…</p>
        ) : !run ? (
          <p>Пока нет запусков. При первом анализе учтём разборы из пилота.</p>
        ) : (
          <>
            <div className="obs-tools">
              <select
                aria-label="История запусков"
                value={run.id}
                onChange={(e) => open(Number(e.target.value))}
              >
                {data.runs.map((x) => (
                  <option key={x.id} value={x.id}>
                    №{x.id} · {x.at} · {states[x.state]}
                  </option>
                ))}
              </select>
              {selected !== 0 && (
                <button onClick={() => open(0)}>К последнему запуску</button>
              )}
              <div className="switch">
                {(['team', 'Jackie', 'Robert'] as const).map((k) => (
                  <button
                    key={k}
                    aria-pressed={pm === k}
                    onClick={() => setPm(k)}
                  >
                    {k === 'team' ? 'Вся команда' : k}
                  </button>
                ))}
              </div>
            </div>
            {run.state === 'running' && (
              <p role="status">
                {run.total === null
                  ? 'Получаем актуальные сделки из CRM…'
                  : 'Готово ' +
                    data.groups.team.done +
                    ' из ' +
                    run.total +
                    ' · ошибок ' +
                    data.groups.team.failed}{' '}
                · Страницу можно закрыть.
              </p>
            )}
            {['interrupted', 'failed', 'partial'].includes(run.state) && (
              <p role="alert">
                {states[run.state]}. Часть данных может отсутствовать.
                Сохранённые разборы доступны в истории.
              </p>
            )}
            {run.total !== null && counts && (
              <>
                <div className="obs-metrics">
                  {(Object.keys(labels) as Filter[])
                    .filter(
                      (k) =>
                        data.left !== null || !['left', 'entered'].includes(k),
                    )
                    .map((k) => (
                      <button
                        key={k}
                        aria-pressed={filter === k}
                        onClick={() => {
                          choose(k);
                          search('');
                        }}
                      >
                        {labels[k]}
                        <strong>{counts[k]}</strong>
                      </button>
                    ))}
                </div>
                <div className="obs-tools">
                  <h2>{labels[filter]}</h2>
                  <input
                    type="search"
                    placeholder="Номер, этап, действие"
                    aria-label="Поиск сделок"
                    value={q}
                    onChange={(e) => search(e.target.value)}
                  />
                </div>
                <p className="ai-hint">
                  {left
                    ? 'Показан прежний этап. Сделка могла закрыться или сменить ответственного.'
                    : 'Сравнение с последним успешным разбором каждой сделки. Рекомендации ИИ стоит сверить с CRM.'}
                </p>
                {rows.map((r) => (
                  <Review
                    key={r.id}
                    row={r}
                    left={left}
                    running={run.state === 'running'}
                  />
                ))}
                {!rows.length && <p>По этим условиям сделок нет.</p>}
              </>
            )}
          </>
        )}
      </div>
    </div>
  );
}
