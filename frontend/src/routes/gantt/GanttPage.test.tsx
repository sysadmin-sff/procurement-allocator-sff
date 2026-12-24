import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, http } from '../../api/client';
import { ganttApi } from '../../api/gantt';
import type { CurrentUser } from '../../api/types';
import { AuthContext } from '../../auth/AuthContext';
import { GanttPage } from './GanttPage';
import { monthTimeline, workCard } from './fixtures';

vi.mock('../../api/gantt', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../api/gantt')>()),
  ganttApi: {
    access: vi.fn(),
    timeline: vi.fn(),
    work: vi.fn(),
    comments: vi.fn(),
    saveComments: vi.fn(),
    problems: vi.fn(),
    status: vi.fn(),
  },
}));

const timelineMock = vi.mocked(ganttApi.timeline);
const workMock = vi.mocked(ganttApi.work);

function LocationProbe() {
  const location = useLocation();
  return (
    <div data-testid="location">
      {location.pathname}
      {location.search}
    </div>
  );
}

function currentSearch() {
  const text = screen.getByTestId('location').textContent ?? '';
  return new URLSearchParams(text.split('?')[1] ?? '');
}

function renderPage(path = '/gantt', user: CurrentUser = {
  id: 'pm', email: 'pm@x.com', name: 'PM', role: 'project_manager',
}) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthContext.Provider value={user}>
        <Routes>
          <Route path="/gantt" element={<GanttPage />} />
          <Route path="/gantt/problems" element={<div>Список проблем</div>} />
        </Routes>
        <LocationProbe />
      </AuthContext.Provider>
    </MemoryRouter>,
  );
}

describe('GanttPage', () => {
  const proto = HTMLDialogElement.prototype;
  const { showModal, close } = proto;
  beforeAll(() => {
    proto.showModal = function () { this.setAttribute('open', ''); };
    proto.close = function () { this.removeAttribute('open'); };
  });
  afterAll(() => { Object.assign(proto, { showModal, close }); });
  beforeEach(() => {
    timelineMock.mockReset();
    workMock.mockReset();
    vi.mocked(ganttApi.comments).mockResolvedValue({ permit: 'P', mount: 'M', concrete: '' });
    vi.mocked(ganttApi.saveComments).mockReset();
    timelineMock.mockResolvedValue(monthTimeline());
  });

  it('shows the period label with crew-days and the freshness time', async () => {
    renderPage();

    expect(await screen.findByRole('heading', { name: /Декабрь 2026/ })).toHaveTextContent(
      '· 15 бригадо-дней',
    );
    // 15:42 UTC is 10:42 in New York.
    expect(screen.getByText(/обновлено 14\.12 10:42/)).toBeInTheDocument();
    expect(timelineMock).toHaveBeenCalledWith({ period: 'month' });
  });

  it('updates an open card when only materials change', async () => {
    const first = monthTimeline();
    const next = monthTimeline();
    first.sections[0].crews[0].bars[0].version = '2026-12-14T13:00:00Z';
    Object.assign(next.sections[0].crews[0].bars[0], {
      version: '2026-12-14T13:00:00Z', materials_status: 'Доставлено',
    });
    timelineMock.mockResolvedValueOnce(first).mockResolvedValue(next);
    workMock.mockResolvedValueOnce(workCard()).mockResolvedValue({
      ...workCard(), materials_status: 'Доставлено',
    });
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: '#4672' }));
    expect(await screen.findByText('Заказано')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Неделя' }));
    expect(await screen.findByText('Доставлено')).toBeInTheDocument();
  });

  it('switches the scale through the URL', async () => {
    renderPage('/gantt?anchor=2026-12-01');
    await screen.findByRole('heading', { name: /Декабрь 2026/ });

    await userEvent.click(screen.getByRole('button', { name: 'Неделя' }));

    expect(currentSearch().get('period')).toBe('week');
    await waitFor(() =>
      expect(timelineMock).toHaveBeenLastCalledWith({ period: 'week', anchor: '2026-12-01' }),
    );
  });

  it('steps the anchor by one period with ◀ and ▶, and Сегодня clears it', async () => {
    renderPage('/gantt?anchor=2026-12-10');
    await screen.findByRole('heading', { name: /Декабрь 2026/ });

    await userEvent.click(screen.getByRole('button', { name: 'Следующий период' }));
    expect(currentSearch().get('anchor')).toBe('2027-01-01');
    await waitFor(() =>
      expect(timelineMock).toHaveBeenLastCalledWith({ period: 'month', anchor: '2027-01-01' }),
    );

    await userEvent.click(screen.getByRole('button', { name: 'Предыдущий период' }));
    expect(currentSearch().get('anchor')).toBe('2026-11-01');

    await userEvent.click(screen.getByRole('button', { name: 'Сегодня' }));
    expect(currentSearch().has('anchor')).toBe(false);
  });

  it('does not step back past the start of tracking', async () => {
    timelineMock.mockResolvedValue({
      ...monthTimeline(),
      period: { kind: 'month', start: '2026-10-01', end: '2026-10-31', label: 'Октябрь 2026' },
    });
    renderPage('/gantt?anchor=2026-10-01');
    await screen.findByRole('heading', { name: /Октябрь 2026/ });

    expect(screen.getByRole('button', { name: 'Предыдущий период' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Следующий период' })).toBeEnabled();
  });

  it('ignores obsolete test filters in saved links', async () => {
    renderPage('/gantt?test=0');
    await screen.findByRole('button', { name: '#4690 доп 1' });
    expect(screen.queryByRole('checkbox', { name: 'Тестовые бригады' })).toBeNull();
    expect(timelineMock).toHaveBeenCalledWith({ period: 'month' });
  });

  it.each(['crew', 'plan'] as const)('confirms a horizontal move in a %s row', async (kind) => {
    const data = monthTimeline();
    const row = data.sections[0].crews[0];
    if (kind === 'plan') {
      Object.assign(row, { kind, id: 'plan-dop', name: 'ПЛАН (Д)' });
    }
    const version = '2026-12-14T13:00:00Z';
    Object.assign(row.bars[1], {
      movable: true, version, move_crew_ids: [row.id],
    });
    timelineMock.mockResolvedValue(data);
    const post = vi.spyOn(http, 'post').mockResolvedValue({ ok: true });
    try {
      const { container } = renderPage();
      const bar = await screen.findByRole('button', { name: '#4690 доп 1' });
      expect(bar).toHaveAttribute('draggable', 'true');
      const original = container.querySelector('[data-drop-day="' + row.bars[1].start + '"]')!;
      fireEvent.dragStart(bar, { dataTransfer: { setData: vi.fn() } });
      fireEvent.drop(original);
      fireEvent.dragEnd(bar);
      expect(screen.queryByRole('dialog')).toBeNull();
      expect(post).not.toHaveBeenCalled();
      const cells = container.querySelectorAll('[data-drop-day="2026-12-02"]');
      fireEvent.dragStart(bar, { dataTransfer: { setData: vi.fn() } });
      fireEvent.drop(cells[1]);
      expect(screen.queryByRole('dialog')).toBeNull();
      expect(post).not.toHaveBeenCalled();
      fireEvent.dragOver(cells[0]);
      expect(screen.getByRole('tooltip')).toHaveTextContent('Начало · 02.12.2026');
      expect(screen.getByRole('tooltip')).toHaveTextContent('02.12.2026 – 03.12.2026');
      expect(container.querySelectorAll('[data-range="true"]')).toHaveLength(2);
      fireEvent.drop(cells[0]);
      expect(post).not.toHaveBeenCalled();
      const dialog = screen.getByRole('dialog', { name: 'Перенести работу?' });
      expect(within(dialog).getByText('Отмена')).toHaveFocus();
      expect(dialog).toHaveTextContent('02.12.2026 – 03.12.2026');
      await userEvent.click(within(dialog).getByText('Перенести'));
      expect(post).toHaveBeenCalledWith('/gantt/works/w-4690-dop/move', {
        crew_id: row.id, start: '2026-12-02', version,
      });
      fireEvent.dragEnd(bar);
      await screen.findByText('Перенос подтверждён CRM');
    } finally {
      post.mockRestore();
    }
  });

  it('resizes at the right edge without changing crew or start', async () => {
    const data = monthTimeline();
    const version = '2026-12-14T13:00:00Z';
    Object.assign(data.sections[0].crews[0].bars[0], {
      movable: true, resizable: true, version, move_crew_ids: ['c-shamil', 'c-rory'],
    });
    timelineMock.mockResolvedValue(data);
    const post = vi.spyOn(http, 'post').mockResolvedValue({ ok: true });
    try {
      const { container } = renderPage();
      await screen.findByRole('button', { name: '#4672' });
      const handle = container.querySelector('[data-resize="w-4672"]')!;
      const cells = container.querySelectorAll('[data-drop-day="2026-12-03"]');
      fireEvent.dragStart(handle, { dataTransfer: { setData: vi.fn() } });
      fireEvent.drop(cells[1]);
      expect(post).not.toHaveBeenCalled();
      fireEvent.dragOver(cells[0]);
      expect(screen.getByRole('tooltip')).toHaveTextContent('Окончание · 03.12.2026');
      expect(container.querySelectorAll('[data-range="true"]')).toHaveLength(3);
      fireEvent.drop(cells[0]);
      await userEvent.click(within(screen.getByRole('dialog')).getByText('Сохранить'));
      expect(post).toHaveBeenCalledWith('/gantt/works/w-4672/move', {
        finish: '2026-12-03', version,
      });
      await screen.findByText('Длительность сохранена в CRM');
      expect(screen.queryByRole('tooltip')).toBeNull();
    } finally {
      post.mockRestore();
    }
  });

  it('changes days in the card only after confirmation', async () => {
    const data = monthTimeline();
    const version = '2026-12-14T13:00:00Z';
    Object.assign(data.sections[0].crews[0].bars[0], { resizable: true, version });
    timelineMock.mockResolvedValue(data);
    workMock.mockResolvedValue(workCard());
    const post = vi.spyOn(http, 'post').mockResolvedValue({ ok: true });
    try {
      renderPage();
      await userEvent.click(await screen.findByRole('button', { name: '#4672' }));
      const field = await screen.findByLabelText('Длительность, дней');
      await userEvent.click(screen.getByLabelText('Уменьшить на день'));
      expect(field).toHaveValue(4);
      await userEvent.click(screen.getByText('Сохранить в amoCRM'));
      await userEvent.click(screen.getByText('Отмена'));
      expect(post).not.toHaveBeenCalled();
      await userEvent.click(screen.getByLabelText('Увеличить на день'));
      await userEvent.click(screen.getByLabelText('Увеличить на день'));
      expect(field).toHaveValue(6);
      await userEvent.click(screen.getByText('Сохранить в amoCRM'));
      await userEvent.click(within(screen.getByRole('dialog')).getByText('Сохранить'));
      expect(post).toHaveBeenCalledWith('/gantt/works/w-4672/move', { days: 6, version });
    } finally {
      post.mockRestore();
    }
  });

  it('shows the CRM error and a link to the affected deal without retrying', async () => {
    const data = monthTimeline();
    Object.assign(data.sections[0].crews[0].bars[0], {
      resizable: true, version: '2026-12-14T13:00:00Z',
    });
    timelineMock.mockResolvedValue(data);
    workMock.mockResolvedValue(workCard());
    const post = vi.spyOn(http, 'post')
      .mockRejectedValueOnce(new ApiError(409, { detail: 'В CRM есть более свежие данные' }))
      .mockRejectedValueOnce(new ApiError(502, { detail: 'Нет ответа CRM' }))
      .mockResolvedValueOnce({ ok: true });
    try {
      renderPage();
      await userEvent.click(await screen.findByRole('button', { name: '#4672' }));
      await userEvent.click(await screen.findByLabelText('Увеличить на день'));
      await userEvent.click(screen.getByText('Сохранить в amoCRM'));
      const dialog = within(screen.getByRole('dialog'));
      expect(dialog.getByText(/6 дн./)).toBeInTheDocument();
      await userEvent.click(dialog.getByText('Сохранить'));
      expect(await dialog.findByRole('alert')).toHaveTextContent('В CRM есть более свежие данные');
      expect(dialog.getByRole('link')).toHaveAttribute('href', workCard().deal_url);
      await userEvent.click(dialog.getByText('Обновить Гант'));
      expect(await dialog.findByRole('alert')).toHaveTextContent('Нет ответа CRM');
      const calls = timelineMock.mock.calls.length;
      await userEvent.click(dialog.getByText('Обновить Гант'));
      expect(post.mock.calls.map(([url]) => url)).toEqual([
        '/gantt/works/w-4672/move', '/gantt/works/w-4672/refresh', '/gantt/works/w-4672/refresh',
      ]);
      await waitFor(() => expect(timelineMock.mock.calls.length).toBeGreaterThan(calls));
      expect(screen.queryByRole('dialog')).toBeNull();
    } finally {
      post.mockRestore();
    }
  });

  it('passes filters from the URL to the API', async () => {
    renderPage('/gantt?section=s-mount&group=g-dop&region=Miami&type=dop&test=0');

    await screen.findByRole('heading', { name: /Декабрь 2026/ });
    expect(timelineMock).toHaveBeenCalledWith({
      period: 'month',
      section_id: ['s-mount'],
      group_id: ['g-dop'],
      region: ['Miami'],
      work_type: 'dop',
    });
  });

  it('sets a filter from the toolbar', async () => {
    renderPage();
    await screen.findByRole('heading', { name: /Декабрь 2026/ });

    await userEvent.selectOptions(screen.getByLabelText('Регион'), 'Tampa');

    expect(currentSearch().getAll('region')).toEqual(['Tampa']);
  });

  it('opens the work card with a link to amoCRM on a bar click', async () => {
    workMock.mockResolvedValue(workCard());
    renderPage();

    await userEvent.click(await screen.findByRole('button', { name: '#4672' }));

    const card = await screen.findByRole('complementary', { name: 'Работа #4672' });
    expect(workMock).toHaveBeenCalledWith('w-4672');
    const link = await within(card).findByRole('link', { name: /Открыть в amoCRM/ });
    expect(link).toHaveAttribute('href', 'https://screenfactory.amocrm.ru/leads/detail/4672');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener');
    expect(within(card).getByText('Монтаж › Назначен')).toBeInTheDocument();

    await userEvent.click(within(card).getByRole('button', { name: 'Закрыть' }));
    expect(screen.queryByRole('complementary')).not.toBeInTheDocument();
  });

  it.each(['gantt_viewer', 'employee'] as const)('shows today and read-only comments for %s', async (role) => {
    workMock.mockResolvedValue(workCard());
    renderPage('/gantt', { id: 'v', email: 'v@x.com', name: 'V', role });
    expect(await screen.findByRole('columnheader', { current: 'date' })).toHaveAttribute('data-date', '2026-12-14');
    await userEvent.click(screen.getByRole('button', { name: '#4672' }));
    expect(await screen.findByLabelText('Комментарий (Permit)')).toHaveAttribute('readonly');
    expect(screen.getByLabelText('Комментарий (монтаж)')).toHaveAttribute('readonly');
    expect(screen.getByLabelText('Комментарий (бетон)')).toHaveAttribute('readonly');
  });

  it('edits only changed deal comments and preserves a draft after a conflict', async () => {
    workMock.mockResolvedValue(workCard());
    vi.mocked(ganttApi.saveComments).mockRejectedValueOnce(new ApiError(409, { detail: 'Конфликт' }))
      .mockResolvedValue({ permit: 'P', mount: 'M', concrete: 'Две\nстроки' });
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: '#4672' }));
    expect(await screen.findByLabelText('Комментарий (Permit)')).toHaveValue('P');
    expect(screen.getByLabelText('Комментарий (монтаж)')).toHaveValue('M');
    const field = screen.getByLabelText('Комментарий (бетон)');
    fireEvent.change(field, { target: { value: 'Две\nстроки' } });
    const save = screen.getByRole('button', { name: 'Сохранить комментарии в amoCRM' });
    await userEvent.click(save);
    expect(await screen.findByRole('alert')).toHaveTextContent('Конфликт');
    expect(field).toHaveValue('Две\nстроки');
    expect(ganttApi.saveComments).toHaveBeenCalledWith('w-4672', {
      concrete: { before: '', after: 'Две\nстроки' },
    });
    await userEvent.click(save);
    await screen.findByText('Комментарии сохранены в amoCRM');
    expect(save).not.toBeInTheDocument();
  });

  it('highlights search matches', async () => {
    renderPage();
    await screen.findByRole('button', { name: '#4672' });

    fireEvent.change(screen.getByRole('searchbox', { name: 'Поиск по номеру' }), {
      target: { value: '4690' },
    });

    expect(screen.getByRole('button', { name: '#4690 доп 1' })).toHaveAttribute('data-match', 'true');
    expect(screen.getByRole('button', { name: '#4672' })).toHaveAttribute('data-dim', 'true');
    expect(currentSearch().get('q')).toBe('4690');
  });

  it('links the problems badge to the problems list', async () => {
    renderPage();

    const badge = await screen.findByRole('link', { name: 'Проблемы: 3' });
    expect(badge).toHaveAttribute('href', '/gantt/problems');
  });

  it('links to the settings for an admin only', async () => {
    const { unmount } = renderPage('/gantt', { id: 'a', email: 'a@x.com', name: 'A', role: 'admin' });
    expect(await screen.findByRole('link', { name: 'Настройки' })).toHaveAttribute('href', '/gantt/settings');
    unmount();

    renderPage('/gantt', { id: 'e', email: 'e@x.com', name: 'E', role: 'employee' });
    await screen.findByRole('heading', { name: /Декабрь 2026/ });
    expect(screen.queryByRole('link', { name: 'Настройки' })).not.toBeInTheDocument();
  });

  it('explains a switched-off module', async () => {
    timelineMock.mockRejectedValue(new ApiError(404, { detail: 'Not Found' }));
    renderPage();

    expect(await screen.findByText('Раздел «Гант» выключен')).toBeInTheDocument();
  });
});
