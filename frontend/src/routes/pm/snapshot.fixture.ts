import type { PmSnapshot } from './Panel';

export function snapshot(): PmSnapshot {
  const group = {
    total: 1,
    rated: 1,
    pending: 0,
    review: 0,
    ids: [7],
    ok: 0,
    open: 1,
    late: 0,
    empty: 0,
    score: 0,
    bars: [0, 0, 100, 0],
    other: 0,
    past: 0,
    closed: 0,
    moved: 0,
    personal: 0,
    before: 0,
  };
  const groups = {
    team: group,
    Jackie: group,
    Robert: { ...group, score: null, total: 0, ids: [], open: 0 },
  };
  const info = {
    pm: 'Jackie',
    state: 'open' as const,
    before: false,
    other: false,
  };
  return {
    start: '01.12',
    end: '02.12',
    snapshot: 1,
    period: {
      min: '2026-12-01',
      max: '2026-12-02',
      since: '2026-12-01',
      until: '2026-12-02',
      week: '2026-12-01',
    },
    cases: [],
    journal: [],
    missing: 0,
    notes: {},
    labels: {
      pending: 'До конца дня',
      review: 'На проверке',
      ok: 'В срок',
      late: 'Поздно',
      empty: 'Без результата',
      open: 'Просрочено',
    },
    panels: { day: groups, first: groups, last: groups },
    work: { team: {}, Jackie: {}, Robert: {} },
    rows: {
      7: {
        id: 7,
        entity: 'leads',
        entityId: 8,
        kind: 'Контроль',
        created: '01.12',
        actor: null,
        closed: null,
        result: null,
        day: '01.12',
        dayInfo: info,
        first: '01.12',
        last: '01.12',
        changes: 0,
        past: 0,
        moves: [],
        transfers: [],
        firstInfo: info,
        lastInfo: info,
      },
    },
  };
}

export function dashboardSnapshot() {
  const data = snapshot();
  const empty = { ok: 0, total: 0, weight: 1, score: null };
  data.work.team.gmail = { total: 8, incoming: 8, outgoing: 0 };
  data.panels.day.team.kpi = {
    score: 0,
    coverage: 1,
    size: 1,
    items: {
      task: { ok: 0, total: 1, score: 0, weight: 3, points: 0 },
      response: empty,
      risk: empty,
      deal: empty,
    },
  };
  data.panels.day.team.overview = {
    count: 1,
    attention: [{ task: 7, rank: 1 }],
    active: null,
    planned: null,
    deals: null,
    events: [],
    trend: [],
    rejected: [],
    deviations: [7],
    violations: 1,
  };
  return data;
}
