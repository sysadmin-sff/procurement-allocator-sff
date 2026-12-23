import type { AssignableRole, UserRole } from '../../api/types';

export const roles: Record<UserRole, string> = {
  superadmin: 'Суперадминистратор · Создатель',
  admin: 'Администратор',
  employee: 'Закупки',
  accountant: 'Бухгалтер',
  project_manager: 'Менеджер проектов',
  gantt_viewer: 'Наблюдатель Ганта',
};

export const assignedRoles: AssignableRole[] = ['employee', 'accountant', 'project_manager', 'gantt_viewer', 'admin'];

export const descriptions: Record<AssignableRole, string> = {
  employee: 'Все разделы закупок и просмотр Ганта без редактирования.',
  gantt_viewer: 'Только просмотр графика Ганта, проблем и карточек работ с комментариями.',
  accountant: 'Замеры и полный доступ к аналитике монтажа.',
  project_manager: 'Редактирование графика Ганта, проблемы и управление бригадами.',
  admin: 'Все опубликованные разделы и управление пользователями.',
};
