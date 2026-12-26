import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../../api/client';
import { ganttApi, type CommentChanges, type DealComments, type GanttWorkKind } from '../../api/gantt';
import { useCurrentUser } from '../../auth/AuthContext';
import { canEditGantt } from './access';
import { Button } from '../../components/Button';
import styles from './Gantt.module.css';

const dealFields = [
  ['permit', 'Комментарий (Permit)'],
  ['mount', 'Комментарий (монтаж)'],
  ['concrete', 'Комментарий (бетон)'],
] as const;

interface Props {
  workId: string;
  kind: GanttWorkKind;
  syncedComment: string | null;
  onSaved: () => void;
  onDraft?: (dirty: boolean) => void;
}

export function DealCommentsEditor({ workId, kind, syncedComment, onDraft, onSaved }: Props) {
  const workLabel = kind.startsWith('shift_') ? 'Комментарий к переносу' : 'Комментарий допработы';
  const readOnly = !canEditGantt(useCurrentUser().role);
  const mounted = useRef(false);
  const [original, setOriginal] = useState<DealComments>();
  const [draft, setDraft] = useState<DealComments>();
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);

  const fields: readonly (readonly [keyof DealComments, string])[] = draft?.work === undefined
    ? dealFields : [['work', workLabel], ...dealFields];
  const previousComment = useRef(syncedComment);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  useEffect(() => {
    let cancelled = false;
    ganttApi.comments(workId).then((data) => {
      if (cancelled) return;
      setOriginal(data);
      setDraft(data);
      setBusy(false);
      onDraft?.(false);
    }, () => {
      if (cancelled) return;
      setError('Не удалось загрузить комментарии из amoCRM.');
      setBusy(false);
    });
    return () => { cancelled = true; };
  }, [workId, attempt, onDraft]);

  const changes: CommentChanges = {};
  if (original && draft) {
    for (const [key] of fields) {
      if (original[key] !== draft[key]) {
        changes[key] = { before: original[key] ?? '', after: draft[key] ?? '' };
      }
    }
  }
  const dirty = Object.keys(changes).length > 0;

  useEffect(() => {
    if (syncedComment === previousComment.current || busy || dirty) return;
    previousComment.current = syncedComment;
    if (draft?.work !== undefined && draft.work !== (syncedComment ?? '')) {
      setBusy(true);
      setError('');
      setSaved(false);
      setAttempt((n) => n + 1);
    }
  }, [syncedComment, busy, dirty, draft]);

  function refresh() {
    if (dirty && !window.confirm('Заменить черновик комментариями из amoCRM?')) return;
    setBusy(true);
    setSaved(false);
    setError('');
    setAttempt((n) => n + 1);
  }

  async function save() {
    if (!dirty || busy) return;
    setBusy(true);
    setError('');
    try {
      const result = await ganttApi.saveComments(workId, changes);
      if (!mounted.current) return;
      setOriginal(result);
      setDraft(result);
      onDraft?.(false);
      setSaved(true);
      if (changes.work) onSaved();
    } catch (e) {
      setError(e instanceof ApiError && typeof e.detail === 'string'
        ? e.detail : 'Не удалось подтвердить сохранение. Проверьте сделку в amoCRM.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className={styles.comments} aria-label="Комментарии сделки">
      <div>
        <strong>Комментарии сделки</strong>
        <Button variant="ghost" disabled={busy} onClick={refresh} title="Обновить комментарии сделки и работы">Подтянуть из amoCRM</Button>
      </div>
      {busy && !draft && <span role="status">Загрузка из amoCRM…</span>}
      {!busy && draft?.work === undefined && syncedComment && (
        <label>{workLabel} (из графика)<input readOnly value={syncedComment} /></label>
      )}
      {draft && original && fields.map(([key, label]) => {
        const props = {
          readOnly, value: draft[key], disabled: busy, placeholder: 'Нет комментария',
          onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
            const next = { ...draft, [key]: event.target.value };
            setDraft(next);
            onDraft?.(fields.some(([name]) => next[name] !== original[name]));
            setSaved(false);
          },
        };
        return (
          <label key={key}>
            {label}
            {key === 'work' ? <input type="text" maxLength={255} {...props} />
              : key === 'permit' ? <input type="text" {...props} /> : <textarea rows={3} {...props} />}
          </label>
        );
      })}
      {error && <span role="alert">{error}</span>}
      {saved && <span role="status">Комментарии сохранены в amoCRM</span>}
      {!readOnly && dirty && <Button variant="primary" disabled={busy} onClick={save}>
        {busy ? 'Сохранение…' : 'Сохранить комментарии в amoCRM'}
      </Button>}
    </section>
  );
}
