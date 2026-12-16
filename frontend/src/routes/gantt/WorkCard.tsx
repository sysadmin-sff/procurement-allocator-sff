import { useEffect, useState } from 'react';
import { ganttApi, type GanttWorkCard } from '../../api/gantt';
import { ErrorBanner } from '../../components/ErrorBanner';
import { flagLabel, formatDay } from './format';
import styles from './Gantt.module.css';

type CardState =
  | { status: 'loading' }
  | { status: 'ready'; card: GanttWorkCard }
  | { status: 'error'; error: unknown };

interface WorkCardProps {
  workId: string;
  label: string;
  onClose: () => void;
}

/** Side card of one work (design §8.2): what amo says about it, and the link there. */
export function WorkCard({ workId, label, onClose }: WorkCardProps) {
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
  }, [workId]);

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
      {state.status === 'ready' && <CardBody card={state.card} />}
    </aside>
  );
}

function CardBody({ card }: { card: GanttWorkCard }) {
  const facts: [string, string | null][] = [
    ['Сделка', card.deal_name],
    ['Этап', card.stage],
    ['Бригада', card.crew_name ?? 'ПЛАН (не назначена)'],
    [
      'Даты',
      card.start && card.finish
        ? `${formatDay(card.start)} – ${formatDay(card.finish)} (${card.days} дн.)`
        : null,
    ],
    ['Регион', card.region],
    ['Материалы', card.materials_status],
    ['Комментарий', card.comment],
  ];
  return (
    <>
      <span className={styles.statusPill} style={{ background: card.bg, color: card.fg }}>
        {card.status ?? card.group_name}
      </span>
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
