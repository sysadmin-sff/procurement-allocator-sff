import { useEffect, useRef, useState } from 'react';
import { Navigate } from 'react-router-dom';
import { http } from '../../api/client';
import { useCurrentUser } from '../../auth/AuthContext';
import { ErrorBanner } from '../../components/ErrorBanner';
import { useLiveRefresh } from '../../hooks/useLiveRefresh';
import { useMeasurementsRequest } from '../measurements/useMeasurementsRequest';
import { canAccessPayments } from './access';
import { PaymentMethodPicker } from './PaymentMethodPicker';
import './payment-dashboard.css';

const path = '/gantt/payments';
const slots = ['1', '2', '3', '4', '5'];
const labels = {
  paid: 'Оплачено',
  waiting: 'Ожидаем',
  unpaid: 'Не оплачено',
  unset: 'Без статуса',
  unknown: 'Уточнить',
};
const colors = { paid: 'settled', waiting: 'sent', unpaid: 'delay', unset: 'doubt', unknown: 'later' };
const tabs = {
  all: 'Все сделки',
  open: 'Остаток периода',
  expected: 'Ожидаем',
  other: 'Без подтверждения',
  paid: 'Оплачено',
  wait: 'Ожидаем оплату',
  unpaid: 'Не оплачено',
  unset: 'Без статуса',
  review: 'На сверку',
};
type Tab = keyof typeof tabs;
interface Payment {
  slot: string;
  amount: string;
  hit: boolean;
  state: keyof typeof labels;
  method: string;
}
interface Balance {
  total: string;
  paid: string;
  remaining: string;
  selected: string;
}
interface Deal extends Balance {
  lead_id: number;
  number: string;
  url: string;
  responsible: string;
  label: string;
  start: string;
  end: string | null;
  mount: string | null;
  concrete: string | null;
  anchor: string;
  payments: Payment[];
  comment: string;
  share: number;
  budget: string | null;
  mismatch: boolean;
  negative_slots: string[];
}
interface Card {
  title: string;
  start: string;
  end: string;
  open: string;
  wait: string;
  paid: string;
  other: string;
}
interface Dashboard {
  today: string;
  synced: string | null;
  sync_error: boolean;
  missing: number;
  owners: [number, string][];
  cards: Card[];
  signals: { wait: string; unpaid: string; unset: string };
  reviews: number;
  rows: Deal[];
  totals: Balance;
}
const day = (value: string | null) =>
  value
    ? new Date(value + 'T12:00:00Z')
        .toLocaleDateString('ru-RU', { day: 'numeric', month: 'short', timeZone: 'UTC' })
        .replace(/\.$/, '')
    : '—';
const range = (c: Card) => day(c.start) + ' – ' + day(c.end);
const paymentLabel = (slot: string) => 'Оплата №' + slot + (slot === '1' ? ' (аванс)' : '');
const selectClass = (active: boolean) => (active ? 'selected' : 'clear');

export function PaymentsPage() {
  const { role } = useCurrentUser();
  return canAccessPayments(role) ? <Schedule /> : <Navigate to="/gantt" replace />;
}

function Schedule() {
  const [filters, setFilters] = useState<Record<string, string>>({ tab: 'all', period: '0' });
  const [mode, setMode] = useState<'deals' | 'ledger'>('deals');
  const [page, setPage] = useState(0);
  const [full, setFull] = useState(false);
  const [detail, setDetail] = useState<Deal | null>(null);
  const [custom, setCustom] = useState(false);
  const [explain, setExplain] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const key = new URLSearchParams(filters).toString();
  const request = useMeasurementsRequest(key, () => http.get<Dashboard>(path + '/dashboard?' + key));
  useLiveRefresh('gantt', request.reload);
  const data = request.data;
  const busy = request.status === 'loading' || saving;
  const tab = filters.tab as Tab;
  const period = Number(filters.period);
  const card = data?.cards[period];
  const periodActive = ['open', 'paid', 'expected', 'other'].includes(tab);
  const metric =
    tab === 'all' || tab === 'open' ? 'Остаток' : tab === 'review' ? 'По графику' : tabs[tab];
  const modal = !!detail || custom || explain;
  useEffect(() => {
    if (modal) dialog.current?.showModal();
    else if (dialog.current?.open) dialog.current.close();
  }, [modal]);
  function close() {
    setDetail(null);
    setCustom(false);
    setExplain(false);
    setError(null);
  }
  function filter(change: Record<string, string>) {
    setPage(0);
    setFilters((prev) =>
      Object.fromEntries(Object.entries({ ...prev, ...change }).filter(([, v]) => v !== '')),
    );
  }
  function selectPeriod(index: number) {
    filter({ period: String(index), tab: ['paid', 'expected', 'other'].includes(tab) ? tab : 'open' });
  }
  async function save(row: Deal, field: string, before: string, after: string) {
    if (saving) return;
    if (before === after) return close();
    setSaving(true);
    setError(null);
    try {
      await http.patch<void>(path + '/' + row.lead_id, { field, before, after });
      close();
      request.reload();
    } catch (err) {
      setError(err);
    } finally {
      setSaving(false);
    }
  }
  function picker(row: Deal, p: Payment) {
    return (
      <PaymentMethodPicker
        label={'Способ оплаты ' + p.slot + ' · ' + row.number}
        value={p.method}
        disabled={busy}
        onChange={(value) => save(row, 'method' + p.slot, p.method, value)}
      />
    );
  }
  function matrixRow(row: Deal) {
    return (
      <div className="mr" key={row.lead_id}>
        <a className="dnum" href={row.url} target="_blank" rel="noreferrer" title="Открыть в amoCRM">
          <b>{row.number}</b>
          <small>{row.responsible}</small>
        </a>
        <div className="dstate">
          <span
            className={
              'badge ' +
              (row.label === 'Оплачено' ? 'green' : row.label === 'Ожидаем' ? 'blue' : 'gold')
            }
          >
            {row.label}
          </span>
        </div>
        <div className="dstart" title={row.concrete || 'Дата бетона не назначена'}>
          <small className="minihead">Бетон </small>
          {day(row.concrete)}
        </div>
        <div className="dend" title={row.mount || 'Дата монтажа не назначена'}>
          <small className="minihead">Монтаж </small>
          {day(row.mount)}
        </div>
        <div className="cheqs">
          {slots.map((slot) => {
            const p = row.payments.find((item) => item.slot === slot);
            const head = <span className="minihead">№{slot}</span>;
            return p ? (
              <div key={slot} className={'check ' + colors[p.state] + (p.hit ? ' mark' : '')}>
                <div
                  role="group"
                  className="payInfo"
                  aria-label={paymentLabel(slot) + ' · ' + p.amount + ' · ' + labels[p.state]}
                >
                  {head}
                  <strong>{p.amount}</strong>
                  <span>{labels[p.state]}</span>
                </div>
                {picker(row, p)}
              </div>
            ) : (
              <div key={slot} className="check nocheck">
                {head}—
              </div>
            );
          })}
        </div>
        <div className="dealbalance" title="Сумма пяти этапов по amoCRM">
          <span className="balpair balprice">
            Сумма <strong>{row.total}</strong>
          </span>
          <span className="balpair balpaid">
            Оплачено <strong>{row.paid}</strong>
          </span>
          <span className="balmeter">
            <span className="baltrack">
              <span style={{ width: row.share + '%' }} />
            </span>
            <span className="balpercent">{row.share}%</span>
          </span>
          <span className="balpair balrest">
            Остаток <strong>{row.remaining}</strong>
          </span>
          {row.mismatch && <span className="balalert">Сверить бюджет</span>}
        </div>
        <div className="periodFigure active">
          <small className="minihead">{metric}</small>
          <strong>{row.selected}</strong>
        </div>
        <button
          className="dmemo"
          onClick={() => setDetail(row)}
          aria-label={'Комментарий · ' + row.number}
          title={row.comment}
        >
          <span className="one">{row.comment || 'Добавить комментарий'}</span>
          <small className="two">Окончание · {day(row.end)}</small>
        </button>
      </div>
    );
  }
  const rows = data?.rows ?? [];
  const ledger = rows.flatMap((row) =>
    row.payments.filter((p) => p.hit || tab === 'all').map((p) => ({ row, p })),
  );
  const count = mode === 'deals' ? rows.length : ledger.length;
  const size = 50;
  const pages = Math.max(1, Math.ceil(count / size));
  const current = Math.min(page, pages - 1);
  function visible<T>(items: T[]) {
    return full ? items : items.slice(current * size, (current + 1) * size);
  }
  const alert = (
    <ErrorBanner
      error={error}
      conflictMessage="Данные изменились. Закройте карточку и обновите таблицу."
    />
  );
  return (
    <main id="sfcp" aria-busy={busy}>
      <header className="between header">
        <div className="hrow">
          <h2 className="dashTitle">График оплат</h2>
          <span className="small">
            {data?.synced &&
              'Обновлено ' +
                new Date(data.synced).toLocaleString('ru-RU', {
                  timeZone: 'America/New_York',
                  day: 'numeric',
                  month: 'short',
                  hour: '2-digit',
                  minute: '2-digit',
                }) +
                ' · Флорида'}
          </span>
        </div>
        <div className="tools">
          <span className="selectwrap">
            <select
              aria-label="Ответственный"
              value={filters.owner || ''}
              onChange={(e) => filter({ owner: e.target.value })}
            >
              <option value="">Все PM</option>
              {data?.owners.map(([id, name]) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
            </select>
          </span>
          <button onClick={() => setCustom(true)} disabled={!card}>
            Период
          </button>
          <button onClick={request.reload} disabled={busy}>
            Обновить
          </button>
        </div>
      </header>
      <div className="main">
        <ErrorBanner error={request.error} />
        {!modal && alert}
        {busy && !data && <p>Загружаем график…</p>}
        {data && card && (
          <>
            {data.sync_error && (
              <p className="red">Синхронизация amoCRM не подтверждена. Показан последний снимок.</p>
            )}
            <div className="tiles" data-period-active={periodActive}>
              {data.cards.map((c, i) => (
                <button
                  key={i}
                  className={'tile' + (periodActive && period === i ? ' chosen' : '')}
                  aria-pressed={periodActive && period === i}
                  onClick={() => selectPeriod(i)}
                >
                  <span className="between">
                    <span className="ttl">{c.title}</span>
                    <span className="small">{range(c)}</span>
                  </span>
                  <span className="cap">Остаток по сделкам</span>
                  <span className="big">{c.open}</span>
                  <span className="pair">
                    Ожидаем оплату <b>{c.wait}</b>
                  </span>
                  <span className="pair">
                    Без подтверждения <b>{c.other}</b>
                  </span>
                  <span className="pair">
                    Оплачено <b>{c.paid}</b>
                  </span>
                </button>
              ))}
            </div>
            <div className="between caption">
              <span>
                Период определяет дата окончания работ. Если её нет, берём первую дату бетона или
                монтажа.
              </span>
              <button className="clear" onClick={() => setExplain(true)}>
                Как считаем
              </button>
            </div>
            <div className="risk box" aria-label="Все даты">
              {(['wait', 'unpaid', 'unset', 'review'] as const).map((t) => (
                <button
                  key={t}
                  className={tab === t ? 'on' : ''}
                  aria-pressed={tab === t}
                  onClick={() => filter({ tab: tab === t ? 'all' : t })}
                >
                  <span>
                    <span className="small">{tabs[t]} · все даты</span>
                    <strong
                      className={
                        t === 'unpaid' ? 'red' : t === 'wait' ? 'blue' : t === 'review' ? 'gold' : ''
                      }
                    >
                      {t === 'review' ? data.reviews : data.signals[t]}
                    </strong>
                  </span>
                </button>
              ))}
            </div>
            <section className="box mg">
              <div className="between mtool">
                <div className="tools">
                  {(['all', 'open', 'expected', 'other', 'paid'] as const).map((t) => (
                    <button
                      key={t}
                      className={selectClass(tab === t)}
                      aria-pressed={tab === t}
                      onClick={() => filter({ tab: t })}
                    >
                      {tabs[t]}
                    </button>
                  ))}
                </div>
                <div className="tools">
                  <button
                    className={selectClass(!!filters.archive)}
                    aria-pressed={!!filters.archive}
                    onClick={() => filter({ archive: filters.archive ? '' : 'true' })}
                  >
                    {filters.archive ? 'Скрыть до 2026 года' : 'Показать до 2026 года'}
                  </button>
                  {tab === 'all' && (
                    <button
                      className={selectClass(!!filters.include_paid)}
                      onClick={() => filter({ include_paid: filters.include_paid ? '' : 'true' })}
                    >
                      {filters.include_paid
                        ? 'Скрыть полностью оплаченные'
                        : 'Показать полностью оплаченные'}
                    </button>
                  )}
                  <div className="switcher">
                    {(['deals', 'ledger'] as const).map((m) => (
                      <button
                        key={m}
                        className={selectClass(m === mode)}
                        onClick={() => {
                          setMode(m);
                          setPage(0);
                        }}
                      >
                        {m === 'deals' ? 'Сделки' : 'Платежи'}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
              <div className="between line2">
                <div className="hrow">
                  <span className="markbox" />
                  <b>
                    {metric} · {periodActive ? range(card) : 'Все даты'}
                  </b>
                  <strong className="green">{data.totals.selected}</strong>
                </div>
                <div className="tools">
                  <span className="selectwrap">
                    <select
                      aria-label="Сортировка"
                      value={filters.sort || 'period'}
                      onChange={(e) => filter({ sort: e.target.value })}
                    >
                      <option value="period">По периоду</option>
                      <option value="start">По началу работ</option>
                      <option value="balance">По остатку</option>
                      <option value="deal">По номеру</option>
                    </select>
                  </span>
                  <form
                    className="tools"
                    onSubmit={(e) => {
                      e.preventDefault();
                      filter({ search: String(new FormData(e.currentTarget).get('q')).trim() });
                    }}
                  >
                    <input
                      type="search"
                      name="q"
                      aria-label="Поиск сделок"
                      placeholder="№ сделки"
                      maxLength={150}
                      onChange={(e) => {
                        if (!e.target.value) filter({ search: '' });
                      }}
                    />
                    <button className="clear">Найти</button>
                  </form>
                </div>
              </div>
              {mode === 'deals' ? (
                <div className="matrix dealgrid">
                  <div className="mr mhead">
                    <div>Сделка / PM</div>
                    <div>Статус</div>
                    <div>Бетон</div>
                    <div>Монтаж</div>
                    <div className="cheqs">
                      {slots.map((n) => (
                        <div key={n}>
                          Оплата №{n}
                          {n === '1' && <small> (аванс)</small>}
                        </div>
                      ))}
                    </div>
                    <div className="balanceHead">Баланс сделки</div>
                    <div className="periodHead">{tab === 'other' ? 'Прочие' : metric}</div>
                    <div>Комментарий</div>
                  </div>
                  {visible(rows).map(matrixRow)}
                </div>
              ) : (
                <div className="ledger">
                  <table>
                    <thead>
                      <tr>
                        {[
                          'Сделка',
                          'PM',
                          'Этап',
                          'Бетон',
                          'Монтаж',
                          'Сумма',
                          'Статус',
                          'Способ',
                          'Комментарий',
                        ].map((h) => (
                          <th key={h}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {visible(ledger).map(({ row, p }) => (
                        <tr key={row.lead_id + '-' + p.slot}>
                          <td>
                            <a className="dnum" href={row.url} target="_blank" rel="noreferrer">
                              {row.number}
                            </a>
                          </td>
                          <td>{row.responsible}</td>
                          <td>{paymentLabel(p.slot)}</td>
                          <td>{day(row.concrete)}</td>
                          <td>{day(row.mount)}</td>
                          <td>
                            <b>{p.amount}</b>
                          </td>
                          <td>{labels[p.state]}</td>
                          <td className="matrix">
                            <div className="check">{picker(row, p)}</div>
                          </td>
                          <td>
                            <button
                              className="clear dmemo"
                              onClick={() => setDetail(row)}
                              title={row.comment}
                            >
                              {row.comment || 'Добавить комментарий'}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {!count && (
                <div className="empty">
                  Нет данных по этому отбору.{' '}
                  <button onClick={() => filter({ tab: 'all' })}>Все сделки</button>
                </div>
              )}
              <div className="between tail">
                <div className="tools">
                  <span className="small">
                    {mode === 'deals' ? 'Сделок' : 'Платежей'} · {count}
                  </span>
                  {pages > 1 && (
                    <button className="clear" onClick={() => setFull(!full)}>
                      {full ? 'По ' + size : 'Показать все'}
                    </button>
                  )}
                  {!full && pages > 1 && (
                    <>
                      <button disabled={!current} onClick={() => setPage(current - 1)}>
                        Назад
                      </button>
                      {current + 1} / {pages}
                      <button disabled={current + 1 >= pages} onClick={() => setPage(current + 1)}>
                        Далее
                      </button>
                    </>
                  )}
                </div>
                <div className="balFooter">
                  <span>
                    Сумма <strong>{data.totals.total}</strong>
                  </span>
                  <span className="grossPaid">
                    Оплачено <strong>{data.totals.paid}</strong>
                  </span>
                  <span>
                    Остаток <strong>{data.totals.remaining}</strong>
                  </span>
                  <span className="balSelected">
                    {metric} <strong>{data.totals.selected}</strong>
                  </span>
                </div>
              </div>
            </section>
            <p className="small">
              Рамкой выделены чеки, вошедшие в выбранную сумму. Номер открывает amoCRM, комментарий —
              карточку сделки. Без сумм в amoCRM · {data.missing}.
            </p>
          </>
        )}
      </div>
      <dialog
        aria-label="Подробности расписания"
        ref={dialog}
        data-editing={modal || undefined}
        onCancel={(e) => {
          e.preventDefault();
          if (!saving) close();
        }}
      >
        <div className="between">
          <h2>{detail ? 'Сделка ' + detail.number : custom ? 'Период работ' : 'Как считаем'}</h2>
          <button onClick={close} disabled={saving}>
            Закрыть
          </button>
        </div>
        {modal && alert}
        {custom && card && (
          <form
            className="blk"
            onSubmit={(e) => {
              e.preventDefault();
              const fields = new FormData(e.currentTarget);
              const start = String(fields.get('start')),
                end = String(fields.get('end'));
              if (start > end) {
                setError(new Error('Проверьте даты'));
                return;
              }
              filter({ start, end, period: '2', tab: 'open' });
              close();
            }}
          >
            <div className="grid">
              <label>
                Начало
                <input type="date" name="start" defaultValue={card.start} required />
              </label>
              <label>
                Конец включительно
                <input type="date" name="end" defaultValue={card.end} required />
              </label>
            </div>
            <div className="tools">
              <button className="primary">Применить</button>
              <button
                type="button"
                onClick={() => {
                  filter({ period: '2', tab: 'open', start: '', end: '' });
                  close();
                }}
              >
                Текущий месяц
              </button>
            </div>
          </form>
        )}
        {explain && (
          <div className="blk">
            <p>
              Неделя идёт с понедельника по воскресенье по Флориде. Если в amoCRM нет даты окончания
              проекта, берём окончание бетона для работ только по бетону или расчётную дату окончания из
              Ганта. Если она неизвестна, используем первую дату работ. В колонке «Монтаж» показана
              фактическая дата, пока её нет — плановая.
            </p>
            <p>
              «Ожидаем оплату» включает только этот статус в amoCRM. Остальные открытые чеки показаны
              отдельно. Даты денежных переводов неизвестны.
            </p>
            <p>
              В основном списке видны сделки с остатком по любому из пяти чеков. Нули и отрицательные
              суммы не учитываются. В разделе «На сверку» видны сделки без сумм, с отрицательными
              значениями, неизвестным статусом или расхождением с бюджетом amoCRM.
            </p>
            <p>
              Фильтр PM и архив меняют весь экран. Поиск ограничивает только таблицу. Показатели за все
              даты не зависят от выбранной недели.
            </p>
          </div>
        )}
        {detail && (
          <form
            className="blk"
            key={detail.lead_id}
            onSubmit={(e) => {
              e.preventDefault();
              save(
                detail,
                'comment',
                detail.comment,
                String(new FormData(e.currentTarget).get('comment')).trim(),
              );
            }}
          >
            <div className="between">
              <span>{detail.responsible}</span>
              <a href={detail.url} target="_blank" rel="noreferrer">
                Открыть amoCRM ↗
              </a>
            </div>
            <span>
              Бетон · {detail.concrete || '—'}　Монтаж · {detail.mount || '—'}　Окончание ·{' '}
              {detail.end || '—'}
            </span>
            <div className={detail.mismatch ? 'gold' : ''}>
              Бюджет amoCRM · {detail.budget || '—'}　По графику · {detail.total}
            </div>
            {!!detail.negative_slots.length && (
              <p className="gold">
                Проверьте отрицательные суммы в amoCRM по чекам №{detail.negative_slots.join(', №')}.
                Они исключены из расчёта.
              </p>
            )}
            {detail.payments.map((p) => (
              <div key={p.slot} className="between line">
                <b>{paymentLabel(p.slot)}</b>
                <span>
                  {p.method || 'Уточнить'} · {labels[p.state]}
                </span>
                <b>{p.amount}</b>
              </div>
            ))}
            <div className="between">
              <b>Оплачено {detail.paid}</b>
              <b>Остаток {detail.remaining}</b>
            </div>
            <label>
              Комментарий
              <textarea name="comment" defaultValue={detail.comment} rows={4} maxLength={4000} />
            </label>
            <button className="primary" disabled={saving}>
              Сохранить комментарий
            </button>
          </form>
        )}
      </dialog>
    </main>
  );
}
