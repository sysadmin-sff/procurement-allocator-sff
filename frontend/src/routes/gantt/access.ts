import type { UserRole } from '../../api/types';

export function canEditGantt(role: UserRole) {
  return role === 'project_manager' || role === 'admin' || role === 'superadmin';
}

export function canAccessPayments(role: UserRole) {
  return role === 'admin' || role === 'superadmin';
}

export function canViewGanttHistory(role: UserRole) {
  return role === 'admin' || role === 'superadmin';
}
