import { useCallback, useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';
import type { GanttPeriod, GanttTimelineQuery, GanttWorkType } from '../../api/gantt';

/* View state of «Гант» lives in the URL, as on «Замеры»:
   ?period=month&anchor=2026-12-01&section=…&crew=…&group=…&region=…&responsible=…&type=…&q=…
   An absent parameter is not sent, so the API applies its defaults (month of
   today in New York). */

export interface GanttViewState {
  period: GanttPeriod;
  anchor?: string;
  section: string[];
  crew: string[];
  group: string[];
  region: string[];
  responsible?: string;
  type: GanttWorkType;
  q: string;
}

export type GanttViewPatch = Partial<Record<'period' | 'anchor' | 'responsible' | 'type' | 'q', string | undefined>> &
  Partial<Record<'section' | 'crew' | 'group' | 'region', string[]>>;

const PERIODS: readonly GanttPeriod[] = ['week', 'month', 'quarter'];
const TYPES: readonly GanttWorkType[] = ['all', 'main', 'dop'];
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

function list(params: URLSearchParams, key: string): string[] {
  return params.getAll(key).filter((value) => value !== '');
}

export function readGanttView(params: URLSearchParams): GanttViewState {
  const anchor = params.get('anchor') ?? '';
  return {
    period: PERIODS.find((p) => p === params.get('period')) ?? 'month',
    anchor: ISO_DATE.test(anchor) ? anchor : undefined,
    section: list(params, 'section'),
    crew: list(params, 'crew'),
    group: list(params, 'group'),
    region: list(params, 'region'),
    responsible: params.get('responsible')?.match(/^(0|[1-9]\d*)$/)?.[0],
    type: TYPES.find((t) => t === params.get('type')) ?? 'all',
    q: params.get('q') ?? '',
  };
}

/** The API query of a view: defaults and empty lists are left out. */
export function timelineQuery(view: GanttViewState): GanttTimelineQuery {
  const query: GanttTimelineQuery = { period: view.period };
  if (view.anchor) query.anchor = view.anchor;
  if (view.section.length) query.section_id = view.section;
  if (view.crew.length) query.crew_id = view.crew;
  if (view.group.length) query.group_id = view.group;
  if (view.responsible) query.responsible_id = view.responsible;
  if (view.region.length) query.region = view.region;
  if (view.type !== 'all') query.work_type = view.type;
  return query;
}

export function useGanttUrlState() {
  const [params, setParams] = useSearchParams();
  const view = useMemo(() => readGanttView(params), [params]);

  const update = useCallback(
    (patch: GanttViewPatch) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          next.delete('test');
          for (const [key, value] of Object.entries(patch)) {
            next.delete(key);
            if (Array.isArray(value)) {
              for (const item of value) if (item !== '') next.append(key, item);
            } else if (value != null && value !== '') {
              next.set(key, value);
            }
          }
          return next;
        },
        // Typing in the search box must not stack history entries.
        { replace: Object.keys(patch).every((key) => key === 'q') },
      );
    },
    [setParams],
  );

  return { view, update };
}

/** ISO date `iso` moved by whole months, or by days; calendar arithmetic
 * only (no time zone is involved: the strings are NY calendar dates). */
export function shiftDate(iso: string, months: number, days = 0): string {
  const [year, month, day] = iso.split('-').map(Number);
  const date = new Date(Date.UTC(year, month - 1 + months, day + days));
  return date.toISOString().slice(0, 10);
}

/** Anchor of the neighbouring period, from the start of the shown one. */
export function stepAnchor(period: GanttPeriod, start: string, direction: 1 | -1): string {
  if (period === 'week') return shiftDate(start, 0, 7 * direction);
  return shiftDate(start, (period === 'quarter' ? 3 : 1) * direction);
}
