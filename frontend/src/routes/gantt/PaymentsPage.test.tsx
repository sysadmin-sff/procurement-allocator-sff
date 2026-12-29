import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { http } from '../../api/client';
import { AuthContext } from '../../auth/AuthContext';
import { PaymentsPage } from './PaymentsPage';

afterEach(() => vi.restoreAllMocks());

const row = {
  lead_id: 15,
  number: '#4672',
  concrete: '2026-12-10',
  mount: '2026-12-14',
  start: '2026-12-14',
  end: '2026-12-23',
  negative_slots: [],
  label: 'Частично',
  responsible: 'Анна',
  anchor: '2026-12-23',
  url: 'https://example.com',
  comment: 'Контроль после монтажа',
  payments: [
    { slot: '1', amount: '$2,500', state: 'paid', method: 'ACH', hit: false },
    { slot: '2', amount: '$11,329', state: 'waiting', method: '', hit: true },
  ],
  total: '$13,829',
  paid: '$2,500',
  remaining: '$11,329',
  share: 18.1,
  selected: '$11,329',
  budget: '$13,829',
};
const fixture = {
  today: '2026-12-23',
  synced: '2026-12-23T16:30:00Z',
  owners: [[1, 'Анна']],
  cards: ['Эта неделя', 'Следующая неделя', 'Декабрь'].map((title) => ({
    title,
    deals: 12,
    with_balance: 6,
    settled: 6,
    paid_open: '$100,000',
    paid_settled: '$110,369',
    start: '2026-12-21',
    end: '2026-12-27',
    open: '$112,050',
    wait: '$25,405',
    other: '$86,645',
    paid: '$210,369',
  })),
  undated: { no_plan: { checks: 1, amount: '$11,329' }, no_paid: { checks: 1, amount: '$2,500' } },
  signals: { wait: '$19,000', unpaid: '$22,000', unset: '$106,000' },
  signal_counts: {
    wait: { checks: 2, deals: 2 },
    unpaid: { checks: 4, deals: 3 },
    unset: { checks: 10, deals: 5 },
  },
  conflicts: 1,
  unset_months: [{ month: '2026-12', amount: '$106,000', checks: 10 }],
  reviews: 6,
  missing: 1,
  rows: [row],
  totals: row,
};

function open(role: 'admin' | 'superadmin', data = fixture) {
  const get = vi.spyOn(http, 'get').mockResolvedValue(data);
  render(
    <AuthContext.Provider value={{ id: 'x', role, name: 'Test', email: 'x@example.org' }}>
      <PaymentsPage />
    </AuthContext.Provider>,
  );
  return get;
}

it('shows a mapped PM their own schedule without an owner switcher', async () => {
  vi.spyOn(http, 'get').mockResolvedValue(fixture);
  render(
    <AuthContext.Provider
      value={{
        id: 'pm',
        role: 'project_manager',
        name: 'PM',
        email: 'pm@example.org',
        payment_pm_id: 10640566,
      }}
    >
      <PaymentsPage />
    </AuthContext.Provider>,
  );
  await screen.findByText('#4672');
  expect(screen.getByText('Мои сделки')).toBeInTheDocument();
  expect(screen.queryByLabelText('Ответственный')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Способ оплаты 2 · #4672')).toBeEnabled();
});

it('keeps CRM amounts read-only and updates one payment method', async () => {
  const user = userEvent.setup();
  const patch = vi.spyOn(http, 'patch').mockResolvedValue(undefined);
  open('admin');
  await screen.findByText('#4672');
  expect(screen.getByRole('group', { name: /Оплата №2/ }).parentElement).toHaveClass('mark');
  expect(screen.getByRole('group', { name: /Оплата №1/ }).parentElement).not.toHaveClass('mark');
  expect(screen.queryByRole('spinbutton')).toBeNull();
  await user.click(screen.getByLabelText('Способ оплаты 2 · #4672'));
  await user.click(screen.getByRole('option', { name: 'Wire' }));
  expect(patch).toHaveBeenCalledWith('/gantt/payments/15', {
    field: 'method2',
    before: '',
    after: 'Wire',
  });
});

it('uses server periods, PM, archive and paid filters in both views', async () => {
  const user = userEvent.setup();
  const get = open('superadmin');
  await user.click(await screen.findByText('Следующая неделя'));
  await waitFor(() =>
    expect(get).toHaveBeenLastCalledWith(expect.stringContaining('tab=period&period=1')),
  );
  expect(screen.getByText(/По полностью оплаченным/)).toHaveTextContent('$110,369');
  await user.selectOptions(screen.getByLabelText('Ответственный'), '1');
  await user.click(screen.getByText('Показать до 2026 года'));
  await user.click(screen.getByText('Все сделки'));
  await user.click(screen.getByText('Показать полностью оплаченные'));
  await waitFor(() =>
    expect(get).toHaveBeenLastCalledWith(
      expect.stringContaining('tab=all&period=1&owner=1&archive=true&include_paid=true'),
    ),
  );
  await user.click(screen.getByText('Платежи'));
  expect(screen.getByRole('table')).toHaveTextContent('Оплата №1 (аванс)');
});

it('searches, cancels, clears and adds custom methods from the keyboard', async () => {
  const user = userEvent.setup();
  const patch = vi.spyOn(http, 'patch').mockResolvedValue(undefined);
  open('admin');
  const trigger = await screen.findByLabelText('Способ оплаты 1 · #4672');
  await user.click(trigger);
  expect(screen.getByRole('option', { name: 'ACH' })).toHaveAttribute('aria-selected', 'true');
  await user.keyboard('wi{Escape}');
  expect(trigger).toHaveFocus();
  expect(patch).not.toHaveBeenCalled();
  await user.keyboard('{ArrowDown}Мой банк{Enter}');
  expect(patch).toHaveBeenCalledWith('/gantt/payments/15', {
    field: 'method1',
    before: 'ACH',
    after: 'Мой банк',
  });
  await waitFor(() => expect(trigger).toBeEnabled());
  await user.click(trigger);
  await user.click(screen.getByRole('option', { name: 'Уточнить' }));
  expect(patch).toHaveBeenLastCalledWith('/gantt/payments/15', {
    field: 'method1',
    before: 'ACH',
    after: '',
  });
});

it('closes on outside click in the payments ledger without saving', async () => {
  const user = userEvent.setup();
  const patch = vi.spyOn(http, 'patch').mockResolvedValue(undefined);
  open('superadmin');
  await user.click(await screen.findByText('Платежи'));
  await user.click(screen.getByLabelText('Способ оплаты 2 · #4672'));
  await user.click(screen.getByText('График оплат'));
  expect(screen.queryByRole('listbox')).toBeNull();
  expect(patch).not.toHaveBeenCalled();
});

it('opens amoCRM on the left and reserves details for the comment on the right', async () => {
  const user = userEvent.setup();
  const show = vi.fn();
  const get = open('admin');
  const link = await screen.findByRole('link', { name: /#4672/ });
  const dialog = document.querySelector('dialog')!;
  dialog.showModal = show;
  expect(link).toHaveAttribute('href', row.url);
  expect(link).toHaveAttribute('target', '_blank');
  expect(get).toHaveBeenCalledWith('/gantt/payments/dashboard?tab=all&period=0');
  expect(screen.getByTitle(row.concrete)).toHaveTextContent('10 дек');
  expect(screen.getByTitle(row.mount)).toHaveTextContent('14 дек');
  await user.click(screen.getByRole('group', { name: /Оплата №1/ }));
  await user.click(screen.getByTitle('Сумма пяти этапов по amoCRM'));
  expect(show).not.toHaveBeenCalled();
  await user.click(screen.getByRole('button', { name: 'Комментарий · #4672' }));
  expect(show).toHaveBeenCalledOnce();
});

it('fits fifty deals per page', async () => {
  const user = userEvent.setup();
  open('admin', {
    ...fixture,
    rows: Array.from({ length: 51 }, (_, i) => ({ ...row, lead_id: i + 1, number: '#' + (i + 1) })),
  });
  expect(await screen.findByText('#50')).toBeInTheDocument();
  expect(screen.queryByText('#51')).toBeNull();
  await user.click(screen.getByText('Далее'));
  expect(screen.getByText('#51')).toBeInTheDocument();
});

it('explains the scope of missing statuses', async () => {
  const user = userEvent.setup();
  const get = open('admin');
  await user.click(await screen.findByText('Не указан статус чека'));
  await waitFor(() => expect(get).toHaveBeenLastCalledWith(expect.stringContaining('tab=unset')));
  expect(screen.getByText('Чеков 10 · сделок 5')).toBeInTheDocument();
  expect(screen.getByText(/Проверьте «Финансы»/)).toBeInTheDocument();
});

it('dates each check according to its CRM status and filters missing dates', async () => {
  const user = userEvent.setup();
  const patch = vi.spyOn(http, 'patch').mockResolvedValue(undefined);
  const get = open('admin');
  const dialog = document.querySelector('dialog')!;
  dialog.showModal = () => {
    dialog.open = true;
  };
  dialog.close = () => {
    dialog.open = false;
  };
  await user.click(await screen.findByRole('button', { name: /Нет плановой даты/ }));
  await waitFor(() => expect(get).toHaveBeenLastCalledWith(expect.stringContaining('tab=no_plan')));
  await user.click(screen.getByRole('button', { name: /План · Оплата №2/ }));
  fireEvent.change(screen.getByLabelText('Плановая дата оплаты'), { target: { value: '2027-01-05' } });
  await user.click(screen.getByText('Сохранить дату'));
  expect(patch).toHaveBeenCalledWith('/gantt/payments/15', {
    field: 'plan2',
    before: '',
    after: '2027-01-05',
  });
  await user.click(screen.getByRole('button', { name: /Факт · Оплата №1/ }));
  const input = screen.getByLabelText('Дата поступления');
  expect(input).toHaveAttribute('max', fixture.today);
  fireEvent.change(input, { target: { value: '2026-12-12' } });
  await user.click(screen.getByText('Сохранить дату'));
  expect(patch).toHaveBeenLastCalledWith('/gantt/payments/15', {
    field: 'paid1',
    before: '',
    after: '2026-12-12',
  });
});
