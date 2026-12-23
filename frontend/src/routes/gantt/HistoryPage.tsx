import { Link, Navigate, useSearchParams } from 'react-router-dom';
import { http } from '../../api/client';
import { useCurrentUser } from '../../auth/AuthContext';
import { ErrorBanner } from '../../components/ErrorBanner';
import { useMeasurementsRequest } from '../measurements/useMeasurementsRequest';
import { canEditGantt } from './access';
import g from './Gantt.module.css';
import s from './History.module.css';

interface Delta { work: string; kind: string; label: string; before: string | null; after: string | null }
interface Entry {
  id: string; actor: string; name: string; source: string; lead_id: number | null;
  number: string | null; at: string; state: string; changes: Delta[];
}
const metrics = {
  fields: 'Полей', deals: 'Сделок', earlier: 'Раньше', later: 'Позже', assigned: 'Назначено дат',
  cleared: 'Снято дат', crews: 'Бригады', days: 'Длительность', comments: 'Комментарии',
  saves: 'Сохранений в Ганте', events: 'Событий CRM', settings: 'Настройки',
};
interface Report {
  start: string; end: string; since: string | null; until: string | null; total: number;
  summary: (Record<keyof typeof metrics, number> & {actor: string; name: string})[] | null;
  items: Entry[]; works: string[];
}
const kinds = {date:'Начало', fact:'Факт', days:'Длительность', crew:'Бригада',
  comment:'Комментарий', status:'Статус', settings:'Настройки'};
const stamp = new Intl.DateTimeFormat('ru-RU', {
  timeZone:'America/New_York', dateStyle:'short', timeStyle:'medium',
});
const when = (value: string) => stamp.format(new Date(value));

export function HistoryPage() {
  const {role} = useCurrentUser();
  const [params] = useSearchParams();
  if (!canEditGantt(role) || (role === 'project_manager' && !params.get('lead_id'))) {
    return <Navigate to="/gantt" replace />;
  }
  return <Journal admin={role !== 'project_manager'} />;
}

function Journal({admin}: {admin: boolean}) {
  const [params, setParams] = useSearchParams();
  const key = params.toString();
  const request = useMeasurementsRequest(key, () => http.get<Report>('/gantt/history?' + key));
  const report = request.dataKey === key ? request.data : null;
  const page = Number(params.get('page') || 1);
  const lead = params.get('lead_id');
  const scope = lead ? ' · CRM №' + lead : '';
  function filter(changes: Record<string,string>) {
    const next = new URLSearchParams(params);
    next.delete('page');
    for (const [k,v] of Object.entries(changes)) {
      if (v) next.set(k,v);
      else next.delete(k);
    }
    setParams(next);
  }
  return <main className={g.page}>
    <section className={g.toolbar}>
      <div className={g.toolbarLine}>
        <Link to="/gantt" className={g.toolButton}>← Гант</Link>
        <h1 className={g.title}>История изменений{scope}</h1>
        {params.has('work_id') && <button className={g.toolButton} onClick={() => filter({work_id:''})}>Вся сделка</button>}
        {admin && lead && <Link to="/gantt/history" className={g.toolButton}>Все сделки</Link>}
        <button className={g.toolButton} onClick={request.reload}>Обновить</button>
      </div>
      <div className={s.filters}>
        {Object.entries({today:'Сегодня',week:'7 дней',month:'30 дней'}).map(([period,label]) =>
          <button key={period} aria-pressed={!params.has('start') && !params.has('end') && (params.get('period') || 'today') === period}
            onClick={() => filter({period,start:'',end:''})}>{label}</button>)}
        {params.has('actor') && <button onClick={() => filter({actor:''})}>Все сотрудники ×</button>}
      </div>
      <form key={key} className={s.filters} onSubmit={e => {
        e.preventDefault();
        const fields = Object.fromEntries(new FormData(e.currentTarget)) as Record<string,string>;
        if (!fields.start && !fields.end) fields.period = params.get('period') || 'today';
        filter(fields);
      }}>
        <label>С<input name="start" type="date" defaultValue={params.get('start') || ''}/></label>
        <label>По<input name="end" type="date" defaultValue={params.get('end') || ''}/></label>
        {admin && !lead && <label>Сделка<input name="number" placeholder="Номер или ID" defaultValue={params.get('number') || ''}/></label>}
        <label>Источник<select name="source" defaultValue={params.get('source') || ''}>
          <option value="">Все</option><option value="gantt">Гант</option><option value="amo">amoCRM</option>
        </select></label>
        {!params.has('work_id') && <label>Работа<select name="work" defaultValue={params.get('work') || ''}>
          <option value="">Все</option>
          {params.has('work') && <option>{params.get('work')}</option>}
          {request.data?.works.filter(x=>x!==params.get('work')).map(x => <option key={x}>{x}</option>)}
        </select></label>}
        <label>Изменение<select name="kind" defaultValue={params.get('kind') || ''}>
          <option value="">Все</option>{Object.entries(kinds).filter(([k])=>admin || k!=='settings').map(([k,n])=><option key={k} value={k}>{n}</option>)}
        </select></label>
        <label>Смена бригады<input name="crew" placeholder="Было или стало" defaultValue={params.get('crew') || ''}/></label>
        <button type="submit">Применить</button>
        <button type="button" onClick={() => setParams(lead ? {lead_id:lead,period:'month'} : {})}>Сбросить</button>
      </form>
      {report && <div className={g.synced}>{report.start} — {report.end} · Время Флориды · {report.since && report.until
        ? 'Данные amoCRM с ' + when(report.since) + ' по ' + when(report.until)
        : 'Первый импорт amoCRM ещё не завершён'}</div>}
    </section>
    {request.status === 'loading' && <div role="status">Загрузка истории…</div>}
    {request.status === 'error' && <ErrorBanner error={request.error}/>}
    {report && <>
      {admin && !!report.summary?.length && <section className={g.toolbar}>
        <h2 className={g.cardTitle}>Активность сотрудников</h2>
        <div className={s.scroll}><table className={s.table}>
          <thead><tr><th>Сотрудник</th>{Object.values(metrics).map(x=><th key={x}>{x}</th>)}</tr></thead>
          <tbody>{report.summary.map(row=><tr key={row.actor}>
            <td><button className={s.link} onClick={()=>filter({actor:row.actor})}>{row.name} · {row.actor.startsWith('amo:')?'CRM':'Гант'}</button></td>
            {(Object.keys(metrics) as (keyof typeof metrics)[]).map(k=><td key={k}>{row[k] || '—'}</td>)}
          </tr>)}</tbody>
        </table></div>
        <div className={g.synced}>Учётные записи Ганта и CRM показаны отдельно. Записи на сверке исключены из подсчёта.</div>
      </section>}
      <section className={g.toolbar}>
        <h2 className={g.cardTitle}>Изменения · {report.total}</h2>
        {!report.total ? <p>За этот период по выбранным условиям изменений нет.</p> :
          <div className={s.scroll}><table className={s.table}>
            <thead><tr><th>Когда</th><th>Кто</th><th>Источник</th><th>Сделка</th><th>Что изменилось</th></tr></thead>
            <tbody>{report.items.map(row=><tr key={row.id}>
              <td>{when(row.at)}</td>
              <td><button className={s.link} onClick={()=>filter({actor:row.actor})}>{row.name}</button></td>
              <td>{row.source==='amo'?'amoCRM':'Гант'}{row.state==='pending' && <strong className={s.pending}>Требует сверки</strong>}</td>
              <td>{row.lead_id ? <button className={s.link} onClick={()=>filter({lead_id:String(row.lead_id),work_id:'',number:''})}>№{row.number || row.lead_id}</button> : 'Настройки'}</td>
              <td>{row.changes.map((d,i)=><div className={s.delta} key={i}>
                <span>{d.work} · {d.label}</span>
                {d.kind!=='comment' && <span>{d.before || '—'} → <b>{d.after || '—'}</b></span>}
              </div>)}</td>
            </tr>)}</tbody>
          </table></div>}
        {(page>1 || report.total>50) && <div className={s.filters}>
          <button disabled={page<=1} onClick={()=>filter({page:String(page-1)})}>Назад</button>
          <span>Страница {page}</span>
          <button disabled={page*50>=report.total} onClick={()=>filter({page:String(page+1)})}>Далее</button>
        </div>}
      </section>
    </>}
  </main>;
}
