import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { Panel, type PanelApi } from './Panel';
import { dashboardSnapshot, snapshot } from './snapshot.fixture';

afterEach(() => {
  delete window.PM_DATA;
});

// jsdom has no native dialog implementation.
HTMLDialogElement.prototype.showModal ??= function () {
  this.open = true;
};

it('shows the dashboard, distinguishes missing data and opens the review without changing filters', async () => {
  const data = dashboardSnapshot();
  const user = userEvent.setup();
  const api = { load: vi.fn().mockResolvedValue(data), addNote: vi.fn() };
  render(<Panel api={api} embedded />);
  expect(await screen.findByText('0,0')).toBeVisible();
  expect(screen.getByText('Нет среза')).toBeVisible();
  await user.click(screen.getByRole('button', { name: /Email\s*8\s*Исх. · 0/ }));
  expect(screen.getByText('Всего 8 · Входящие 8 · Отправлено 0')).toBeVisible();
  await user.click(screen.getByLabelText('Закрыть'));
  await user.click(screen.getByText('Расчёт'));
  expect(screen.getByText(/вклад 0 балла/)).toBeVisible();
  await user.click(screen.getByLabelText('Закрыть'));
  await user.click(screen.getByText('Задача №7'));
  expect(screen.getByText('Контроль · #7')).toBeVisible();
  expect(api.load).toHaveBeenCalledTimes(1);
});

it('uses supplied KPI values and opens a read-only task in an exported copy', async () => {
  window.PM_DATA = snapshot();
  const user = userEvent.setup();
  render(<Panel />);
  await user.click(screen.getByRole('button', { name: 'Robert Brown' }));
  expect(screen.getByText(/По этому фильтру/)).toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Jackie Kori' }));
  await user.click(screen.getByText('#7'));
  expect(screen.getByText('Контроль · #7')).toBeInTheDocument();
  expect(screen.queryByText('Сохранить локально')).not.toBeInTheDocument();
});

it('loads through the app API inside the main layout and saves notes there', async () => {
  const data = snapshot();
  const saved = {
    ...data,
    notes: {
      7: [
        { note: 'Уточнить', created: '2026-12-23 10:00:00', author: 'Owner' },
      ],
    },
  };
  const api: PanelApi = {
    load: vi.fn().mockResolvedValue(data),
    addNote: vi.fn().mockResolvedValue(saved),
  };
  const user = userEvent.setup();
  render(<Panel api={api} embedded />);
  await user.click(await screen.findByText('#7'));
  expect(screen.queryByText('Screen Factory Florida')).not.toBeInTheDocument();
  await user.type(
    screen.getByPlaceholderText('Что уточнить у руководителя?'),
    'Уточнить',
  );
  await user.click(screen.getByRole('button', { name: 'Сохранить' }));
  expect(api.addNote).toHaveBeenCalledWith(
    7,
    1,
    'Уточнить',
    '?since=2026-12-01&until=2026-12-02',
  );
  expect(await screen.findByText(/Owner/)).toBeInTheDocument();
});

it('explains a missing first sync instead of a local server error', async () => {
  const api: PanelApi = {
    load: vi.fn().mockRejectedValue(new Error()),
    addNote: vi.fn(),
  };
  render(<Panel api={api} embedded />);
  expect(await screen.findByRole('status')).toHaveTextContent(
    'Первая синхронизация',
  );
});

it('requests an inclusive date range and keeps it for notes', async () => {
  const data = snapshot();
  const api: PanelApi = {
    load: vi
      .fn()
      .mockResolvedValueOnce(data)
      .mockResolvedValue({
        ...data,
        period: { ...data.period, since: data.period.max },
      }),
    addNote: vi.fn().mockRejectedValue(new Error()),
  };
  const user = userEvent.setup();
  render(<Panel api={api} embedded />);
  await user.click(await screen.findByText('День среза'));
  expect(api.load).toHaveBeenLastCalledWith(
    '?since=2026-12-02&until=2026-12-02',
  );
  await user.click(screen.getByText('#7'));
  await user.type(
    screen.getByPlaceholderText('Что уточнить у руководителя?'),
    'Проверка',
  );
  await user.click(screen.getByRole('button', { name: 'Сохранить' }));
  expect(api.addNote).toHaveBeenCalledWith(
    7,
    1,
    'Проверка',
    '?since=2026-12-02&until=2026-12-02',
  );
});
it('separates outgoing activity from totals and handles pre-breakdown snapshots', async () => {
  const data = snapshot();
  data.work.team = {
    gmail: { total: 11, incoming: 8, outgoing: 3 },
    call: {
      total: 50,
      incoming: 14,
      outgoing: 36,
      external: 34,
      internal: 2,
      uniqueNumbers: 23,
      connected: 36,
      accepted: 4,
      missed: 5,
      voicemail: 5,
    },
    sms: {
      total: 67,
      incoming: 29,
      outgoing: 38,
      delivered: 37,
      failed: 1,
      uniqueNumbers: 12,
    },
  };
  data.work.Jackie = { call: { total: 28, incoming: 7, outgoing: 21 } };
  window.PM_DATA = data;
  render(<Panel />);
  const card = screen.getByText('Исходящие 36').parentElement;
  expect(screen.getByText('Email · всего 11').parentElement).toHaveTextContent(
    'Отправлено 3Входящие 8',
  );
  expect(card).toHaveTextContent('Внешние 34 · Внутренние 2');
  expect(card).toHaveTextContent('Принято 4 · Пропущено 5 · Голосовая почта 5');
  expect(screen.getByText('Отправлено 38').parentElement).toHaveTextContent(
    'Доставлено 37 · Ошибки 1',
  );
  await userEvent.click(screen.getByRole('button', { name: 'Jackie Kori' }));
  expect(screen.getByText('Исходящие 21').parentElement).toHaveTextContent(
    'без разбивки',
  );
});
