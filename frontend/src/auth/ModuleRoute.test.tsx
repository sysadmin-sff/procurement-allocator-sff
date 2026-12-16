import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { expect, it } from 'vitest';
import { AuthContext } from './AuthContext';
import { ModuleRoute } from './ModuleRoute';
import type { AppModule } from '../api/types';

function openProjects(modules: AppModule[]) {
  render(
    <MemoryRouter initialEntries={['/projects']}>
      <AuthContext.Provider value={{id: 'u', email: 'u@test', name: null, role: 'project_manager', modules}}>
        <Routes>
          <Route element={<ModuleRoute section="procurement" />}>
            <Route path="/projects" element={<div>Закупки</div>} />
          </Route>
          <Route path="/gantt" element={<div>Гант</div>} />
        </Routes>
      </AuthContext.Provider>
    </MemoryRouter>,
  );
}

it('redirects a direct procurement URL to Gantt', () => {
  openProjects(['gantt']);
  expect(screen.getByText('Гант')).toBeInTheDocument();
  expect(screen.queryByText('Закупки')).not.toBeInTheDocument();
});

it('shows an empty state before publication', () => {
  openProjects([]);
  expect(screen.getByRole('status')).toHaveTextContent('пока нет опубликованных разделов');
});
