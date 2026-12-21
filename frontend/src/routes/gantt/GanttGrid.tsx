import { useState } from 'react';
import { http } from '../../api/client';
import type { CSSProperties } from 'react';
import type { GanttBar as GanttBarData, GanttDay, GanttPeriod, GanttTimeline } from '../../api/gantt';
import { GanttBar } from './GanttBar';
import { matchesSearch } from './format';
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
  search: string;
  selectedId?: string | null;
  onSelect: (bar: GanttBarData) => void;
}

function dayClass(day: GanttDay, base: string): string {
  const classes = [base];
  if (day.is_weekend) classes.push(styles.weekend);
  if (day.is_today) classes.push(styles.today);
  if (day.day === 1) classes.push(styles.monthStart);
  return classes.join(' ');
}

export function GanttGrid({ timeline, search, selectedId, onSelect, reload }: GanttGridProps) {
  const [drag, setDrag] = useState<GanttBarData | null>(null);
  const [notice, setNotice] = useState('');
  const [pending, setPending] = useState(false);
  const [target, setTarget] = useState('');
  async function move(day: string, id: string, name: string) {
    setTarget('');
    if (
      !drag?.movable ||
      !drag.move_crew_ids?.includes(id) ||
      pending ||
      !window.confirm('Перенести ' + drag.label + ' → ' + name + ' · ' + day + ' (' + drag.days + ' дн.)?')
    )
      return;
    setPending(true);
    try {
      await http.post('/gantt/works/' + drag.work_id + '/move', {
        crew_id: id,
        start: day,
        version: drag.version,
      });
      setNotice('Перенос подтверждён CRM');
    } catch (e) {
      setNotice(e instanceof Error ? e.message : 'Перенос не подтверждён');
    } finally {
      setPending(false);
      reload?.();
    }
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
      {(notice || pending || drag) && (
        <div role="status" className={styles.moveStatus}>
          {pending ? 'Ожидание CRM…' : drag ? 'Выберите дату начала в подсвеченной строке бригады' : notice}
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
              title={day.date}
            >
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
                        zIndex: drag ? 3 : undefined,
                        background: drag?.move_crew_ids?.includes(crew.id)
                          ? target === crew.id + day.date ? '#94d4c2' : 'rgba(67, 160, 135, 0.12)'
                          : undefined,
                      }}
                      data-drop-day={day.date}
                      onDragOver={(event) => {
                        if (drag?.move_crew_ids?.includes(crew.id)) {
                          event.preventDefault();
                          setTarget(crew.id + day.date);
                        }
                      }}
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
                        dragStart={(b) => {
                          setDrag(b);
                          setTarget('');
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
