import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import userEvent from '@testing-library/user-event';
import { expect, it } from 'vitest';
import { AppLayout } from './AppLayout';
import { AuthContext } from '../auth/AuthContext';
import type { UserRole } from '../api/types';

function open(path: string, role: UserRole = 'superadmin') {
  render(
    <MemoryRouter initialEntries={[path]}>
      <AuthContext.Provider
        value={{
          id: '1',
          name: 'Owner',
          email: 'owner@example.com',
          role,
          modules: ['procurement', 'gantt', 'installation', 'pm', 'users', 'measurements'],
        }}
      >
        <AppLayout />
      </AuthContext.Provider>
    </MemoryRouter>,
  );
}
it.each([
  ['/pm', 'Контроль PM', 'Показатели PM'],
  ['/pm?tab=observer&pilot=1', 'Контроль PM', 'Наблюдатель'],
  ['/pm?tab=observer&analysis=1', 'Контроль PM', 'ИИ-анализ'],
  ['/gantt/settings', 'Гант', 'Настройки'],
  ['/installation/data?from=2026-12-10', 'Аналитика монтажа', 'Data'],
  ['/measurements/visits?from=2026-12-10', 'Замеры', 'Выезды'],
  ['/orders/123', 'Закупки', 'Проекты'],
  ['/price-list-imports/123', 'Закупки', 'Цены'],
  ['/projects/1/purchases', 'Закупки', 'Проекты'],
])('highlights exactly one section and one page on %s', (path, section, page) => {
  open(path);
  const primary = within(screen.getByRole('navigation', { name: 'Разделы' }));
  expect(primary.getByRole('link', { current: 'page' })).toHaveTextContent(section);
  expect(primary.getAllByRole('link')).toHaveLength(6);
  const secondary = within(screen.getByRole('navigation', { name: section }));
  expect(secondary.getByRole('link', { current: 'page' })).toHaveTextContent(page);
  if (section !== 'Закупки')
    expect(screen.queryByRole('link', { name: 'Поставщики' })).not.toBeInTheDocument();
});
it.each(['admin', 'superadmin'] as const)('opens payments as a standalone section for %s', async (role) => {
  open('/gantt', role);
  const primary = within(screen.getByRole('navigation', { name: 'Разделы' }));
  const payments = primary.getByRole('link', { name: 'Расписание оплат' });
  const gantt = within(screen.getByRole('navigation', { name: 'Гант' }));
  expect(gantt.queryByRole('link', { name: 'Расписание оплат' })).not.toBeInTheDocument();
  await userEvent.setup().click(payments);
  expect(primary.getByRole('link', { current: 'page' })).toBe(payments);
  expect(screen.getByLabelText('Перейти в раздел')).toHaveValue('/gantt/payments');
  expect(screen.getAllByRole('navigation')).toHaveLength(1);
  expect(document.title).toBe('Расписание оплат · Screen Factory Florida');
});
it('shows admin only the PM indicators page', () => {
  open('/pm', 'admin');
  const pages = within(screen.getByRole('navigation', { name: 'Контроль PM' }));
  expect(pages.getAllByRole('link').map((link) => link.textContent)).toEqual(['Показатели PM']);
});
it('preserves analytics filters within the section and clears them on module change', async () => {
  open('/installation?from=2026-12-10');
  const user = userEvent.setup();
  expect(screen.getByRole('link', { name: 'Проекты' })).toHaveAttribute(
    'href',
    '/installation/projects?from=2026-12-10',
  );
  await user.click(screen.getByRole('link', { name: 'Контроль PM' }));
  await user.click(screen.getByRole('link', { name: 'ИИ-анализ' }));
  expect(document.title).toBe('ИИ-анализ · Контроль PM · Screen Factory Florida');
  expect(screen.getByRole('link', { name: 'ИИ-анализ', current: 'page' })).toHaveAttribute(
    'href',
    '/pm?tab=observer&analysis=1',
  );
  expect(screen.queryByRole('link', { name: 'Дашборд' })).not.toBeInTheDocument();
});
