import type { AppModule, CurrentUser } from '../api/types';
import { canAccessPayments, canEditGantt, canViewGanttHistory } from '../routes/gantt/access';

type Page = { to: string; label: string; active: boolean };
type Section = { module: AppModule; label: string; to: string; icon: string; pages: Page[] };

export function navigation(user: CurrentUser, pathname: string, search: string) {
  const path = pathname.toLowerCase().replace(/\/+$/, '');
  const under = (base: string) => path === base || path.startsWith(base + '/');
  const params = new URLSearchParams(search);
  const observing = params.get('tab') === 'observer';
  const analyzing = observing && params.get('analysis') === '1';
  const page = (to: string, label: string, active = path === to): Page => ({ to, label, active });
  const sections: Section[] = [
    {
      module: 'procurement',
      label: 'Закупки',
      to: '/projects',
      icon: 'M3 4h2l3 12h11l2-9H6 M10 20h.01 M18 20h.01',
      pages: [
        page('/projects', 'Проекты', under('/projects') || under('/orders')),
        page('/suppliers', 'Поставщики', under('/suppliers')),
        page('/materials', 'Материалы'),
        page('/prices', 'Цены', under('/prices') || under('/price-list-imports')),
        page('/categories', 'Категории'),
        page('/project-templates', 'Шаблоны'),
      ],
    },
    {
      module: 'measurements',
      label: 'Замеры',
      to: '/measurements',
      icon: 'M3 16 16 3l5 5L8 21z M7 12l2 2m1-5 3 3m0-6 2 2',
      pages: [
        page('/measurements' + search, 'Показатели', path === '/measurements'),
        page('/measurements/visits' + search, 'Выезды', path === '/measurements/visits'),
      ],
    },
    {
      module: 'gantt',
      label: 'Гант',
      to: '/gantt',
      icon: 'M3 4v16h18 M7 6h7m-4 5h9m-5 5h6',
      pages: [
        page('/gantt', 'График'),
        page('/gantt/problems', 'Проблемы'),
        ...(canEditGantt(user.role) ? [page('/gantt/crews', 'Бригады')] : []),
        ...(canViewGanttHistory(user.role) ? [page('/gantt/history', 'История')] : []),
        ...(user.role === 'admin' || user.role === 'superadmin'
          ? [page('/gantt/settings', 'Настройки')]
          : []),
      ],
    },
    ...(canAccessPayments(user.role) ? [{
      module: 'gantt' as const,
      label: 'Расписание оплат',
      to: '/gantt/payments',
      icon: 'M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z M3 10h18 M7 15h4',
      pages: [],
    }] : []),
    {
      module: 'installation',
      label: 'Аналитика монтажа',
      to: '/installation',
      icon: 'M4 20V10h3v10z M11 20V4h3v16z M18 20v-7h3v7z',
      pages: [
        page('/installation' + search, 'Дашборд', path === '/installation'),
        page('/installation/projects' + search, 'Проекты', path === '/installation/projects'),
        page('/installation/data' + search, 'Data', path === '/installation/data'),
      ],
    },
    {
      module: 'pm',
      label: 'Контроль PM',
      to: '/pm',
      icon: 'M9 5H5v16h14V5h-4 M9 3h6v4H9z M8 14l3 3 5-6',
      pages: [
        page('/pm', 'Показатели PM', path === '/pm' && !observing),
        ...(user.role === 'superadmin'
          ? [
              page('/pm?tab=observer', 'Наблюдатель', path === '/pm' && observing && !analyzing),
              page('/pm?tab=observer&analysis=1', 'ИИ-анализ', path === '/pm' && analyzing),
            ]
          : []),
      ],
    },
  ];
  const visible = sections.filter((s) => user.modules?.includes(s.module));
  const current = visible.find((s) => path === s.to || s.pages.some((p) => p.active));
  return { visible, current };
}
