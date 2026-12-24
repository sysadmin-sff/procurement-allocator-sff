import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { AppLayout } from './AppLayout';
import { authApi } from '../api/auth';
import { AuthContext } from '../auth/AuthContext';
import type { CurrentUser } from '../api/types';

vi.mock('../api/auth', () => ({
  authApi: { me: vi.fn(), logout: vi.fn() },
}));

const logoutMock = vi.mocked(authApi.logout);

const employee: CurrentUser = { id: 'u1', email: 'jane@screen-factory-florida.com', name: 'Jane Doe', role: 'employee', modules: ['procurement'] };
const admin: CurrentUser = { id: 'u2', email: 'admin@screen-factory-florida.com', name: 'Admin', role: 'admin', modules: ['procurement', 'users'] };

function renderLayout(user: CurrentUser, path = '/projects') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthContext.Provider value={user}>
        <Routes>
          <Route path="/login" element={<div>Страница входа</div>} />
          <Route element={<AppLayout />}>
            <Route path="/projects" element={<div>Список проектов</div>} />
            <Route path="/suppliers" element={<div>Поставщики-страница</div>} />
            <Route path="/users" element={<div>Страница пользователей</div>} />
            <Route path="/measurements" element={<div>Страница замеров</div>} />
          </Route>
        </Routes>
      </AuthContext.Provider>
    </MemoryRouter>,
  );
}

describe('AppLayout', () => {
  it('shows the current user name/email from context', () => {
    renderLayout({ id: 'u1', email: 'jane@screen-factory-florida.com', name: 'Jane Doe', role: 'employee', modules: ['procurement'] });

    expect(screen.getByText('Jane Doe')).toBeInTheDocument();
    expect(screen.getByText('jane@screen-factory-florida.com')).toBeInTheDocument();
  });

  it('logs out and redirects to /login on click', async () => {
    logoutMock.mockResolvedValue(undefined);
    const user = userEvent.setup();
    renderLayout({ id: 'u1', email: 'jane@screen-factory-florida.com', name: 'Jane Doe', role: 'employee', modules: ['procurement'] });

    await user.click(screen.getByRole('button', { name: /выйти/i }));

    expect(logoutMock).toHaveBeenCalled();
    expect(await screen.findByText('Страница входа')).toBeInTheDocument();
  });

  // ADR-0055: employee works with projects, suppliers, materials and templates;
  // All procurement screens are included.
  it('shows the employee set of nav links and hides admin-only ones for employee role', () => {
    renderLayout({ id: 'u1', email: 'jane@screen-factory-florida.com', name: 'Jane Doe', role: 'employee', modules: ['procurement'] });

    expect(screen.getByRole('link', { name: /проекты/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /поставщики/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /материалы/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /шаблоны/i })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /^цены$/i })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /категории/i })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /пользователи/i })).not.toBeInTheDocument();
  });

  it('shows every procurement link for admin role, users only in the user menu', async () => {
    const user = userEvent.setup();
    renderLayout(admin);

    for (const name of [/проекты/i, /поставщики/i, /материалы/i, /^цены$/i, /категории/i, /шаблоны/i]) {
      expect(screen.getByRole('link', { name })).toBeInTheDocument();
    }
    expect(screen.queryByRole('menuitem', { name: /пользователи/i })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /admin/i }));
    await user.click(screen.getByRole('menuitem', { name: /пользователи/i }));

    expect(await screen.findByText('Страница пользователей')).toBeInTheDocument();
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('closes the user menu on Escape and on outside click', async () => {
    const user = userEvent.setup();
    renderLayout(admin);
    const toggle = screen.getByRole('button', { name: /admin/i });

    await user.click(toggle);
    expect(screen.getByRole('menu')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();

    await user.click(toggle);
    await user.click(screen.getByText('Список проектов'));
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('has no user menu for employee — nothing to put in it', () => {
    renderLayout(employee);
    expect(screen.queryByRole('button', { name: /jane doe/i })).not.toBeInTheDocument();
  });

  it('keeps the logo without the «Закупки» suffix and puts «Закупки» in the top nav', () => {
    renderLayout(employee);
    const sections = screen.getByRole('navigation', { name: 'Разделы' });
    expect(within(sections).getByRole('link', { name: 'Закупки' })).toHaveAttribute('href', '/projects');
    expect(screen.queryByText(/·\s*Закупки/)).not.toBeInTheDocument();
  });

  it('marks «Закупки» active and keeps its subsections separate', () => {
    renderLayout(employee, '/suppliers');
    const sections = screen.getByRole('navigation', { name: 'Разделы' });
    expect(within(sections).getByRole('link', { name: 'Закупки' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('navigation', { name: 'Закупки' })).toBeInTheDocument();
    expect(within(sections).queryByRole('link',{name:'Проекты'})).not.toBeInTheDocument();
  });

  it.each(['/measurements', '/users'])('hides the procurement sub-nav on %s', (path) => {
    renderLayout(admin, path);
    expect(screen.queryByRole('navigation', { name: 'Закупки' })).not.toBeInTheDocument();
    const sections = screen.getByRole('navigation', { name: 'Разделы' });
    expect(within(sections).getByRole('link', { name: 'Закупки' })).not.toHaveAttribute('aria-current');
  });
});
