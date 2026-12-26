import { useContext, type KeyboardEvent } from 'react';
import { Link } from 'react-router-dom';
import type { GanttLegendItem, GanttPeriod, GanttTimeline, GanttWorkType } from '../../api/gantt';
import { AuthContext } from '../../auth/AuthContext';
import { formatSynced } from './format';
import type { GanttViewPatch, GanttViewState } from './useGanttUrlState';
import { stepAnchor } from './useGanttUrlState';
import styles from './Gantt.module.css';

const PERIODS: { value: GanttPeriod; label: string }[] = [
  { value: 'week', label: 'Неделя' },
  { value: 'month', label: 'Месяц' },
  { value: 'quarter', label: 'Квартал' },
];

const WORK_TYPES: { value: GanttWorkType; label: string }[] = [
  { value: 'all', label: 'Все работы' },
  { value: 'main', label: 'Основные' },
  { value: 'dop', label: 'Доп. работы' },
];

export interface Option {
  value: string;
  label: string;
}

interface GanttToolbarProps {
  view: GanttViewState;
  update: (patch: GanttViewPatch) => void;
  timeline: GanttTimeline | null;
  sections: Option[];
  crews: Option[];
  legend: GanttLegendItem[];
  regions: string[];
  onSearchEnter: () => void;
}

interface FilterProps {
  label: string;
  value: string;
  options: Option[];
  onChange: (value: string) => void;
}

/* One value per filter in the toolbar; the URL and the API accept several. */
function Filter({ label, value, options, onChange }: FilterProps) {
  return (
    <label className={styles.field}>
      {label}
      <select className={styles.select} value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">Все</option>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export function GanttToolbar({
  view,
  update,
  timeline,
  sections,
  crews,
  legend,
  regions,
  onSearchEnter,
}: GanttToolbarProps) {
  const role = useContext(AuthContext)?.role;
  const owners = (timeline?.responsibles ?? []).map(({ id, name }) => ({ value: String(id), label: name }));
  if (view.responsible && !owners.some((o) => o.value === view.responsible)) {
    owners.push({ value: view.responsible, label: view.responsible === '0' ? 'Не указан' : `amoCRM №${view.responsible}` });
  }
  const canConfigure = role === 'admin' || role === 'superadmin';

  function step(direction: 1 | -1) {
    if (!timeline) return;
    update({ anchor: stepAnchor(timeline.period.kind, timeline.period.start, direction) });
  }

  function onSearchKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Enter') onSearchEnter();
  }

  return (
    <div className={styles.toolbar}>
      <div className={styles.toolbarLine}>
        <div className={styles.buttonGroup}>
          <button
            type="button"
            className={styles.toolButton}
            aria-label="Предыдущий период"
            disabled={!timeline || timeline.period.start <= timeline.track_from}
            onClick={() => step(-1)}
          >
            ◀
          </button>
          <button type="button" className={styles.toolButton} onClick={() => update({ anchor: undefined })}>
            Сегодня
          </button>
          <button
            type="button"
            className={styles.toolButton}
            aria-label="Следующий период"
            disabled={!timeline}
            onClick={() => step(1)}
          >
            ▶
          </button>
        </div>
        <h1 className={styles.title}>
          {timeline ? timeline.period.label : 'Гант'}
          {timeline && (
            <span className={styles.titleMeta}> · {timeline.period_crew_days} бригадо-дней</span>
          )}
        </h1>
        <div className={styles.segmented} role="group" aria-label="Масштаб">
          {PERIODS.map((period) => (
            <button
              key={period.value}
              type="button"
              className={view.period === period.value ? styles.segmentActive : styles.segment}
              aria-pressed={view.period === period.value}
              onClick={() => update({ period: period.value === 'month' ? undefined : period.value })}
            >
              {period.label}
            </button>
          ))}
        </div>
        <input
          type="search"
          className={styles.search}
          placeholder="Поиск: #4690"
          aria-label="Поиск по номеру"
          value={view.q}
          onChange={(event) => update({ q: event.target.value })}
          onKeyDown={onSearchKey}
        />
        <div className={styles.spacer} />
        {timeline && (
          <span className={styles.synced}>
            {timeline.synced_at ? `обновлено ${formatSynced(timeline.synced_at)}` : 'ещё не синхронизировано'}
          </span>
        )}
        {timeline != null && timeline.problems_count > 0 && (
          <Link className={styles.problems} to="/gantt/problems">
            Проблемы: {timeline.problems_count}
          </Link>
        )}
        {canConfigure && (
          <Link className={styles.toolButton} to="/gantt/settings">
            Настройки
          </Link>
        )}
      </div>
      <div className={styles.toolbarLine}>
        <Filter
          label="Секция"
          value={view.section[0] ?? ''}
          options={sections}
          onChange={(value) => update({ section: value ? [value] : [] })}
        />
        <Filter
          label="Бригада"
          value={view.crew[0] ?? ''}
          options={crews}
          onChange={(value) => update({ crew: value ? [value] : [] })}
        />
        <Filter
          label="Статус"
          value={view.group[0] ?? ''}
          options={legend.map((item) => ({ value: item.group_id, label: item.name }))}
          onChange={(value) => update({ group: value ? [value] : [] })}
        />
        <Filter
          label="Ответственный"
          value={view.responsible ?? ''}
          options={owners}
          onChange={(value) => update({ responsible: value || undefined })}
        />
        <Filter
          label="Регион"
          value={view.region[0] ?? ''}
          options={regions.map((region) => ({ value: region, label: region }))}
          onChange={(value) => update({ region: value ? [value] : [] })}
        />
        <label className={styles.field}>
          Тип
          <select
            className={styles.select}
            value={view.type}
            onChange={(event) => update({ type: event.target.value === 'all' ? undefined : event.target.value })}
          >
            {WORK_TYPES.map((type) => (
              <option key={type.value} value={type.value}>
                {type.label}
              </option>
            ))}
          </select>
        </label>
        <div className={styles.spacer} />
        <div className={styles.legend} aria-label="Легенда">
          {legend.map((item) => (
            <span
              key={item.group_id}
              className={styles.legendItem}
              style={{ background: item.bg, color: item.fg }}
            >
              {item.name}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}
