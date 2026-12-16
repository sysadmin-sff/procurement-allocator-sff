import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import { AppLayout } from './AppLayout';
import { AuthContext } from '../auth/AuthContext';

it('shows measurements and installation only for accounting', () => {
  render(
    <MemoryRouter initialEntries={['/installation']}>
      <AuthContext.Provider value={{ id: 'u', email: 'a@test', name: null, role: 'accountant',
        modules: ['measurements', 'installation'] }}>
        <AppLayout />
      </AuthContext.Provider>
    </MemoryRouter>,
  );
  expect(screen.getByRole('link', {name: 'Замеры'})).toHaveAttribute('href', '/measurements');
  expect(screen.getByRole('link', {name: 'Дашборд'})).toHaveAttribute('href', '/installation');
  expect(screen.queryByRole('link', {name: 'Гант'})).not.toBeInTheDocument();
  expect(screen.queryByRole('link', {name: 'Закупки'})).not.toBeInTheDocument();
});
