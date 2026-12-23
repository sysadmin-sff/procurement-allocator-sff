import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { Panel, type PanelApi, type PmSnapshot } from './Panel';

afterEach(() => {
  delete window.PM_DATA;
});

function snapshot(): PmSnapshot {
  const group = {
    total: 1,
    ids: [7],
    ok: 0,
    open: 1,
    late: 0,
    empty: 0,
    score: 0,
    bars: [0, 0, 100, 0],
    other: 0,
    past: 0,
    closed: 0,
    moved: 0,
    personal: 0,
    before: 0,
  };
  const groups = {
    team: group,
    Jackie: group,
    Robert: { ...group, score: null, total: 0, ids: [], open: 0 },
  };
  const info = {
    pm: 'Jackie',
    state: 'open' as const,
    before: false,
    other: false,
  };
  return {
    start: '01.12',
    end: '02.12',
    snapshot: 1,
    missing: 0,
    notes: {},
    labels: {
      ok: 'В срок',
      late: 'Поздно',
      empty: 'Без результата',
      open: 'Просрочено',
    },
    panels: { first: groups, last: groups },
    work: { team: {}, Jackie: {}, Robert: {} },
    rows: {
      7: {
        id: 7,
        entity: 'leads',
        entityId: 8,
        kind: 'Контроль',
        created: '01.12',
        actor: null,
        closed: null,
        result: null,
        first: '01.12',
        last: '01.12',
        changes: 0,
        past: 0,
        moves: [],
        transfers: [],
        firstInfo: info,
        lastInfo: info,
      },
    },
  };
}

// jsdom has no native dialog implementation.
HTMLDialogElement.prototype.showModal ??= function () {
  this.open = true;
};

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
    notes: { 7: [{ note: 'Уточнить', created: '2026-12-23 10:00:00', author: 'Owner' }] },
  };
  const api: PanelApi = {
    load: vi.fn().mockResolvedValue(data),
    addNote: vi.fn().mockResolvedValue(saved),
  };
  const user = userEvent.setup();
  render(<Panel api={api} embedded />);
  await user.click(await screen.findByText('#7'));
  expect(screen.queryByText('Screen Factory Florida')).not.toBeInTheDocument();
  await user.type(screen.getByPlaceholderText('Что уточнить у руководителя?'), 'Уточнить');
  await user.click(screen.getByRole('button', { name: 'Сохранить' }));
  expect(api.addNote).toHaveBeenCalledWith(7, 1, 'Уточнить');
  expect(await screen.findByText(/Owner/)).toBeInTheDocument();
});

it('explains a missing first sync instead of a local server error', async () => {
  const api: PanelApi = { load: vi.fn().mockRejectedValue(new Error()), addNote: vi.fn() };
  render(<Panel api={api} embedded />);
  expect(await screen.findByRole('status')).toHaveTextContent('Первая синхронизация');
});
