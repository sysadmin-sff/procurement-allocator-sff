import type { GanttBar } from '../../api/gantt';

/** `2026-12-03` → `03.12.2026`; the string is a calendar date, no zone. */
export function formatDay(iso: string): string {
  const [year, month, day] = iso.split('-');
  return `${day}.${month}.${year}`;
}

const SYNCED_FORMAT = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'America/New_York',
  day: '2-digit',
  month: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

/** Last successful sync as `14.12 10:42`, New York time. */
export function formatSynced(iso: string): string {
  const parts = Object.fromEntries(
    SYNCED_FORMAT.formatToParts(new Date(iso)).map((part) => [part.type, part.value]),
  );
  return `${parts.day}.${parts.month} ${parts.hour}:${parts.minute}`;
}

/** Search compares deal labels ignoring case and `#`. */
export function normalizeSearch(text: string): string {
  return text.replace(/#/g, '').trim().toLowerCase();
}

export function matchesSearch(label: string, search: string): boolean {
  const needle = normalizeSearch(search);
  return needle !== '' && normalizeSearch(label).includes(needle);
}

/** Hover hint of a bar (spec parity: number, comment or materials, dates, status). */
export function barHint(bar: GanttBar): string {
  const lines = [bar.label];
  if (bar.comment) lines.push(bar.comment);
  else if (bar.materials_status) lines.push(`Материалы: ${bar.materials_status}`);
  lines.push(`${formatDay(bar.start)} – ${formatDay(bar.finish)} (${bar.days} дн.)`);
  if (bar.status) lines.push(`Статус: ${bar.status}`);
  return lines.join('\n');
}

const FLAG_LABEL: Record<string, string> = {
  incomplete: 'не заполнены бригада, дата или дни',
  invalid_days: 'дни не читаются',
};

/** Problem flag of a work (backend rules.py) in words. */
export function flagLabel(flag: string): string {
  return FLAG_LABEL[flag] ?? flag;
}
