import type { GanttBar, GanttDay, GanttTimeline, GanttWorkCard } from '../../api/gantt';

const WEEKDAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];

/** Days of December 2026 (1 Dec is a Tuesday); today is 14 Dec. */
export function decemberDays(today = 14): GanttDay[] {
  return Array.from({ length: 31 }, (_, index) => {
    const weekday = (index + 1) % 7; // 0 = Monday
    return {
      date: `2026-12-${String(index + 1).padStart(2, '0')}`,
      day: index + 1,
      weekday: WEEKDAYS[weekday],
      is_weekend: weekday >= 5,
      is_day_off: false,
      is_today: index + 1 === today,
    };
  });
}

export function bar(patch: Partial<GanttBar> = {}): GanttBar {
  return {
    responsible_id: 101,
    deal_statuses: ['Назначено', null],
    work_id: 'w-4672',
    lead_id: 4672,
    label: '#4672',
    kind: 'mount',
    lane: 0,
    col_start: 0,
    col_end: 4,
    start: '2026-12-01',
    finish: '2026-12-05',
    days: 5,
    cut_left: false,
    cut_right: false,
    overlap: false,
    group_id: 'g-assigned',
    bg: '#43A047',
    fg: '#FFFFFF',
    status: 'Назначено',
    comment: null,
    materials_status: 'Заказано',
    deal_url: 'https://screenfactory.amocrm.ru/leads/detail/4672',
    ...patch,
  };
}

export function monthTimeline(): GanttTimeline {
  return {
    period: { kind: 'month', start: '2026-12-01', end: '2026-12-31', label: 'Декабрь 2026' },
    days: decemberDays(),
    sections: [
      {
        id: 's-mount',
        name: 'Монтаж',
        crews: [
          {
            id: 'c-shamil',
            name: 'Бригада 1 - Шамиль',
            kind: 'crew',
            needs_review: false,
            lanes: 2,
            busy_days: 12,
            bars: [
              bar(),
              bar({
                work_id: 'w-4690-dop',
                lead_id: 4690,
                label: '#4690 доп 1',
                kind: 'dop_mount',
                lane: 1,
                col_start: 2,
                col_end: 3,
                start: '2026-12-03',
                finish: '2026-12-04',
                days: 2,
                comment: 'Докрутить',
                status: 'Доп работы',
                bg: '#1E88E5',
                materials_status: null,
                deal_url: 'https://screenfactory.amocrm.ru/leads/detail/4690',
              }),
            ],
          },
          {
            id: 'c-rory',
            name: 'Рори',
            kind: 'crew',
            needs_review: true,
            lanes: 0,
            busy_days: 0,
            bars: [],
          },
        ],
      },
      {
        id: null,
        name: 'Нет в справочнике',
        crews: [
          {
            id: 'c-jose',
            name: 'Хосе',
            kind: 'crew',
            needs_review: false,
            lanes: 1,
            busy_days: 3,
            bars: [
              bar({
                work_id: 'w-4829',
                lead_id: 4829,
                label: '#4829',
                col_start: 29,
                col_end: 30,
                start: '2026-12-30',
                finish: '2027-01-02',
                days: 4,
                cut_right: true,
                deal_url: 'https://screenfactory.amocrm.ru/leads/detail/4829',
              }),
            ],
          },
        ],
      },
    ],
    per_day: [1, 1, 2, 2, 1, ...Array.from({ length: 24 }, () => 0), 1, 1],
    period_crew_days: 15,
    legend: [
      { group_id: 'g-assigned', name: 'Назначено', bg: '#43A047', fg: '#FFFFFF' },
      { group_id: 'g-dop', name: 'Доп. работы', bg: '#1E88E5', fg: '#FFFFFF' },
    ],
    show_overlaps: false,
    regions: ['Miami', 'Tampa'],
    responsibles: [{ id: 101, name: 'Джеки' }, { id: 102, name: 'Ренат' }],
    synced_at: '2026-12-14T15:42:00Z',
    problems_count: 3,
    track_from: '2026-10-01',
  };
}

export function workCard(patch: Partial<GanttWorkCard> = {}): GanttWorkCard {
  return {
    work_id: 'w-4672',
    lead_id: 4672,
    label: '#4672',
    kind: 'mount',
    start: '2026-12-01',
    finish: '2026-12-05',
    days: 5,
    status: 'Назначено',
    responsible_name: 'Джеки',
    mount_status: { label: 'Назначено', bg: '#43A047', fg: '#FFFFFF' },
    concrete_status: { label: null, bg: '#B0BEC5', fg: '#263238' },
    group_name: 'Назначено',
    bg: '#43A047',
    fg: '#FFFFFF',
    comment: null,
    materials_status: 'Заказано',
    deal_name: 'Smith — screen room',
    deal_number: '#4672',
    stage: 'Монтаж › Назначен',
    region: 'Miami',
    crew_name: 'Бригада 1 - Шамиль',
    flags: [],
    deal_url: 'https://screenfactory.amocrm.ru/leads/detail/4672',
    ...patch,
  };
}
