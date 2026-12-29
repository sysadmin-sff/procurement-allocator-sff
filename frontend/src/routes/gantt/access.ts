import type { CurrentUser, UserRole } from '../../api/types';

export function canEditGantt(role: UserRole) {
  return role === 'project_manager' || role === 'admin' || role === 'superadmin';
}

export function canAccessPayments({ role, payment_pm_id }: CurrentUser) {
  return (
    role === 'admin' || role === 'superadmin' || (role === 'project_manager' && payment_pm_id != null)
  );
}

export function canViewGanttHistory(role: UserRole) {
  return role === 'admin' || role === 'superadmin';
}
