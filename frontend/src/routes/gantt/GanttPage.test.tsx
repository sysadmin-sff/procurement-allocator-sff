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
    setDayOff: vi.fn(),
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
    vi.mocked(ganttApi.setDayOff).mockReset();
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

  it('marks and removes a weekday without moving work', async () => {
    const marked = monthTimeline();
    marked.days[1].is_day_off = true;
    timelineMock.mockResolvedValueOnce(monthTimeline()).mockResolvedValueOnce(marked);
    const save = vi.mocked(ganttApi.setDayOff).mockResolvedValue({ marked: true });
    const { container } = renderPage();
    const toggle = await screen.findByRole('button', { name: 'Выходной 02.12.2026' });
    expect(screen.queryByRole('button', { name: 'Выходной 05.12.2026' })).toBeNull();
    await userEvent.click(toggle);
    expect(save).toHaveBeenCalledWith('2026-12-02', true);
    await waitFor(() => expect(toggle).toHaveAttribute('aria-pressed', 'true'));
    expect(container.querySelector('[data-drop-day="2026-12-02"]')?.className).toMatch(/weekend/);
    save.mockResolvedValue({ marked: false });
    await userEvent.click(toggle);
    expect(save).toHaveBeenLastCalledWith('2026-12-02', false);
    await waitFor(() => expect(toggle).toHaveAttribute('aria-pressed', 'false'));
    expect(container.querySelector('[data-drop-day="2026-12-02"]')?.className).not.toMatch(/weekend/);
  });

  it('keeps a weekday unchanged when saving fails', async () => {
    vi.mocked(ganttApi.setDayOff).mockRejectedValueOnce(new ApiError(403, { detail: 'Нет прав' }));
    renderPage();
    const toggle = await screen.findByRole('button', { name: 'Выходной 02.12.2026' });
    await userEvent.click(toggle);
    expect(await screen.findByRole('alert')).toHaveTextContent('Нет прав');
    expect(toggle).toHaveAttribute('aria-pressed', 'false');
  });

  it('updates both read-only deal statuses on an extra work when only concrete changes', async () => {
    const first = monthTimeline();
    const next = monthTimeline();
    next.sections[0].crews[0].bars[1].deal_statuses = ['Назначено', 'Дата согласована'];
    timelineMock.mockResolvedValueOnce(first).mockResolvedValue(next);
    const extra = workCard({ kind: 'dop_mount', status: 'Доп работы' });
    workMock.mockResolvedValueOnce(extra).mockResolvedValue({
      ...extra, concrete_status: { label: 'Дата согласована', bg: '#43A047', fg: '#FFFFFF' },
    });
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: '#4690 доп 1' }));
    const card = within(screen.getByRole('complementary'));
    expect(await card.findByText('Статус монтажа')).toBeInTheDocument();
    expect(card.getByText('Статус бетона')).toBeInTheDocument();
    expect(card.getByText('Назначено')).toBeInTheDocument();
    expect(card.getByText('Не указан')).toBeInTheDocument();
    expect(card.getByText('Доп работы')).toBeInTheDocument();
    expect(card.queryByRole('combobox')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Неделя' }));
    expect(await card.findByText('Дата согласована')).toBeInTheDocument();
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

  it('disables installation when the deal only has concrete work', async () => {
    timelineMock.mockResolvedValue(monthTimeline());
    workMock.mockResolvedValue(workCard({
      kind: 'concrete', version: '2026-12-14T13:00:00Z',
      extra_options: [{ extra: 'dop_concrete', slot: 1, crews: {} }],
    }));
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: '#4672' }));
    await userEvent.click(await screen.findByText('Создать доп. работу'));
    const form = within(screen.getByRole('dialog'));
    expect(form.getByLabelText('Вид работы')).toHaveValue('dop_concrete');
    expect(form.getByRole('option', { name: 'Монтаж · нет основной работы' })).toBeDisabled();
  });

  it('creates rescheduled work from its own dialog without editing the main crew', async () => {
    timelineMock.mockResolvedValue(monthTimeline());
    const version = '2026-12-14T13:00:00Z';
    workMock.mockResolvedValue(workCard({ version, extra_options: [
      { extra: 'dop_mount', slot: null, crews: {} },
      { extra: 'shift_mount', slot: 2, crews: {} },
    ] }));
    const post = vi.spyOn(http, 'post').mockResolvedValue({ ok: true });
    try {
      renderPage();
      await userEvent.click(await screen.findByRole('button', { name: '#4672' }));
      await userEvent.click(await screen.findByText('Создать работу по переносу'));
      const form = within(screen.getByRole('dialog', { name: 'Новая работа по переносу' }));
      expect(form.getByLabelText('Вид работы')).toHaveValue('shift_mount');
      expect(form.getByRole('option', { name: 'Бетон · нет основной работы' })).toBeDisabled();
      expect(form.queryByLabelText('Бригада')).toBeNull();
      fireEvent.change(form.getByLabelText('Начало'), { target: { value: '2026-12-22' } });
      await userEvent.type(form.getByLabelText('Комментарий к переносу'), 'Дождь');
      await userEvent.click(form.getByText('Создать в amoCRM'));
      expect(post).toHaveBeenCalledWith('/gantt/works/w-4672/move', {
        version, extra: 'shift_mount', slot: 2, start: '2026-12-22', days: 1, crew_id: null, comment: 'Дождь',
      });
      expect(await screen.findByText(/Работа по переносу создана/)).toBeInTheDocument();
    } finally {
      post.mockRestore();
    }
  });

  it('creates an extra job in the offered slot and resets the crew when switching types', async () => {
    timelineMock.mockResolvedValue(monthTimeline());
    const version = '2026-12-14T13:00:00Z';
    workMock.mockResolvedValue(workCard({ version, extra_options: [
      { extra: 'dop_mount', slot: 2, crews: { a: 'Alpha' } },
      { extra: 'dop_concrete', slot: 1, crews: {} },
    ] }));
    const post = vi.spyOn(http, 'post').mockResolvedValue({ ok: true });
    try {
      renderPage();
      await userEvent.click(await screen.findByRole('button', { name: '#4672' }));
      await userEvent.click(await screen.findByText('Создать доп. работу'));
      const form = within(screen.getByRole('dialog'));
      expect(form.getByLabelText('Бригада')).toHaveValue('');
      await userEvent.selectOptions(form.getByLabelText('Бригада'), 'a');
      await userEvent.selectOptions(form.getByLabelText('Вид работы'), 'dop_concrete');
      expect(form.getByLabelText('Бригада')).toHaveValue('');
      fireEvent.change(form.getByLabelText('Начало'), { target: { value: '2026-12-21' } });
      await userEvent.click(form.getByText('Создать в amoCRM'));
      expect(post).toHaveBeenCalledWith('/gantt/works/w-4672/move', {
        version, extra: 'dop_concrete', slot: 1, start: '2026-12-21', days: 1, crew_id: null,
      });
      expect(await screen.findByText(/Допработа создана/)).toBeInTheDocument();
      expect(workMock).toHaveBeenCalledTimes(2);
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

  it('filters by responsible user ID, keeps the region and can reset the owner', async () => {
    renderPage('/gantt?region=Miami');
    const owner = await screen.findByRole('combobox', { name: 'Ответственный' });
    await userEvent.selectOptions(owner, '102');
    expect(currentSearch().get('responsible')).toBe('102');
    await waitFor(() => expect(timelineMock).toHaveBeenLastCalledWith({
      period: 'month', region: ['Miami'], responsible_id: '102',
    }));
    await userEvent.selectOptions(owner, '');
    expect(currentSearch().has('responsible')).toBe(false);
    await waitFor(() => expect(timelineMock).toHaveBeenLastCalledWith({ period: 'month', region: ['Miami'] }));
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
    expect(within(card).getByText('Ответственный')).toBeInTheDocument();
    expect(within(card).getByText('Джеки')).toBeInTheDocument();
    const pull = within(card).getByRole('button', { name: 'Подтянуть из amoCRM' });
    vi.mocked(ganttApi.comments).mockResolvedValueOnce({ permit: 'Новое', mount: '', concrete: '' });
    await userEvent.click(pull);
    expect(await within(card).findByDisplayValue('Новое')).toBeInTheDocument();

    await userEvent.click(within(card).getByRole('button', { name: 'Закрыть' }));
    expect(screen.queryByRole('complementary')).not.toBeInTheDocument();
  });

  it.each(['gantt_viewer', 'employee'] as const)('shows today and read-only comments for %s', async (role) => {
    workMock.mockResolvedValue(workCard());
    renderPage('/gantt', { id: 'v', email: 'v@x.com', name: 'V', role });
    expect(await screen.findByRole('columnheader', { current: 'date' })).toHaveAttribute('data-date', '2026-12-14');
    expect(screen.queryByRole('button', { name: /Выходной/ })).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: '#4672' }));
    expect(await screen.findByLabelText('Комментарий (Permit)')).toHaveAttribute('readonly');
    expect(screen.getByLabelText('Комментарий (монтаж)')).toHaveAttribute('readonly');
    expect(screen.getByLabelText('Комментарий (бетон)')).toHaveAttribute('readonly');
  });

  it.each([
    ['dop_mount', 'Комментарий допработы'],
    ['shift_concrete', 'Комментарий к переносу'],
  ] as const)('saves the live comment for %s and refreshes the graph', async (kind, label) => {
    const timeline = monthTimeline();
    const bar = timeline.sections[0].crews[0].bars[1];
    bar.kind = kind;
    timelineMock.mockResolvedValue(timeline);
    workMock.mockResolvedValue(workCard({ kind, comment: 'Снимок' }));
    const data = { permit: 'P', mount: 'M', concrete: '', work: 'Из CRM' };
    vi.mocked(ganttApi.comments).mockResolvedValue(data);
    vi.mocked(ganttApi.saveComments).mockResolvedValue({ ...data, work: 'Новая запись' });
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: bar.label }));
    const field = await screen.findByLabelText(label);
    expect(field).toHaveValue('Из CRM');
    expect(screen.queryByText('Снимок')).toBeNull();
    fireEvent.change(field, { target: { value: 'Новая запись' } });
    await userEvent.click(screen.getByText('Сохранить комментарии в amoCRM'));
    expect(ganttApi.saveComments).toHaveBeenCalledWith(bar.work_id, {
      work: { before: 'Из CRM', after: 'Новая запись' },
    });
    await screen.findByText('Комментарии сохранены в amoCRM');
    expect(timelineMock).toHaveBeenCalledTimes(2);
    expect(field).toHaveValue('Новая запись');
  });

  it('shows the cached work comment read-only if CRM cannot be reached', async () => {
    workMock.mockResolvedValue(workCard({ kind: 'dop_mount' }));
    vi.mocked(ganttApi.comments).mockRejectedValueOnce(new Error());
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: '#4690 доп 1' }));
    const input = await screen.findByLabelText('Комментарий допработы (из графика)');
    expect(input).toHaveValue('Докрутить');
    expect(input).toHaveAttribute('readonly');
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
