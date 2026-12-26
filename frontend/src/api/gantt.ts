import { http } from './client';

/* «Гант» (ADR-0065). Types mirror backend/app/gantt/router.py and
   backend/app/gantt/timeline.py. Everything the screen shows — lanes,
   columns, colours, counters — comes computed from the backend; the
   frontend only draws it. */

export type GanttPeriod = 'week' | 'month' | 'quarter';
export type GanttWorkType = 'all' | 'main' | 'dop';
export type GanttWorkKind = 'mount' | 'concrete' | 'dop_mount' | 'dop_concrete' | 'shift_mount' | 'shift_concrete';

export interface GanttAccess {
  access: boolean;
}

export interface GanttPeriodOut {
  kind: GanttPeriod;
  start: string;
  end: string;
  label: string;
}

export interface GanttDay {
  date: string;
  day: number;
  weekday: string;
  is_weekend: boolean;
  is_day_off: boolean;
  is_today: boolean;
}

export interface GanttBar {
  responsible_id: number | null;
  deal_statuses: [string | null, string | null];
  movable?: boolean;
  resizable?: boolean;
  move_crew_ids?: string[];
  version?: string;
  work_id: string;
  lead_id: number;
  label: string;
  kind: GanttWorkKind;
  /** 0-based lane inside the crew row. */
  lane: number;
  /** 0-based inclusive day indexes into `days`. */
  col_start: number;
  col_end: number;
  start: string;
  finish: string;
  days: number;
  cut_left: boolean;
  cut_right: boolean;
  overlap: boolean;
  group_id: string;
  bg: string;
  fg: string;
  status: string | null;
  comment: string | null;
  materials_status: string | null;
  deal_url: string;
}

export interface GanttCrew {
  id: string;
  name: string;
  kind: 'crew' | 'plan';
  needs_review: boolean;
  lanes: number;
  busy_days: number;
  bars: GanttBar[];
}

export interface GanttSection {
  /** null is «Нет в справочнике»: crews without a section. */
  id: string | null;
  name: string;
  crews: GanttCrew[];
}

export interface GanttLegendItem {
  group_id: string;
  name: string;
  bg: string;
  fg: string;
}

export interface GanttTimeline {
  period: GanttPeriodOut;
  days: GanttDay[];
  sections: GanttSection[];
  per_day: number[];
  period_crew_days: number;
  legend: GanttLegendItem[];
  show_overlaps: boolean;
  regions: string[];
  responsibles: { id: number; name: string }[];
  synced_at: string | null;
  problems_count: number;
  /** First day of tracking: nothing earlier is shown (YYYY-MM-01). */
  track_from: string;
}

export interface GanttTimelineQuery {
  period?: GanttPeriod;
  anchor?: string;
  section_id?: string[];
  crew_id?: string[];
  group_id?: string[];
  region?: string[];
  responsible_id?: string;
  work_type?: GanttWorkType;
  include_hidden?: boolean;
}

export type DealComments = Record<'permit' | 'mount' | 'concrete', string> & { work?: string };
export type CommentChanges = Partial<Record<keyof DealComments, { before: string; after: string }>>;

export interface ExtraOption {
  extra: 'dop_mount' | 'dop_concrete' | 'shift_mount' | 'shift_concrete';
  slot: number | null;
  crews: Record<string, string>;
}

interface DealStatus {
  label: string | null;
  bg: string;
  fg: string;
}

export interface GanttWorkCard {
  responsible_name: string;
  mount_status: DealStatus;
  concrete_status: DealStatus;
  version?: string;
  extra_options?: ExtraOption[] | null;
  work_id: string;
  lead_id: number;
  label: string;
  kind: GanttWorkKind;
  start: string | null;
  finish: string | null;
  days: number | null;
  status: string | null;
  group_name: string;
  bg: string;
  fg: string;
  comment: string | null;
  materials_status: string | null;
  deal_name: string | null;
  deal_number: string | null;
  stage: string | null;
  region: string | null;
  crew_name: string | null;
  flags: string[];
  deal_url: string;
}

export interface GanttProblemWork {
  work_id: string;
  lead_id: number;
  label: string;
  kind: GanttWorkKind;
  flags: string[];
  deal_url: string;
}

export interface GanttProblems {
  works: GanttProblemWork[];
  crews_needs_review: { id: string; name: string }[];
  new_statuses: string[];
  /** Configured amo fields the last reference cycle did not find (or not a select any more). */
  missing_fields: string[];
}

export interface GanttStream {
  stream: string;
  watermark_at: string | null;
  last_attempt_at: string | null;
  last_success_at: string | null;
  last_status: string | null;
  last_http_status: number | null;
  consecutive_failures: number;
  heartbeat_at: string | null;
  counters: Record<string, number>;
}

export interface GanttSyncLogEntry {
  started_at: string;
  source: string;
  result: string;
  duration_ms: number;
  leads_seen: number;
  works_changed: number;
  error_class: string | null;
}

export interface GanttStatus {
  last_sync_at: string | null;
  streams: GanttStream[];
  recent: GanttSyncLogEntry[];
}

/** Repeated keys for lists (FastAPI `list[...] = Query()`); empty values and
 * `false` flags are left out so the API applies its defaults. */
export function ganttQueryString(query: GanttTimelineQuery): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (Array.isArray(value)) {
      for (const item of value) if (item !== '') search.append(key, String(item));
    } else if (value === true) {
      search.set(key, 'true');
    } else if (typeof value === 'string' && value !== '') {
      search.set(key, value);
    }
  }
  const text = search.toString();
  return text === '' ? '' : `?${text}`;
}

export const ganttApi = {
  setDayOff: (date: string, marked: boolean) =>
    http.put<{ marked: boolean }>(`/gantt/settings/days-off/${encodeURIComponent(date)}`, { marked }),
  access: () => http.get<GanttAccess>('/gantt/access'),
  timeline: (query: GanttTimelineQuery) =>
    http.get<GanttTimeline>(`/gantt/timeline${ganttQueryString(query)}`),
  comments: (id: string) => http.get<DealComments>(`/gantt/works/${encodeURIComponent(id)}/comments`),
  saveComments: (id: string, changes: CommentChanges) =>
    http.patch<DealComments>(`/gantt/works/${encodeURIComponent(id)}/comments`, { changes }),
  work: (workId: string) => http.get<GanttWorkCard>(`/gantt/works/${encodeURIComponent(workId)}`),
  problems: () => http.get<GanttProblems>('/gantt/problems'),
  status: () => http.get<GanttStatus>('/gantt/status'),
};

/* --- Settings (admin): mirror backend/app/gantt/settings_router.py --- */

export interface GanttSettingsSection {
  id: string;
  name: string;
  sort: number;
  /** `mount` / `concrete`: filled by the sync; can be renamed, not deleted. */
  key: 'mount' | 'concrete' | null;
}

export interface GanttCrewBinding {
  field_id: number;
  enum_id: number;
  amo_label: string;
  missing_since: string | null;
}

export interface GanttSettingsCrew {
  id: string;
  name: string;
  section_id: string | null;
  sort: number;
  kind: 'crew' | 'plan';
  plan_for: 'mount' | 'concrete' | 'dop' | null;
  hidden: boolean;
  needs_review: boolean;
  bindings: GanttCrewBinding[];
}

export interface GanttGroupMember {
  status_norm: string;
  status_label: string;
}

export interface GanttSettingsGroup {
  id: string;
  name: string;
  bg: string;
  fg: string;
  sort: number;
  role: 'normal' | 'empty' | 'other';
  hide_on_gantt: boolean;
  show_in_legend: boolean;
  members: GanttGroupMember[];
}

export interface GanttGeneral {
  show_overlaps: boolean;
  no_concrete_values: string[];
  track_from: string;
}

export interface GanttStatusValue {
  field_id: number;
  enum_id: number;
  label: string;
  missing_since: string | null;
}

export interface GanttSettings {
  sections: GanttSettingsSection[];
  crews: GanttSettingsCrew[];
  groups: GanttSettingsGroup[];
  general: GanttGeneral;
  status_values: GanttStatusValue[];
}

export interface GanttCrewOrderItem {
  id: string;
  section_id: string | null;
  sort: number;
}

export type GanttCrewPatch = Partial<Pick<GanttSettingsCrew, 'name' | 'hidden' | 'needs_review'>>;

export type GanttGroupInput = Pick<GanttSettingsGroup, 'name' | 'bg' | 'fg'> &
  Partial<Pick<GanttSettingsGroup, 'sort' | 'show_in_legend' | 'hide_on_gantt'>>;

export const ganttSettingsApi = {
  getCrews: () => http.get<Pick<GanttSettings, 'sections' | 'crews'>>('/gantt/settings/crews'),
  get: () => http.get<GanttSettings>('/gantt/settings'),
  orderCrews: (items: GanttCrewOrderItem[]) =>
    http.put<GanttSettingsCrew[]>('/gantt/settings/crews/order', items),
  patchCrew: (id: string, patch: GanttCrewPatch) =>
    http.patch<GanttSettingsCrew>(`/gantt/settings/crews/${id}`, patch),
  createSection: (name: string) => http.post<GanttSettingsSection>('/gantt/settings/sections', { name }),
  patchSection: (id: string, patch: Partial<Pick<GanttSettingsSection, 'name' | 'sort'>>) =>
    http.patch<GanttSettingsSection>(`/gantt/settings/sections/${id}`, patch),
  deleteSection: (id: string) => http.delete<void>(`/gantt/settings/sections/${id}`),
  createGroup: (group: GanttGroupInput) => http.post<GanttSettingsGroup>('/gantt/settings/groups', group),
  patchGroup: (id: string, patch: Partial<GanttGroupInput>) =>
    http.patch<GanttSettingsGroup>(`/gantt/settings/groups/${id}`, patch),
  deleteGroup: (id: string) => http.delete<void>(`/gantt/settings/groups/${id}`),
  putMembers: (id: string, labels: string[]) =>
    http.put<GanttSettingsGroup>(`/gantt/settings/groups/${id}/members`, labels),
  patchGeneral: (patch: Partial<GanttGeneral>) =>
    http.patch<GanttGeneral & { applies_after_sync: boolean }>('/gantt/settings/general', patch),
};
