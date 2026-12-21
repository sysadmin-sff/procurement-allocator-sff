import type { GanttBar as GanttBarData } from '../../api/gantt';
import { barHint } from './format';
import styles from './Gantt.module.css';

interface GanttBarProps {
  bar: GanttBarData;
  /** Quarter view uses a compact number and a row key for narrow bars. */
  compact: boolean;
  marker?: string;
  caption?: string;
  dragStart?: (bar: GanttBarData | null, resize?: boolean) => void;
  match: boolean;
  dim: boolean;
  selected: boolean;
  onSelect: (bar: GanttBarData) => void;
}

/* Column 1 is the crew name, column 2 «Дн.», days start at column 3; the
   backend gives 0-based inclusive day indexes. */
export function GanttBar({
  bar,
  compact,
  caption,
  marker,
  dragStart,
  match,
  dim,
  selected,
  onSelect,
}: GanttBarProps) {
  const classes = [styles.bar];
  if (bar.overlap) classes.push(styles.barOverlap);
  if (selected) classes.push(styles.barSelected);
  return (
    <button
      type="button"
      draggable={!!bar.movable}
      onDragStart={(event) => {
        event.dataTransfer.setData('text/plain', bar.work_id);
        dragStart?.(bar);
      }}
      onDragEnd={() => dragStart?.(null)}
      className={classes.join(' ')}
      style={{
        gridColumn: `${bar.col_start + 3} / ${bar.col_end + 4}`,
        gridRow: `${bar.lane + 1}`,
        background: bar.bg,
        color: bar.fg,
      }}
      title={barHint(bar)}
      aria-label={bar.label}
      data-work-id={bar.work_id}
      data-caption={caption ? 'true' : undefined}
      data-match={match ? 'true' : undefined}
      data-dim={dim ? 'true' : undefined}
      onClick={() => onSelect(bar)}
    >
      {bar.resizable && !bar.cut_right && (
        <span
          draggable
          className={styles.resizeHandle}
          title="Потяните за край, чтобы изменить дату окончания"
          data-resize={bar.work_id}
          onDragStart={(event) => {
            event.stopPropagation();
            event.dataTransfer.setData('text/plain', bar.work_id);
            dragStart?.(bar, true);
          }}
        />
      )}
      {!marker && bar.cut_left && <span className={styles.cut}>◀</span>}
      <span className={styles.barLabel}>
        {caption ?? marker ?? (compact ? bar.label.replace('#', '') : bar.label)}
      </span>
      {!marker && bar.cut_right && <span className={`${styles.cut} ${styles.cutRight}`}>▶</span>}
    </button>
  );
}
