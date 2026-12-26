import { useId, useRef, useState } from 'react';
import { ApiError, http } from '../../api/client';
import type { ExtraOption, GanttWorkCard } from '../../api/gantt';
import { Button } from '../../components/Button';
import styles from './ChangeDialog.module.css';

const names = {
  dop_mount: 'Монтаж', dop_concrete: 'Бетон',
  shift_mount: 'Монтаж', shift_concrete: 'Бетон',
};
const ordinaryKinds = ['dop_mount', 'dop_concrete'] as const;
const shiftKinds = ['shift_mount', 'shift_concrete'] as const;

interface Props {
  card: GanttWorkCard;
  options: ExtraOption[];
  version: string;
  onUpdate: (notice: string) => void;
}

export function ExtraWork(props: Props) {
  return <>
    <CreateDialog {...props} shift={false} />
    <CreateDialog {...props} shift />
  </>;
}

function CreateDialog({ card, options, version, onUpdate, shift }: Props & { shift: boolean }) {
  const title = useId();
  const kinds: readonly ExtraOption['extra'][] = shift ? shiftKinds : ordinaryKinds;
  const dialog = useRef<HTMLDialogElement>(null);
  const [selected, setSelected] = useState<ExtraOption['extra']>();
  const available = options.filter((o) => kinds.includes(o.extra) && o.slot !== null);
  const option = available.find((o) => o.extra === selected) ?? available[0];
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  if (!options.some((o) => kinds.includes(o.extra))) return null;
  if (!option) return <span>{shift ? 'Все места для переносов заняты.' : 'Все места для допработ заняты.'}</span>;

  const path = '/gantt/works/' + card.work_id;
  async function submit(data: FormData) {
    if (pending || error) return;
    setPending(true);
    try {
      await http.post(path + '/move', {
        version, extra: option.extra, slot: option.slot,
        ...(shift && data.get('comment') ? { comment: data.get('comment') } : {}),
        start: data.get('start'), days: Number(data.get('days')), crew_id: data.get('crew') || null,
      });
      dialog.current?.close();
      onUpdate((shift ? 'Работа по переносу создана · ' : 'Допработа создана · ') + names[option.extra] + ' №' + option.slot + ' · ' + data.get('start'));
    } catch (e) {
      setError(e instanceof ApiError && typeof e.detail === 'string'
        ? e.detail : 'Нет подтверждения записи. Проверьте сделку перед повтором.');
      setPending(false);
    }
  }

  async function refresh() {
    setPending(true);
    try {
      await http.post(path + '/refresh', {});
      dialog.current?.close();
      onUpdate('Данные сделки обновлены');
    } catch {
      setError('Не удалось обновить сделку. Проверьте данные в amoCRM.');
      setPending(false);
    }
  }

  return (
    <>
      <Button type="button" onClick={() => dialog.current?.showModal()}>{shift ? 'Создать работу по переносу' : 'Создать доп. работу'}</Button>
      <dialog ref={dialog} className={styles.dialog} aria-labelledby={title} data-editing="true"
        onKeyDown={(e) => e.stopPropagation()} onCancel={(e) => { if (pending) e.preventDefault(); }}>
        <form className={styles.body} onSubmit={(e) => {
          e.preventDefault();
          void submit(new FormData(e.currentTarget));
        }}>
          <header><div><h2 id={title}>{shift ? 'Новая работа по переносу' : 'Новая допработа'}</h2><span>{card.label}</span></div></header>
          <fieldset className={styles.extraFields} disabled={pending || !!error}>
            <label>Вид работы
              <select value={option.extra} onChange={(e) => setSelected(available.find((o) => o.extra === e.target.value)?.extra)}>
                {kinds.map((kind) => {
                  const item = options.find((o) => o.extra === kind);
                  const reason = item ? 'мест нет' : 'нет основной работы';
                  return <option value={kind} key={kind} disabled={!item?.slot}>
                    {names[kind]}{item?.slot ? ' №' + item.slot : ' · ' + reason}
                  </option>;
                })}
              </select>
            </label>
            <label>Начало<input type="date" name="start" required max="9999-12-31" /></label>
            <label>Дней<input type="number" name="days" min="1" step="1" required defaultValue="1" /></label>
            {shift ? (
              <label>Комментарий к переносу<input type="text" name="comment" maxLength={255} /></label>
            ) : <label>Бригада
              <select key={option.extra} name="crew" defaultValue="">
                <option value="">ПЛАН · без бригады</option>
                {Object.entries(option.crews).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
              </select>
            </label>}
          </fieldset>
          {shift && <p>Бригада берётся из основной работы. Если она не назначена, перенос попадёт в ПЛАН.</p>}
          {error && <div role="alert" className={styles.error}>{error}{' '}
            <a href={card.deal_url} target="_blank" rel="noreferrer">Открыть в amoCRM</a>
          </div>}
          <footer>
            <button type="button" disabled={pending} onClick={() => dialog.current?.close()}>Отмена</button>
            {error
              ? <Button type="button" disabled={pending} onClick={refresh}>Обновить сделку</Button>
              : <Button type="submit" variant="primary" disabled={pending}>Создать в amoCRM</Button>}
          </footer>
        </form>
      </dialog>
    </>
  );
}
