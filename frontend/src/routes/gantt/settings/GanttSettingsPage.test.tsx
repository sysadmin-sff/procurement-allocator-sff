import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ganttSettingsApi, type GanttSettings } from '../../../api/gantt';
import type { CurrentUser } from '../../../api/types';
import { AuthContext } from '../../../auth/AuthContext';
import { ModuleRoute } from '../../../auth/ModuleRoute';
import { GanttSettingsPage } from './GanttSettingsPage';

vi.mock('../../../api/gantt', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../../api/gantt')>()),
  ganttApi: { status: vi.fn().mockResolvedValue({ last_sync_at: null, streams: [], recent: [] }) },
  ganttSettingsApi: {
    get: vi.fn(),
    getCrews: vi.fn(),
    orderCrews: vi.fn(),
    patchCrew: vi.fn(),
    createSection: vi.fn(),
    patchSection: vi.fn(),
    deleteSection: vi.fn(),
    createGroup: vi.fn(),
    patchGroup: vi.fn(),
    deleteGroup: vi.fn(),
    putMembers: vi.fn(),
    patchGeneral: vi.fn(),
  },
}));

const api = vi.mocked(ganttSettingsApi);

const admin: CurrentUser = { id: 'a', email: 'a@x.com', name: 'Admin', role: 'admin', modules: ['gantt'] };
const employee: CurrentUser = { id: 'e', email: 'e@x.com', name: 'Emp', role: 'employee', modules: ['procurement'] };

function settings(): GanttSettings {
  return {
    sections: [
      { id: 's-concrete', name: 'Бетон', sort: 1, key: 'concrete' },
      { id: 's-mount', name: 'Монтаж', sort: 2, key: 'mount' },
      { id: 's-paint', name: 'Покраска', sort: 3, key: null },
    ],
    crews: [
      crew('c-plan', 'ПЛАН (Б)', 's-concrete', 1, { kind: 'plan', plan_for: 'concrete' }),
      crew('c-1', 'Бригада 1', 's-mount', 2),
      crew('c-2', 'Бригада 2', 's-mount', 3, { needs_review: true }),
    ],
    groups: [
      {
        id: 'g-assigned',
        name: 'Назначено',
        bg: '#43A047',
        fg: '#FFFFFF',
        sort: 1,
        role: 'normal',
        hide_on_gantt: false,
        show_in_legend: true,
        members: [{ status_norm: 'утвержден', status_label: 'Утверждён' }],
      },
      {
        id: 'g-empty',
        name: 'Без статуса',
        bg: '#B0BEC5',
        fg: '#263238',
        sort: 2,
        role: 'empty',
        hide_on_gantt: false,
        show_in_legend: true,
        members: [],
      },
    ],
    general: { show_overlaps: false, no_concrete_values: ['Сами'], track_from: '2026-10-01' },
    status_values: [
      { field_id: 1, enum_id: 901, label: 'Утверждён', missing_since: null },
      { field_id: 1, enum_id: 902, label: 'Инспекция не пройдена', missing_since: null },
    ],
  };
}

function crew(
  id: string,
  name: string,
  section_id: string | null,
  sort: number,
  patch: Partial<GanttSettings['crews'][number]> = {},
): GanttSettings['crews'][number] {
  return {
    id,
    name,
    section_id,
    sort,
    kind: 'crew',
    plan_for: null,
    hidden: false,
    needs_review: false,
    bindings: [{ field_id: 533143, enum_id: sort, amo_label: name, missing_since: null }],
    ...patch,
  };
}

function renderPage(user: CurrentUser = admin, path = '/gantt/settings') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthContext.Provider value={user}>
        <Routes>
          <Route element={<ModuleRoute section="gantt" />}>
            <Route path="/gantt" element={<div>График</div>} />
            <Route path="/gantt/crews" element={<GanttSettingsPage crewsOnly />} />
            <Route path="/gantt/settings" element={<GanttSettingsPage />} />
          </Route>
          <Route path="/projects" element={<div>Список проектов</div>} />
        </Routes>
      </AuthContext.Provider>
    </MemoryRouter>,
  );
}

const dataTransfer = () => ({ setData: vi.fn(), getData: vi.fn(), effectAllowed: '', dropEffect: '' });

describe('GanttSettingsPage', () => {
  beforeEach(() => {
    for (const fn of Object.values(api)) fn.mockReset();
    api.get.mockResolvedValue(settings());
    api.orderCrews.mockResolvedValue([]);
    api.patchGroup.mockResolvedValue(settings().groups[0]);
    api.patchCrew.mockResolvedValue(settings().crews[2]);
  });

  it('limits a manager to the crew directory even via a direct settings URL', async () => {
    const manager = { ...admin, role: 'project_manager' as const, modules: ['gantt' as const] };
    const { unmount } = renderPage(manager);
    await screen.findByText('График');
    unmount();
    const { sections, crews } = settings();
    api.getCrews.mockResolvedValue({ sections, crews });
    renderPage(manager, '/gantt/crews');
    await screen.findByRole('row', { name: /Бригада 2/ });
    expect(screen.queryByRole('tablist')).toBeNull();
    expect(api.get).not.toHaveBeenCalled();
  });

  it('sends the new crew order after a drag and drop', async () => {
    renderPage();

    const dragged = await screen.findByRole('row', { name: /Бригада 2/ });
    const target = screen.getByRole('row', { name: /Бригада 1/ });
    fireEvent.dragStart(dragged, { dataTransfer: dataTransfer() });
    fireEvent.dragOver(target, { dataTransfer: dataTransfer() });
    fireEvent.drop(target, { dataTransfer: dataTransfer() });

    await waitFor(() =>
      expect(api.orderCrews).toHaveBeenCalledWith([
        { id: 'c-plan', section_id: 's-concrete', sort: 1 },
        { id: 'c-2', section_id: 's-mount', sort: 2 },
        { id: 'c-1', section_id: 's-mount', sort: 3 },
      ]),
    );
  });

  it('moves a crew into another section by dropping it on the section', async () => {
    renderPage();

    const dragged = await screen.findByRole('row', { name: /Бригада 1/ });
    fireEvent.dragStart(dragged, { dataTransfer: dataTransfer() });
    fireEvent.drop(screen.getByRole('rowgroup', { name: 'Бетон' }), { dataTransfer: dataTransfer() });

    await waitFor(() =>
      expect(api.orderCrews).toHaveBeenCalledWith([
        { id: 'c-plan', section_id: 's-concrete', sort: 1 },
        { id: 'c-1', section_id: 's-concrete', sort: 2 },
        { id: 'c-2', section_id: 's-mount', sort: 3 },
      ]),
    );
  });

  it('accepts and hides a crew without a test toggle', async () => {
    renderPage();

    const row = await screen.findByRole('row', { name: /Бригада 2/ });
    await userEvent.click(within(row).getByRole('button', { name: 'Принять' }));
    expect(api.patchCrew).toHaveBeenCalledWith('c-2', { needs_review: false });

    expect(screen.queryByRole('checkbox', { name: 'Тестовая' })).toBeNull();
    await userEvent.click(within(row).getByRole('checkbox', { name: 'Скрыта' }));
    expect(api.patchCrew).toHaveBeenCalledWith('c-2', { hidden: true });
  });

  it('sends a PATCH when a group colour changes', async () => {
    renderPage();
    await userEvent.click(await screen.findByRole('tab', { name: 'Статусы' }));

    const group = screen.getByRole('group', { name: 'Назначено' });
    fireEvent.change(within(group).getByLabelText('Фон'), { target: { value: '#010203' } });

    await waitFor(() => expect(api.patchGroup).toHaveBeenCalledWith('g-assigned', { bg: '#010203' }));
    expect(within(group).getByText('#4690')).toHaveStyle({ background: '#010203' });
  });

  it('lists amo statuses no group knows and adds one to a group', async () => {
    api.putMembers.mockResolvedValue(settings().groups[0]);
    renderPage();
    await userEvent.click(await screen.findByRole('tab', { name: 'Статусы' }));

    const fresh = screen.getByRole('region', { name: 'Новые статусы из amo' });
    expect(within(fresh).getByText('Инспекция не пройдена')).toBeInTheDocument();
    expect(within(fresh).queryByText('Утверждён')).not.toBeInTheDocument();

    await userEvent.selectOptions(within(fresh).getByRole('combobox'), 'g-assigned');

    expect(api.putMembers).toHaveBeenCalledWith('g-assigned', ['Утверждён', 'Инспекция не пройдена']);
  });

  it('does not offer deletion of a service group', async () => {
    renderPage();
    await userEvent.click(await screen.findByRole('tab', { name: 'Статусы' }));

    const service = screen.getByRole('group', { name: 'Без статуса' });
    expect(within(service).queryByRole('button', { name: 'Удалить группу' })).not.toBeInTheDocument();
    const normal = screen.getByRole('group', { name: 'Назначено' });
    expect(within(normal).getByRole('button', { name: 'Удалить группу' })).toBeInTheDocument();
  });

  it('explains that the no-concrete list applies after the next sync', async () => {
    api.patchGeneral.mockResolvedValue({
      show_overlaps: false,
      no_concrete_values: ['Сами', 'Клиент'],
      track_from: '2026-10-01',
      applies_after_sync: true,
    });
    renderPage();
    await userEvent.click(await screen.findByRole('tab', { name: 'Общие' }));

    const textarea = screen.getByLabelText(/Значения «нет бетона»/);
    await userEvent.clear(textarea);
    await userEvent.type(textarea, 'Сами{enter}Клиент');
    await userEvent.click(screen.getByRole('button', { name: 'Сохранить' }));

    expect(api.patchGeneral).toHaveBeenCalledWith({ no_concrete_values: ['Сами', 'Клиент'] });
    expect(await screen.findByText(/со следующей синхронизации/)).toBeInTheDocument();
  });

  it('saves the start of tracking as the first day of the chosen month', async () => {
    api.patchGeneral.mockResolvedValue({
      show_overlaps: false,
      no_concrete_values: ['Сами'],
      track_from: '2026-11-01',
      applies_after_sync: false,
    });
    renderPage();
    await userEvent.click(await screen.findByRole('tab', { name: 'Общие' }));

    const month = screen.getByLabelText(/Начало учёта/);
    expect(month).toHaveValue('2026-10');
    fireEvent.change(month, { target: { value: '2026-11' } });

    expect(api.patchGeneral).toHaveBeenCalledWith({ track_from: '2026-11-01' });
    expect(await screen.findByText('Сохранено.')).toBeInTheDocument();
    expect(month).toHaveValue('2026-11');
  });

  it('offers deletion only for an empty section the sync does not fill', async () => {
    renderPage();
    await userEvent.click(await screen.findByRole('tab', { name: 'Секции' }));

    expect(
      within(screen.getByRole('group', { name: 'Бетон' })).queryByRole('button', { name: 'Удалить' }),
    ).not.toBeInTheDocument();
    await userEvent.click(
      within(screen.getByRole('group', { name: 'Покраска' })).getByRole('button', { name: 'Удалить' }),
    );
    expect(api.deleteSection).toHaveBeenCalledWith('s-paint');
  });

  it('sends an employee away', () => {
    renderPage(employee);

    expect(screen.getByText('Список проектов')).toBeInTheDocument();
    expect(api.get).not.toHaveBeenCalled();
  });
});
