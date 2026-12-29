import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { AppLayout } from './AppLayout';
import { AuthContext } from '../auth/AuthContext';
import type { CurrentUser } from '../api/types';

const employee: CurrentUser = {
  id: 'u1',
  email: 'jane@screen-factory-florida.com',
  name: 'Jane Doe',
  role: 'employee',
};

function renderLayout(path = '/projects', user = employee) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthContext.Provider value={user}>
        <Routes>
          <Route element={<AppLayout />}>
            <Route path="/projects" element={<div>Список проектов</div>} />
            <Route path="/gantt" element={<div>Экран Ганта</div>} />
          </Route>
        </Routes>
      </AuthContext.Provider>
    </MemoryRouter>,
  );
}

describe('AppLayout — Гант', () => {
  it('shows published sections in order', () => {
    renderLayout('/projects', { ...employee, role: 'admin', modules: ['procurement', 'measurements', 'gantt'] });
    const link = screen.getByRole('link', { name: 'Гант' });
    const measurements = screen.getByRole('link', { name: 'Замеры' });
    expect(measurements.compareDocumentPosition(link) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('shows PM control only when the backend grants the module', () => {
    renderLayout('/projects', { ...employee, role: 'admin', modules: ['procurement', 'users'] });
    expect(screen.queryByRole('link', { name: 'Контроль PM' })).not.toBeInTheDocument();
    renderLayout('/projects', { ...employee, role: 'superadmin', modules: ['procurement', 'pm'] });
    expect(screen.getByRole('link', { name: 'Контроль PM' })).toHaveAttribute('href', '/pm');
  });

  it('hides unpublished modules from admins', () => {
    renderLayout('/projects', { ...employee, role: 'admin', modules: ['procurement', 'users'] });
    expect(screen.queryByRole('link', {name: 'Гант'})).not.toBeInTheDocument();
    expect(screen.queryByRole('link', {name: /Аналитика/})).not.toBeInTheDocument();
  });

  it.each(['gantt_viewer', 'employee'] as const)('hides Gantt administration for %s', (role) => {
    renderLayout('/gantt', {
      ...employee, role, modules: role === 'employee' ? ['procurement', 'gantt'] : ['gantt'],
    });
    expect(screen.getByRole('link', { name: 'График' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Проблемы' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Бригады' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Расписание оплат' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Настройки' })).not.toBeInTheDocument();
    expect(!!screen.queryByRole('link', { name: 'Закупки' })).toBe(role === 'employee');
  });

  it.each(['admin', 'superadmin'] as const)('shows payments to %s', (role) => {
    renderLayout('/gantt', { ...employee, role, modules: ['gantt'] });
    expect(screen.getByRole('link', { name: 'Расписание оплат' })).toHaveAttribute('href', '/gantt/payments');
  });

  it('shows the payments link for a mapped PM without granting Gantt settings', () => {
    renderLayout('/gantt', { ...employee, role: 'project_manager', modules: ['gantt'], payment_pm_id: 10219178 });
    expect(screen.getByRole('link', { name: 'Расписание оплат' })).toHaveAttribute('href', '/gantt/payments');
    expect(screen.queryByRole('link', { name: 'Настройки' })).not.toBeInTheDocument();
  });

  it('shows the Gantt tabs for a project manager', async () => {
    renderLayout('/gantt', { ...employee, role: 'project_manager', modules: ['gantt'] });
    expect(screen.queryByRole('link', { name: 'Закупки' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Замеры' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Настройки' })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Бригады' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Расписание оплат' })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Проблемы' })).toBeInTheDocument();
    await screen.findByRole('link', { name: 'Гант' });
    const subnav = screen.getByRole('navigation', { name: 'Гант' });
    expect(subnav.previousElementSibling).toBe(screen.getByRole('banner'));
    expect(screen.getByRole('link', { name: 'График' })).toHaveAttribute('aria-current', 'page');
    expect(screen.queryByRole('navigation', { name: 'Закупки' })).not.toBeInTheDocument();
  });
});
