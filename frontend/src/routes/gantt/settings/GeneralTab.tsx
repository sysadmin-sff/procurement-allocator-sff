import { useState } from 'react';
import { ganttSettingsApi, type GanttSettings } from '../../../api/gantt';
import { ErrorBanner } from '../../../components/ErrorBanner';
import styles from './Settings.module.css';

/* General settings. The «нет бетона» list is read by the sync when it next
   applies a deal, so a change shows on the gantt only after that. */
export function GeneralTab({ settings }: { settings: GanttSettings }) {
  const [overlaps, setOverlaps] = useState(settings.general.show_overlaps);
  const [text, setText] = useState(settings.general.no_concrete_values.join('\n'));
  const [month, setMonth] = useState(settings.general.track_from.slice(0, 7));
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);

  async function save(patch: Parameters<typeof ganttSettingsApi.patchGeneral>[0]) {
    setError(null);
    setNotice(null);
    try {
      const result = await ganttSettingsApi.patchGeneral(patch);
      setOverlaps(result.show_overlaps);
      setText(result.no_concrete_values.join('\n'));
      setMonth(result.track_from.slice(0, 7));
      setNotice(
        result.applies_after_sync
          ? 'Сохранено. Список «нет бетона» применится к сделке со следующей синхронизации.'
          : 'Сохранено.',
      );
    } catch (caught) {
      setError(caught);
    }
  }

  return (
    <div className={styles.stack}>
      {error != null && <ErrorBanner error={error} />}
      <label className={styles.fieldColumn}>
        Начало учёта
        <input
          type="month"
          className={styles.input}
          value={month}
          onChange={(event) => {
            const value = event.target.value;
            setMonth(value);
            if (/^\d{4}-\d{2}$/.test(value)) void save({ track_from: `${value}-01` });
          }}
        />
      </label>
      <p className={styles.hint}>
        Работы, закончившиеся раньше этого месяца, не показываются на Ганте и не попадают в
        «Проблемы». Листать Гант раньше этого месяца нельзя.
      </p>
      <label className={styles.toggle}>
        <input
          type="checkbox"
          checked={overlaps}
          onChange={(event) => {
            setOverlaps(event.target.checked);
            void save({ show_overlaps: event.target.checked });
          }}
        />
        Показывать наложения работ одной бригады (обводка)
      </label>
      <label className={styles.fieldColumn}>
        Значения «нет бетона» — по одному в строке
        <textarea
          className={styles.textarea}
          rows={5}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
      </label>
      <p className={styles.hint}>
        Если «Бетон — Партнёр» сделки равен одному из этих значений, бетонная работа на Ганте не
        появляется.
      </p>
      <div>
        <button
          type="button"
          className={styles.primaryButton}
          onClick={() =>
            void save({
              no_concrete_values: text
                .split('\n')
                .map((line) => line.trim())
                .filter(Boolean),
            })
          }
        >
          Сохранить
        </button>
      </div>
      {notice && (
        <p className={styles.hint} role="status">
          {notice}
        </p>
      )}
    </div>
  );
}
