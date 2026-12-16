import { useState, type DragEvent } from 'react';
import { ganttSettingsApi, type GanttSettingsCrew } from '../../../api/gantt';
import type { TabProps } from './types';
import styles from './Settings.module.css';

/* Crews in the order the gantt shows them. Native HTML5 drag and drop: a row
   dropped on another row goes before it, dropped on a section it goes to the
   end of that section. The whole arrangement is sent as one PUT. */

const PLAN_FOR_LABEL: Record<string, string> = { mount: 'монтаж', concrete: 'бетон', dop: 'доп' };

interface Bucket {
  id: string | null;
  name: string;
  crews: GanttSettingsCrew[];
}

function buckets({ sections, crews }: TabProps['settings']): Bucket[] {
  const sorted = [...crews].sort((a, b) => a.sort - b.sort || a.name.localeCompare(b.name));
  const list: Bucket[] = [...sections]
    .sort((a, b) => a.sort - b.sort)
    .map((section) => ({
      id: section.id,
      name: section.name,
      crews: sorted.filter((crew) => crew.section_id === section.id),
    }));
  list.push({ id: null, name: 'Без секции', crews: sorted.filter((crew) => crew.section_id === null) });
  return list;
}

function moveCrew(list: Bucket[], crewId: string, sectionId: string | null, beforeId: string | null) {
  const moving = list.flatMap((bucket) => bucket.crews).find((crew) => crew.id === crewId);
  if (!moving) return null;
  const next = list.map((bucket) => ({ ...bucket, crews: bucket.crews.filter((c) => c.id !== crewId) }));
  const target = next.find((bucket) => bucket.id === sectionId);
  if (!target) return null;
  const index = beforeId ? target.crews.findIndex((crew) => crew.id === beforeId) : -1;
  target.crews.splice(index < 0 ? target.crews.length : index, 0, moving);
  let sort = 0;
  return next.flatMap((bucket) =>
    bucket.crews.map((crew) => ({ id: crew.id, section_id: bucket.id, sort: (sort += 1) })),
  );
}

function allowDrop(event: DragEvent) {
  event.preventDefault();
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';
}

export function CrewsTab({ settings, run }: TabProps) {
  const [dragged, setDragged] = useState<string | null>(null);
  const list = buckets(settings);

  function drop(event: DragEvent, sectionId: string | null, beforeId: string | null) {
    event.preventDefault();
    event.stopPropagation();
    const crewId = dragged;
    setDragged(null);
    if (!crewId || crewId === beforeId) return;
    const order = moveCrew(list, crewId, sectionId, beforeId);
    if (order) void run(() => ganttSettingsApi.orderCrews(order));
  }

  function patch(crew: GanttSettingsCrew, change: Parameters<typeof ganttSettingsApi.patchCrew>[1]) {
    void run(() => ganttSettingsApi.patchCrew(crew.id, change));
  }

  return (
    <div role="table" aria-label="Бригады" className={styles.stack}>
      <p className={styles.hint}>
        Перетаскивайте строки, чтобы поменять порядок или секцию. Новые значения из amo попадают сюда
        с пометкой «новая».
      </p>
      {list.map((bucket) => (
        <div
          key={bucket.id ?? 'none'}
          role="rowgroup"
          aria-label={bucket.name}
          className={styles.bucket}
          onDragOver={allowDrop}
          onDrop={(event) => drop(event, bucket.id, null)}
        >
          <div className={styles.bucketTitle}>{bucket.name}</div>
          {bucket.crews.length === 0 && <div className={styles.dropHint}>Перетащите бригаду сюда</div>}
          {bucket.crews.map((crew) => (
            <div
              key={crew.id}
              role="row"
              aria-label={crew.name}
              className={dragged === crew.id ? `${styles.crewRow} ${styles.dragging}` : styles.crewRow}
              draggable
              onDragStart={(event) => {
                event.dataTransfer?.setData('text/plain', crew.id);
                if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move';
                setDragged(crew.id);
              }}
              onDragEnd={() => setDragged(null)}
              onDragOver={allowDrop}
              onDrop={(event) => drop(event, bucket.id, crew.id)}
            >
              <span className={styles.handle} aria-hidden="true">
                ⋮⋮
              </span>
              <span className={styles.crewName}>
                {crew.name}
                {crew.kind === 'plan' && (
                  <span className={styles.tag}>ПЛАН · {PLAN_FOR_LABEL[crew.plan_for ?? ''] ?? ''}</span>
                )}
                {crew.needs_review && <span className={styles.tagNew}>новая</span>}
              </span>
              <span className={styles.bindings}>
                {crew.bindings.map((binding) => (
                  <span
                    key={`${binding.field_id}-${binding.enum_id}`}
                    className={binding.missing_since ? styles.bindingMissing : styles.binding}
                    title={`поле ${binding.field_id}, значение ${binding.enum_id}`}
                  >
                    {binding.amo_label}
                    {binding.missing_since && ' (нет в amo)'}
                  </span>
                ))}
              </span>
              <label className={styles.toggle}>
                <input
                  type="checkbox"
                  checked={crew.kind === 'test'}
                  disabled={crew.kind === 'plan'}
                  onChange={(event) => patch(crew, { kind: event.target.checked ? 'test' : 'crew' })}
                />
                Тестовая
              </label>
              <label className={styles.toggle}>
                <input
                  type="checkbox"
                  checked={crew.hidden}
                  onChange={(event) => patch(crew, { hidden: event.target.checked })}
                />
                Скрыта
              </label>
              {crew.needs_review ? (
                <button
                  type="button"
                  className={styles.smallButton}
                  onClick={() => patch(crew, { needs_review: false })}
                >
                  Принять
                </button>
              ) : (
                <span />
              )}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
