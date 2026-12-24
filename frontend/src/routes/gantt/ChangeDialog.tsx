import { useEffect, useId, useRef, useState } from 'react';
import { ApiError, http } from '../../api/client';
import { Button } from '../../components/Button';
import { formatDay } from './format';
import styles from './ChangeDialog.module.css';

export interface Change {
  workId: string;
  label: string;
  url: string;
  version: string;
  before: { start: string; finish: string; crew: string };
  after: { start: string; finish: string; crew: string };
  patch: { crew_id: string; start: string } | { finish: string } | { days: number };
}

function Summary({ title, value }: { title: string; value: Change['before'] }) {
  const calendarDays = 1 + (Date.parse(value.finish) - Date.parse(value.start)) / 86400000;
  return (
    <div className={styles.summary}>
      <span>{title}</span>
      <div>
        <strong>{formatDay(value.start)} – {formatDay(value.finish)}</strong>
        <div>{calendarDays} дн. · {value.crew}</div>
      </div>
    </div>
  );
}

export function ChangeDialog({ change, onDismiss, onSaved }: {
  change: Change;
  onDismiss: (refresh: boolean) => void;
  onSaved: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const title = useId();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const moving = 'crew_id' in change.patch;

  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    cancel.current?.focus();
    return () => dialog.close();
  }, []);

  function dismiss() {
    if (!pending) onDismiss(false);
  }

  async function refresh() {
    if (pending) return;
    setPending(true);
    try {
      await http.post('/gantt/works/' + change.workId + '/refresh', {});
      onDismiss(true);
    } catch (e) {
      setError(e instanceof ApiError && typeof e.detail === 'string'
        ? e.detail : 'Не удалось загрузить сделку из amoCRM. Попробуйте ещё раз.');
      setPending(false);
    }
  }

  async function save() {
    if (pending || error) return;
    setPending(true);
    try {
      await http.post('/gantt/works/' + change.workId + '/move', {
        ...change.patch, version: change.version,
      });
      onSaved();
    } catch (e) {
      setError(e instanceof ApiError && typeof e.detail === 'string'
        ? e.detail : 'Нет подтверждения записи. Проверьте сделку в amoCRM перед повтором.');
      setPending(false);
    }
  }

  return (
    <dialog
      ref={ref}
      className={styles.dialog}
      aria-labelledby={title}
      data-editing="true"
      onCancel={(e) => { e.preventDefault(); dismiss(); }}
      onKeyDown={(e) => e.stopPropagation()}
      onClick={(e) => { if (e.target === e.currentTarget) dismiss(); }}
    >
      <div className={styles.body}>
        <header>
          <svg width="36" height="36" viewBox="0 0 36 36" aria-hidden="true">
            <rect width="36" height="36" rx="10" fill="currentColor" opacity=".1" />
            <path d="M9 12h12m-7 6h13m-16 6h7" fill="none" stroke="currentColor"
              strokeWidth="3" strokeLinecap="round" />
          </svg>
          <div>
            <h2 id={title}>{error ? 'Проверьте изменение' : moving ? 'Перенести работу?' : 'Изменить длительность?'}</h2>
            <span>{change.label}</span>
          </div>
        </header>
        <div className={styles.compare}>
          <Summary title="Было" value={change.before} />
          <Summary title={error ? 'Запрос' : 'Станет'} value={change.after} />
        </div>
        {error ? (
          <div role="alert" className={styles.error}>
            {error} <a href={change.url} target="_blank" rel="noopener">Открыть сделку ↗</a>
          </div>
        ) : <p>После подтверждения данные обновятся в amoCRM.</p>}
        <footer>
          <button type="button" ref={cancel} disabled={pending} onClick={dismiss}>
            {error ? 'Закрыть' : 'Отмена'}
          </button>
          {error && <Button type="button" variant="primary" disabled={pending} onClick={refresh}>
            {pending ? 'Обновляем из amoCRM…' : 'Обновить Гант'}
          </Button>}
          {!error && <Button type="button" variant="primary" disabled={pending} onClick={save}>
            {pending ? 'Сохраняем…' : moving ? 'Перенести' : 'Сохранить'}
          </Button>}
        </footer>
      </div>
    </dialog>
  );
}
