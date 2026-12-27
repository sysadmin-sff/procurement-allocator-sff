import { useState } from 'react';
import { Navigate } from 'react-router-dom';
import { http } from '../../api/client';
import { useCurrentUser } from '../../auth/AuthContext';
import { ErrorBanner } from '../../components/ErrorBanner';
import { useLiveRefresh } from '../../hooks/useLiveRefresh';
import { useMeasurementsRequest } from '../measurements/useMeasurementsRequest';
import { canAccessPayments } from './access';
import g from './Gantt.module.css';
import s from './Payments.module.css';

const path = '/gantt/payments';
const slots = [1, 2, 3] as const;
type Field = 'comment' | 'method1' | 'method2' | 'method3';
const labels = {
  paid: 'Оплачено', waiting: 'Ожидаем оплату', unpaid: 'Не оплачено',
  unset: 'Не оплачено', unknown: 'Проверить статус',
};
interface Deal {
  archived: boolean;
  fully_paid: boolean;
  responsible_id: number;
  responsible: string;
  statuses: Partial<Record<number, keyof typeof labels>>;
  lead_id: number;
  number: string;
  name: string | null;
  url: string;
  concrete: string | null;
  mount: string | null;
  end: string | null;
  amounts: Record<number, string> | null;
  notes: Partial<Record<Field, string>>;
}

function day(value: string | null) {
  return value ? value.split('-').reverse().join('.') : '—';
}

export function PaymentsPage() {
  const { role } = useCurrentUser();
  return canAccessPayments(role) ? <Schedule /> : <Navigate to="/gantt" replace />;
}

function Schedule() {
  const request = useMeasurementsRequest(path, () => http.get<Deal[]>(path));
  useLiveRefresh('gantt', request.reload);
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(50);
  const [edit, setEdit] = useState<{ id: number; field: Field; value: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [showArchive, setShowArchive] = useState(false);
  const [showPaid, setShowPaid] = useState(false);
  const [owner, setOwner] = useState('');
  const [status, setStatus] = useState('');
  const owners = [...new Map(request.data?.map(row => [row.responsible_id, row.responsible]))]
    .sort((a, b) => a[1].localeCompare(b[1], 'ru'));
  const search = query.trim().toLowerCase();
  const rows = (request.data ?? []).filter(row =>
    (showArchive || !row.archived) && (showPaid || !row.fully_paid) &&
    (!owner || String(row.responsible_id) === owner) &&
    (!status || Object.values(row.statuses).some(value =>
      value === status || (status === 'unpaid' && value === 'unset'))) &&
    [row.number, row.name, row.notes.comment].some(text => text?.toLowerCase().includes(search)));

  function cancel() {
    setEdit(null);
    setError(null);
  }

  function cell(row: Deal, field: Field) {
    const before = row.notes[field] ?? '';
    const comment = field === 'comment';
    const label = (comment ? 'Статус' : 'Способ оплаты ' + field.slice(-1)) + ' · ' + row.number;
    if (edit?.id !== row.lead_id || edit.field !== field) {
      return <button className={s.cell} disabled={!!edit || request.status !== 'ready'}
        aria-label={label} onClick={() => setEdit({ id: row.lead_id, field, value: before })}>
        {before || <span>{comment ? '+ Комментарий' : '+ Способ'}</span>}
      </button>;
    }
    const input = {
      'aria-label': label, autoFocus: true, disabled: saving, value: edit.value,
      onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
        setEdit({ ...edit, value: e.target.value }),
    };
    return <form data-editing className={s.form} onKeyDown={e => {
      if (e.key === 'Escape' && !saving) cancel();
    }} onSubmit={async e => {
      e.preventDefault();
      if (saving) return;
      const after = edit.value.trim();
      if (before === after) return cancel();
      setSaving(true);
      try {
        await http.patch<void>(path + '/' + row.lead_id, { field, before, after });
        cancel();
        request.reload();
      } catch (err) {
        setError(err);
      } finally {
        setSaving(false);
      }
    }}>
      {comment ? <textarea {...input} rows={4} maxLength={4000} /> :
        <input {...input} list="payment-methods" maxLength={80} />}
      <div>
        <button disabled={saving}>{saving ? 'Сохраняю…' : 'Сохранить'}</button>
        <button type="button" disabled={saving} onClick={cancel}>Отмена</button>
      </div>
      <ErrorBanner error={error} conflictMessage="Поле уже изменили. Скопируйте текст, отмените правку и обновите таблицу." />
    </form>;
  }

  return <main className={g.page}>
    <section className={g.toolbar}>
      <div className={g.toolbarLine}>
        <h1 className={g.title}>Расписание оплат</h1>
        {request.data && <span className={g.titleMeta}>Сделок · {rows.length}</span>}
        <div className={g.spacer} />
        <select className={s.filter} disabled={!!edit} aria-label="Ответственный" value={owner}
          onChange={e => { setOwner(e.target.value); setLimit(50); }}>
          <option value="">Все ответственные</option>
          {owners.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
        <select className={s.filter} disabled={!!edit} aria-label="Статус оплаты" value={status}
          onChange={e => { setStatus(e.target.value); setLimit(50); }}>
          <option value="">Все статусы оплат</option>
          <option value="waiting">Ожидаем оплату</option>
          <option value="unpaid">Не оплачено</option>
          <option value="unset">Без статуса в CRM</option>
          <option value="paid">Есть оплаченный чек</option>
        </select>
        <input type="search" className={s.search} aria-label="Поиск сделок"
          placeholder="Сделка или комментарий" value={query} disabled={!!edit}
          onChange={e => { setQuery(e.target.value); setLimit(50); }} />
        <button className={g.toolButton} disabled={!!edit || request.status === 'loading'}
          onClick={request.reload}>Обновить</button>
      </div>
      <div className={g.toolbarLine}>
        <button className={s.toggle} aria-pressed={showArchive} disabled={!!edit}
          onClick={() => { setShowArchive(!showArchive); setLimit(50); }}>
          {showArchive ? 'Скрыть сделки до 2026 года' : 'Показать сделки до 2026 года'}
        </button>
        <button className={s.toggle} aria-pressed={showPaid} disabled={!!edit}
          onClick={() => { setShowPaid(!showPaid); setLimit(50); }}>
          {showPaid ? 'Скрыть полностью оплаченные' : 'Показать полностью оплаченные'}
        </button>
        <span className={s.hint}>Сначала ожидаемые оплаты, затем неоплаченные. Суммы и статусы из amoCRM.</span>
      </div>
    </section>
    <datalist id="payment-methods">
      {['Stripe', 'ACH', 'Wire', 'Чек', 'Кредитная карта', 'Наличные', 'Финансирование'].map(m =>
        <option key={m} value={m} />)}
    </datalist>
    <ErrorBanner error={request.error} />
    {request.status === 'loading' && !request.data && <p>Загружаем расписание…</p>}
    {request.status === 'ready' && !rows.length && <p>
      {request.data.length ? 'Сделки не найдены.' : 'Здесь появятся сделки с датой бетона или монтажа.'}
    </p>}
    {!!rows.length && <div className={s.scroll}>
      <table className={s.table} aria-label="Расписание оплат">
        <thead><tr>
          <th>Сделка</th><th>Бетон</th><th title="Фактическая дата или план">Монтаж</th>
          <th title="Последний день основных работ по графику">Окончание</th>
          <th className={s.comment}>Комментарий</th>
          {slots.map(n => <th key={n}>Оплата {n}</th>)}
        </tr></thead>
        <tbody>{rows.slice(0, limit).map(row => <tr key={row.lead_id}>
          <td><a href={row.url} target="_blank" rel="noreferrer" title={row.name ?? ''}>{row.number}</a><span className={s.owner}>{row.responsible}</span></td>
          <td>{day(row.concrete)}</td><td>{day(row.mount)}</td><td>{day(row.end)}</td>
          <td>{cell(row, 'comment')}</td>
          {slots.map(n => <td key={n} className={s.payment} data-state={row.statuses[n]}>
            <strong>{row.amounts === null ? 'Ждём amoCRM' : row.amounts[n] ? '$' + row.amounts[n] : '—'}</strong>
            {row.statuses[n] && <span className={s.state}>
              {labels[row.statuses[n]]}{row.statuses[n] === 'unset' && <small>Без статуса в CRM</small>}
            </span>}
            {cell(row, `method${n}`)}
          </td>)}
        </tr>)}</tbody>
      </table>
      {rows.length > limit && <button className={g.toolButton} onClick={() => setLimit(limit + 50)}>Показать ещё</button>}
    </div>}
  </main>;
}
