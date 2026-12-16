import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ganttSettingsApi, type GanttSettingsGroup } from '../../../api/gantt';
import type { RunAction, TabProps } from './types';
import styles from './Settings.module.css';

/* Status groups colour the bars (design §6.2). A status belongs to one group;
   adding it to another group moves it. «Без статуса» and «Прочее» are
   service groups: only their name, colours and legend flag change. */

const COLOR_DELAY_MS = 400;

/** Same comparison key as the backend's norm_text: case, ё/е, spaces. */
function normStatus(label: string): string {
  return label.toLowerCase().replace(/ё/g, 'е').replace(/\s+/g, ' ').trim();
}

export function StatusGroupsTab({ settings, run }: TabProps) {
  const [name, setName] = useState('');
  const groups = [...settings.groups].sort((a, b) => a.sort - b.sort);
  const normal = groups.filter((group) => group.role === 'normal');
  const known = new Set(groups.flatMap((group) => group.members.map((m) => m.status_norm)));

  const labels: string[] = [];
  const seen = new Set<string>();
  for (const value of settings.status_values) {
    const key = normStatus(value.label);
    if (value.missing_since == null && key && !seen.has(key)) {
      seen.add(key);
      labels.push(value.label);
    }
  }
  const fresh = labels.filter((label) => !known.has(normStatus(label)));

  function addTo(group: GanttSettingsGroup, label: string) {
    void run(() =>
      ganttSettingsApi.putMembers(group.id, [...group.members.map((m) => m.status_label), label]),
    );
  }

  function create(event: FormEvent) {
    event.preventDefault();
    const value = name.trim();
    if (!value) return;
    setName('');
    void run(() => ganttSettingsApi.createGroup({ name: value, bg: '#90A4AE', fg: '#FFFFFF' }));
  }

  function swap(index: number, offset: -1 | 1) {
    const a = normal[index];
    const b = normal[index + offset];
    if (!a || !b) return;
    void run(async () => {
      await ganttSettingsApi.patchGroup(a.id, { sort: b.sort });
      await ganttSettingsApi.patchGroup(b.id, { sort: a.sort });
    });
  }

  return (
    <div className={styles.stack}>
      <section className={styles.notice} aria-label="Новые статусы из amo">
        <h2 className={styles.subTitle}>Новые статусы из amo</h2>
        {fresh.length === 0 ? (
          <p className={styles.hint}>Все статусы из amo разложены по группам.</p>
        ) : (
          fresh.map((label) => (
            <div key={label} className={styles.line}>
              <span className={styles.chip}>{label}</span>
              <select
                className={styles.select}
                value=""
                aria-label={`Группа для «${label}»`}
                onChange={(event) => {
                  const group = normal.find((g) => g.id === event.target.value);
                  if (group) addTo(group, label);
                }}
              >
                <option value="">В группу…</option>
                {normal.map((group) => (
                  <option key={group.id} value={group.id}>
                    {group.name}
                  </option>
                ))}
              </select>
            </div>
          ))
        )}
      </section>

      {groups.map((group) => (
        <GroupCard
          key={group.id}
          group={group}
          labels={labels}
          index={normal.indexOf(group)}
          last={normal.length - 1}
          run={run}
          onSwap={swap}
          onAdd={(label) => addTo(group, label)}
        />
      ))}

      <form className={styles.line} onSubmit={create}>
        <input
          className={styles.input}
          value={name}
          placeholder="Новая группа"
          aria-label="Новая группа"
          onChange={(event) => setName(event.target.value)}
        />
        <button type="submit" className={styles.smallButton}>
          Добавить группу
        </button>
      </form>
    </div>
  );
}

interface GroupCardProps {
  group: GanttSettingsGroup;
  labels: string[];
  index: number;
  last: number;
  run: RunAction;
  onSwap: (index: number, offset: -1 | 1) => void;
  onAdd: (label: string) => void;
}

function GroupCard({ group, labels, index, last, run, onSwap, onAdd }: GroupCardProps) {
  const service = group.role !== 'normal';
  const [colors, setColors] = useState({ bg: group.bg, fg: group.fg });
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => setColors({ bg: group.bg, fg: group.fg }), [group.bg, group.fg]);
  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);

  /* A colour picker fires on every move: send the last value after a pause. */
  function changeColor(key: 'bg' | 'fg', value: string) {
    setColors((prev) => ({ ...prev, [key]: value }));
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      void run(() => ganttSettingsApi.patchGroup(group.id, { [key]: value }));
    }, COLOR_DELAY_MS);
  }

  const members = group.members.map((m) => m.status_label);
  const memberKeys = new Set(group.members.map((m) => m.status_norm));
  const addable = labels.filter((label) => !memberKeys.has(normStatus(label)));

  return (
    <div className={styles.groupCard} role="group" aria-label={group.name}>
      <div className={styles.line}>
        <input
          key={group.name}
          className={styles.input}
          defaultValue={group.name}
          aria-label="Название группы"
          onBlur={(event) => {
            const value = event.target.value.trim();
            if (value && value !== group.name) void run(() => ganttSettingsApi.patchGroup(group.id, { name: value }));
          }}
        />
        <label className={styles.toggle}>
          Фон
          <input type="color" value={colors.bg.toLowerCase()} onChange={(e) => changeColor('bg', e.target.value)} />
        </label>
        <label className={styles.toggle}>
          Текст
          <input type="color" value={colors.fg.toLowerCase()} onChange={(e) => changeColor('fg', e.target.value)} />
        </label>
        <span className={styles.preview} style={{ background: colors.bg, color: colors.fg }}>
          #4690
        </span>
        {service && <span className={styles.tag}>служебная</span>}
        <div className={styles.spacer} />
        {!service && (
          <>
            <button
              type="button"
              className={styles.smallButton}
              aria-label="Выше"
              disabled={index <= 0}
              onClick={() => onSwap(index, -1)}
            >
              ↑
            </button>
            <button
              type="button"
              className={styles.smallButton}
              aria-label="Ниже"
              disabled={index >= last}
              onClick={() => onSwap(index, 1)}
            >
              ↓
            </button>
            <button
              type="button"
              className={styles.smallButton}
              onClick={() => void run(() => ganttSettingsApi.deleteGroup(group.id))}
            >
              Удалить группу
            </button>
          </>
        )}
      </div>
      <div className={styles.line}>
        <label className={styles.toggle}>
          <input
            type="checkbox"
            checked={group.show_in_legend}
            onChange={(e) => void run(() => ganttSettingsApi.patchGroup(group.id, { show_in_legend: e.target.checked }))}
          />
          В легенде
        </label>
        {!service && (
          <label className={styles.toggle}>
            <input
              type="checkbox"
              checked={group.hide_on_gantt}
              onChange={(e) => void run(() => ganttSettingsApi.patchGroup(group.id, { hide_on_gantt: e.target.checked }))}
            />
            Не показывать на Ганте
          </label>
        )}
      </div>
      {service ? (
        <p className={styles.hint}>
          {group.role === 'empty' ? 'Работы без статуса.' : 'Статусы, которых нет ни в одной группе.'}
        </p>
      ) : (
        <div className={styles.chips}>
          {members.map((label) => (
            <span key={label} className={styles.chip}>
              {label}
              <button
                type="button"
                className={styles.chipRemove}
                aria-label={`Убрать ${label}`}
                onClick={() =>
                  void run(() => ganttSettingsApi.putMembers(group.id, members.filter((m) => m !== label)))
                }
              >
                ×
              </button>
            </span>
          ))}
          {addable.length > 0 && (
            <select
              className={styles.select}
              value=""
              aria-label="Добавить статус"
              onChange={(event) => event.target.value && onAdd(event.target.value)}
            >
              <option value="">+ статус…</option>
              {addable.map((label) => (
                <option key={label} value={label}>
                  {label}
                </option>
              ))}
            </select>
          )}
        </div>
      )}
    </div>
  );
}
