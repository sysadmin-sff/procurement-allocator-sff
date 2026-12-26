import { useState } from 'react';
import { ChangeDialog, type Change } from './ChangeDialog';
import type { CSSProperties } from 'react';
import type { GanttBar as GanttBarData, GanttDay, GanttPeriod, GanttTimeline } from '../../api/gantt';
import { GanttBar } from './GanttBar';
import { shiftDate } from './useGanttUrlState';
import { formatDay, matchesSearch } from './format';
import styles from './Gantt.module.css';

/* The chart is one scroll box: every row is its own CSS grid with the same
   column template, so the crew column, the header and the «Занято бригад»
   footer can stick (left / top / bottom) while the days scroll. Nothing is
   computed here: lanes, columns and counters come from the backend. */

function monthCaption(b: GanttBarData, period: GanttPeriod) {
  if (period !== 'month' || b.cut_left || b.cut_right || b.col_end - b.col_start > 1) return;
  const match = /^#?(\d{1,4})(?: (доп [1-3]|бетон))?$/.exec(b.label);
  if (!match) return;
  if (!match[2]) return b.col_end === b.col_start ? match[1] : undefined;
  return [match[1], match[2]].join(b.col_end === b.col_start ? '\n' : ' · ');
}
function marker(index: number) {
  return index < 9 ? String(index + 1) : index < 35 ? String.fromCharCode(index + 56) : String(index + 1);
}
const DAY_WIDTH: Record<GanttPeriod, number> = { week: 120, month: 33, quarter: 12 };

interface GanttGridProps {
  timeline: GanttTimeline;
  reload?: () => void;
  onDayOff?: (date: string, marked: boolean) => void;
  dayBusy?: boolean;
  search: string;
  selectedId?: string | null;
  onSelect: (bar: GanttBarData) => void;
}

function dayClass(day: GanttDay, base: string): string {
  const classes = [base];
  if (day.is_weekend || day.is_day_off) classes.push(styles.weekend);
  if (day.is_day_off) classes.push(styles.dayOff);
  if (day.is_today) classes.push(styles.today);
  if (day.day === 1) classes.push(styles.monthStart);
  return classes.join(' ');
}

export function GanttGrid({ timeline, search, selectedId, onSelect, reload, onDayOff, dayBusy }: GanttGridProps) {
  const [drag, setDrag] = useState<GanttBarData | null>(null);
  const [notice, setNotice] = useState('');
  const [change, setChange] = useState<Change>();
  const [resizeCrew, setResizeCrew] = useState<string>();
  const [target, setTarget] = useState<{
    id: string; name: string; date: string; x: number; y: number;
  }>();
  const permitted = (id: string, day: string) => !!drag && !change && (
    resizeCrew ? resizeCrew === id && day >= drag.start : drag.movable && drag.move_crew_ids?.includes(id)
  );
  const from = resizeCrew ? drag?.start : target?.date;
  const until = resizeCrew ? target?.date :
    target && drag ? shiftDate(target.date, 0, drag.days - 1) : undefined;
  function clearDrag() {
    setDrag(null);
    setTarget(undefined);
    setResizeCrew(undefined);
  }
  function move(day: string, id: string, name: string) {
    if (!drag || !permitted(id, day)) return;
    clearDrag();
    if (resizeCrew && day === drag.finish) return;
    const source = timeline.sections.flatMap((s) => s.crews)
      .find((c) => c.bars.some((b) => b.work_id === drag.work_id));
    if (!source || !drag.version) return;
    if (!resizeCrew && source.id === id && day === drag.start) return;
    const before = { start: drag.start, finish: drag.finish, crew: source.name };
    setChange({
      workId: drag.work_id, label: drag.label, url: drag.deal_url, version: drag.version,
      before,
      after: resizeCrew ? { ...before, finish: day }
        : { start: day, finish: shiftDate(day, 0, drag.days - 1), crew: name },
      patch: resizeCrew ? { finish: day } : { crew_id: id, start: day },
    });
  }
  const period = timeline.period.kind;
  const compact = period === 'quarter';
  const columns = timeline.days.length;
  const rowStyle = {
    minWidth:
      'calc(var(--gantt-crew-width) + var(--gantt-days-width) + ' + columns * DAY_WIDTH[period] + 'px)',
    gridTemplateColumns: `var(--gantt-crew-width) var(--gantt-days-width) repeat(${columns}, minmax(${DAY_WIDTH[period]}px, 1fr))`,
  } as CSSProperties;
  const searching = search.trim().replace(/#/g, '') !== '';

  return (
    <div className={styles.scroller} data-period={period}>
      {change && <ChangeDialog
        change={change}
        onDismiss={(refresh) => {
          setChange(undefined);
          if (refresh) {
            setNotice('Данные сделки обновлены из amoCRM');
            reload?.();
          }
        }}
        onSaved={() => {
          setNotice('crew_id' in change.patch ? 'Перенос подтверждён CRM' : 'Длительность сохранена в CRM');
          setChange(undefined);
          reload?.();
        }}
      />}
      {target && from && until && drag && (
        <div className={styles.dragTip} style={{ left: target.x, top: target.y }} role="tooltip">
          <strong>{resizeCrew ? 'Окончание' : 'Начало'} · {formatDay(target.date)}</strong>
          <span>{formatDay(from)} – {formatDay(until)}</span>
          <span>{drag.label} · {target.name}</span>
        </div>
      )}
      {(notice || drag) && !target && (
        <div role="status" className={styles.moveStatus}>
          {resizeCrew ? 'Выберите последний день работы' : drag ? 'Выберите дату начала в подсвеченной строке' : notice}
        </div>
      )}
      <div className={styles.chart} role="table" aria-label={`Гант: ${timeline.period.label}`}>
        <div className={`${styles.row} ${styles.headerRow}`} role="row" style={rowStyle}>
          <div className={`${styles.crewCell} ${styles.headerCell}`} role="columnheader">
            Бригада
          </div>
          <div className={`${styles.daysCell} ${styles.headerCell}`} role="columnheader">
            Дн.
          </div>
          {timeline.days.map((day) => (
            <div
              key={day.date}
              className={dayClass(day, styles.dayHead)}
              role="columnheader"
              data-date={day.date}
              data-focus={target?.date === day.date || undefined}
              aria-current={day.is_today ? 'date' : undefined}
              title={`${day.is_today ? 'Сегодня · ' : ''}${day.date}${day.is_day_off ? ' · Выходной' : ''}`}
            >
              {onDayOff && !day.is_weekend && (
                <button
                  type="button"
                  className={styles.dayToggle}
                  aria-label={`Выходной ${formatDay(day.date)}`}
                  aria-pressed={day.is_day_off}
                  title={day.is_day_off ? 'Снять отметку «Выходной»' : 'Отметить как выходной'}
                  disabled={dayBusy || !!drag}
                  onClick={() => onDayOff(day.date, !day.is_day_off)}
                />
              )}
              <span className={styles.dayNumber}>{day.day}</span>
              {!compact && <span className={styles.weekday}>{day.weekday}</span>}
            </div>
          ))}
        </div>

        {timeline.sections.map((section) => (
          <div key={section.id ?? 'none'} role="rowgroup">
            <div className={`${styles.row} ${styles.sectionRow}`} role="row" style={rowStyle}>
              <div className={styles.sectionTitle} role="cell">
                {section.id === null ? `${section.name} ⚠` : section.name}
              </div>
            </div>
            {section.crews.map((crew) => {
              const short = crew.bars.filter(
                (b) =>
                  !monthCaption(b, period) &&
                  (b.col_end - b.col_start + 1) * DAY_WIDTH[period] <
                    b.label.length * 7 + (b.cut_left || b.cut_right ? 26 : 10),
              );
              return (
                <div
                  key={crew.id}
                  className={`${styles.row} ${styles.crewRow}`}
                  role="row"
                  style={{
                    ...rowStyle,
                    gridTemplateRows: `repeat(${Math.max(crew.lanes, 1)}, var(--gantt-lane-height))`,
                  }}
                >
                  <div className={styles.crewCell} role="rowheader">
                    <span className={styles.crewName}>{crew.name}</span>
                    {crew.needs_review && <span className={styles.newBadge}>новая</span>}
                  </div>
                  <div className={styles.daysCell} role="cell">
                    {crew.busy_days || ''}
                  </div>
                  {timeline.days.map((day, index) => (
                    <div
                      key={day.date}
                      className={dayClass(day, styles.dayBg)}
                      style={{
                        gridColumn: index + 3,
                        zIndex: drag ? 2 : undefined,
                      }}
                      data-drag={drag ? 'true' : undefined}
                      data-focus={target?.date === day.date || undefined}
                      data-range={target?.id === crew.id && from && until &&
                        day.date >= from && day.date <= until || undefined}
                      data-allowed={permitted(crew.id, day.date) || undefined}
                      data-drop-day={day.date}
                      onDragOver={(event) => {
                        if (!permitted(crew.id, day.date)) {
                          setTarget(undefined);
                          return;
                        }
                        event.preventDefault();
                        const rect = event.currentTarget.getBoundingClientRect();
                        const x = Math.max(8, Math.min(rect.left + rect.width / 2 - 118, window.innerWidth - 244));
                        const y = rect.top > 110 ? rect.top - 98 : rect.bottom + 10;
                        setTarget((prev) => prev?.id === crew.id && prev.date === day.date &&
                          prev.x === x && prev.y === y ? prev :
                          { id: crew.id, name: crew.name, date: day.date, x, y });
                      }}
                      onDragLeave={() => setTarget((prev) =>
                        prev?.id === crew.id && prev.date === day.date ? undefined : prev)}
                      onDrop={(event) => {
                        event.preventDefault();
                        void move(day.date, crew.id, crew.name);
                      }}
                      aria-hidden="true"
                    />
                  ))}
                  {crew.bars.map((bar) => {
                    const match = matchesSearch(bar.label, search);
                    return (
                      <GanttBar
                        key={bar.work_id}
                        bar={bar}
                        compact={compact}
                        caption={monthCaption(bar, period)}
                        marker={short.includes(bar) ? marker(short.indexOf(bar)) : undefined}
                        dragStart={(b, resize) => {
                          clearDrag();
                          if (b && !change) {
                            setNotice('');
                            setDrag(b);
                            if (resize) setResizeCrew(crew.id);
                          }
                        }}
                        match={match}
                        dim={searching && !match}
                        selected={bar.work_id === selectedId}
                        onSelect={onSelect}
                      />
                    );
                  })}
                  {short.length > 0 && (
                    <div className={styles.keyRow} style={{ gridRow: Math.max(crew.lanes, 1) + 1 }}>
                      {short.map((bar, i) => (
                        <button type="button" key={bar.work_id} onClick={() => onSelect(bar)}>
                          <b style={{ background: bar.bg, color: bar.fg }}>{marker(i)}</b>
                          {bar.label} · {bar.start.slice(8)}.{bar.start.slice(5, 7)}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        ))}

        <div
          className={`${styles.row} ${styles.footerRow}`}
          role="row"
          aria-label="Занято бригад"
          style={rowStyle}
        >
          <div className={`${styles.crewCell} ${styles.footerCell}`}>Занято бригад</div>
          <div className={`${styles.daysCell} ${styles.footerCell}`} title="Бригадо-дней за период">
            {timeline.period_crew_days}
          </div>
          {timeline.per_day.map((count, index) => (
            <div
              key={timeline.days[index]?.date ?? index}
              className={dayClass(timeline.days[index], styles.dayFoot)}
              data-focus={target?.date === timeline.days[index].date || undefined}
              role="cell"
            >
              {count || '·'}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
