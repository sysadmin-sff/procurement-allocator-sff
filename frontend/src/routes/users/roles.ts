import type { AssignableRole, UserRole } from '../../api/types';

export const roles: Record<UserRole, string> = {
  superadmin: 'Суперадминистратор · Создатель',
  admin: 'Администратор',
  employee: 'Закупки',
  accountant: 'Бухгалтер',
  project_manager: 'Менеджер проектов',
};

export const assignedRoles: AssignableRole[] = ['employee', 'accountant', 'project_manager', 'admin'];

export const descriptions: Record<AssignableRole, string> = {
  employee: 'Все разделы закупок, включая цены, категории и шаблоны.',
  accountant: 'Замеры и полный доступ к аналитике монтажа.',
  project_manager: 'Редактирование графика Ганта, проблемы и управление бригадами.',
  admin: 'Все опубликованные разделы и управление пользователями.',
};
