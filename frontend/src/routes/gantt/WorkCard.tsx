import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useCurrentUser } from '../../auth/AuthContext';
import { ExtraWork } from './ExtraWork';
import { canEditGantt, canViewGanttHistory } from './access';
import { ganttApi, type GanttBar, type GanttWorkCard } from '../../api/gantt';
import { DealCommentsEditor } from './DealCommentsEditor';
import { ChangeDialog, type Change } from './ChangeDialog';
import { Button } from '../../components/Button';
import { shiftDate } from './useGanttUrlState';
import { ErrorBanner } from '../../components/ErrorBanner';
import { flagLabel, formatDay } from './format';
import styles from './Gantt.module.css';

type CardState =
  | { status: 'loading' }
  | { status: 'ready'; card: GanttWorkCard }
  | { status: 'error'; error: unknown };

interface WorkCardProps {
  bar: GanttBar;
  workId: string;
  label: string;
  onClose: () => void;
  revision?: string | null;
  onDraft?: (dirty: boolean) => void;
  resizeVersion?: string;
  reload: () => void;
}

/** Side card of one work (design §8.2): what amo says about it, and the link there. */
export function WorkCard({ bar, workId, label, onClose, resizeVersion, reload, revision, onDraft }: WorkCardProps) {
  const { role } = useCurrentUser();
  const canReadHistory = canViewGanttHistory(role);
  const [refresh, setRefresh] = useState(0);
  const [notice, setNotice] = useState('');
  const [state, setState] = useState<CardState>({ status: 'loading' });

  useEffect(() => {
    let cancelled = false;
    setState({ status: 'loading' });
    Promise.resolve()
      .then(() => ganttApi.work(workId))
      .then(
        (card) => {
          if (!cancelled) setState({ status: 'ready', card });
        },
        (error: unknown) => {
          if (!cancelled) setState({ status: 'error', error });
        },
      );
    return () => {
      cancelled = true;
    };
  }, [workId, revision, refresh]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') onClose();
    }
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  return (
    <aside className={styles.card} aria-label={`Работа ${label}`}>
      <div className={styles.cardHeader}>
        <h2 className={styles.cardTitle}>{label}</h2>
        <button type="button" className={styles.closeButton} aria-label="Закрыть" onClick={onClose}>
          ×
        </button>
      </div>
      {state.status === 'loading' && <div className={styles.synced}>Загрузка…</div>}
      {state.status === 'error' && <ErrorBanner error={state.error} />}
      {state.status === 'ready' && resizeVersion && state.card.days && state.card.start && (
        <DurationEditor url={state.card.deal_url} crew={state.card.crew_name ?? 'ПЛАН'} days={state.card.days} start={state.card.start} label={label}
          workId={workId} version={resizeVersion} reload={reload} onClose={onClose} />
      )}
      {state.status === 'ready' && <CardBody card={state.card} />}
      {notice && <div role="status">{notice}</div>}
      {state.status === 'ready' && canEditGantt(role) && state.card.version &&
        state.card.extra_options && ['mount', 'concrete'].includes(state.card.kind) && (
          <ExtraWork card={state.card} options={state.card.extra_options} version={state.card.version}
            onUpdate={(message) => {
              setNotice(message);
              setRefresh((value) => value + 1);
              reload();
            }} />
        )}
      {canReadHistory && state.status === 'ready' && (
        <Link className={styles.toolButton} to={`/gantt/history?lead_id=${state.card.lead_id}&work_id=${workId}&period=month`}>
          История изменений
        </Link>
      )}
      <DealCommentsEditor workId={workId} onDraft={onDraft} onSaved={reload}
        kind={bar.kind} syncedComment={bar.comment} />
    </aside>
  );
}

function DurationEditor({ url, crew, days, start, version, workId, label, reload, onClose }: Pick<WorkCardProps, 'workId' | 'label' | 'reload' | 'onClose'> & {
  url: string; crew: string; days: number; start: string; version: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState(String(days));
  const [change, setChange] = useState<Change>();
  const saving = !!change;
  const n = Number(value);
  const valid = Number.isSafeInteger(n) && n >= 1 &&
    n <= 1 + (Date.parse('9999-12-31') - Date.parse(start)) / 86400000;
  const finish = valid ? formatDay(shiftDate(start, 0, n - 1)) : '';
  function step(direction: number) {
    if (!input.current) return;
    if (direction < 0) input.current.stepDown();
    else input.current.stepUp();
    setValue(input.current.value);
  }
  function save() {
    if (!valid || n === days || saving) return;
    setChange({
      workId, label, version, url,
      before: { start, finish: shiftDate(start, 0, days - 1), crew },
      after: { start, finish: shiftDate(start, 0, n - 1), crew },
      patch: { days: n },
    });
  }
  return (
    <div className={styles.duration}>
      <label htmlFor="work-days">Длительность, дней</label>
      <div>
        <button type="button" disabled={saving || n <= 1} aria-label="Уменьшить на день"
          onClick={() => step(-1)}>−</button>
        <input ref={input} id="work-days" type="number" min="1" step="1" value={value}
          disabled={saving} onChange={(e) => setValue(e.target.value)} />
        <button type="button" disabled={saving} aria-label="Увеличить на день"
          onClick={() => step(1)}>+</button>
        <span>{valid ? 'До ' + finish : 'Введите целое число от 1'}</span>
      </div>
      {n !== days && <Button type="button" variant="primary" onClick={save} disabled={!valid || saving}>
        Сохранить в amoCRM
      </Button>}
      {change && <ChangeDialog
        change={change}
        onDismiss={(refresh) => {
          setChange(undefined);
          if (refresh) { onClose(); reload(); }
        }}
        onSaved={() => { onClose(); reload(); }}
      />}
    </div>
  );
}

function StatusRow({ name, status }: { name: string; status: GanttWorkCard['mount_status'] }) {
  return (
    <>
      <dt>{name}</dt>
      <dd>
        <span className={styles.statusPill} style={{ background: status.bg, color: status.fg }}>
          {status.label || 'Не указан'}
        </span>
      </dd>
    </>
  );
}

function CardBody({ card }: { card: GanttWorkCard }) {
  const facts: [string, string | null][] = [
    ['Сделка', card.deal_name],
    ['Этап', card.stage],
    ['Ответственный', card.responsible_name],
    ['Бригада', card.crew_name ?? 'ПЛАН (не назначена)'],
    [
      'Даты',
      card.start && card.finish
        ? `${formatDay(card.start)} – ${formatDay(card.finish)} (${card.days} дн.)`
        : null,
    ],
    ['Регион', card.region],
    ['Материалы', card.materials_status],
  ];
  return (
    <>
      <dl className={styles.facts}>
        <StatusRow name="Статус монтажа" status={card.mount_status} />
        <StatusRow name="Статус бетона" status={card.concrete_status} />
        {card.kind !== 'mount' && card.kind !== 'concrete' && (
          <StatusRow name="Вид работы" status={{ label: card.status ?? card.group_name, bg: card.bg, fg: card.fg }} />
        )}
      </dl>
      <dl className={styles.facts}>
        {facts
          .filter((fact): fact is [string, string] => fact[1] != null && fact[1] !== '')
          .map(([name, value]) => (
            <div key={name} style={{ display: 'contents' }}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
      </dl>
      {card.flags.length > 0 && (
        <div className={styles.flag}>
          Проблема: {card.flags.map((flag) => flagLabel(flag)).join(', ')}
        </div>
      )}
      <a className={styles.amoLink} href={card.deal_url} target="_blank" rel="noopener">
        Открыть в amoCRM ↗
      </a>
    </>
  );
}
