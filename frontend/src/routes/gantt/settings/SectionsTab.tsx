import { useState, type FormEvent } from 'react';
import { ganttSettingsApi } from '../../../api/gantt';
import type { TabProps } from './types';
import styles from './Settings.module.css';

/* Sections group crew rows on the gantt. Only an empty section can be
   deleted, and never one of the two the sync fills (key mount/concrete):
   the API answers 409. */
export function SectionsTab({ settings, run }: TabProps) {
  const [name, setName] = useState('');
  const sections = [...settings.sections].sort((a, b) => a.sort - b.sort);
  const used = new Set(settings.crews.map((crew) => crew.section_id));

  function add(event: FormEvent) {
    event.preventDefault();
    const value = name.trim();
    if (!value) return;
    setName('');
    void run(() => ganttSettingsApi.createSection(value));
  }

  function swap(index: number, offset: -1 | 1) {
    const a = sections[index];
    const b = sections[index + offset];
    if (!a || !b) return;
    void run(async () => {
      await ganttSettingsApi.patchSection(a.id, { sort: b.sort });
      await ganttSettingsApi.patchSection(b.id, { sort: a.sort });
    });
  }

  return (
    <div className={styles.stack}>
      {sections.map((section, index) => (
        <div key={section.id} className={styles.line} role="group" aria-label={section.name}>
          <input
            className={styles.input}
            defaultValue={section.name}
            aria-label="Название секции"
            onBlur={(event) => {
              const value = event.target.value.trim();
              if (value && value !== section.name) {
                void run(() => ganttSettingsApi.patchSection(section.id, { name: value }));
              }
            }}
          />
          <button
            type="button"
            className={styles.smallButton}
            aria-label="Выше"
            disabled={index === 0}
            onClick={() => swap(index, -1)}
          >
            ↑
          </button>
          <button
            type="button"
            className={styles.smallButton}
            aria-label="Ниже"
            disabled={index === sections.length - 1}
            onClick={() => swap(index, 1)}
          >
            ↓
          </button>
          {section.key === null ? (
            <button
              type="button"
              className={styles.smallButton}
              disabled={used.has(section.id)}
              title={used.has(section.id) ? 'Сначала перенесите бригады из секции' : undefined}
              onClick={() => void run(() => ganttSettingsApi.deleteSection(section.id))}
            >
              Удалить
            </button>
          ) : (
            <span className={styles.hint}>сюда синхронизация добавляет новые бригады</span>
          )}
        </div>
      ))}
      <form className={styles.line} onSubmit={add}>
        <input
          className={styles.input}
          value={name}
          placeholder="Новая секция"
          aria-label="Новая секция"
          onChange={(event) => setName(event.target.value)}
        />
        <button type="submit" className={styles.smallButton}>
          Добавить
        </button>
      </form>
    </div>
  );
}
