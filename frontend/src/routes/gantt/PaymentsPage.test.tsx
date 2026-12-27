import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { http } from '../../api/client';
import { AuthContext } from '../../auth/AuthContext';
import { PaymentsPage } from './PaymentsPage';

afterEach(() => vi.restoreAllMocks());

it('keeps amounts read-only and saves the method of a single payment', async () => {
  const user = userEvent.setup();
  const row = {
    lead_id: 15, number: '4672', concrete: null, mount: '2026-12-14', end: null,
    responsible_id: 7, responsible: 'Анна', statuses: { 1: 'paid', 2: 'unset' },
    notes: { method1: 'ACH' }, amounts: { 1: '0.00', 2: '1,200.00' },
  };
  vi.spyOn(http, 'get').mockResolvedValueOnce([row]).mockResolvedValue([
    { ...row, notes: { ...row.notes, method2: 'Wire' } },
  ]);
  const patch = vi.spyOn(http, 'patch').mockResolvedValue(undefined);
  render(<AuthContext.Provider value={{ id:'x', role:'superadmin', name:'Test', email:'x@example.org' }}>
    <PaymentsPage />
  </AuthContext.Provider>);
  expect(await screen.findByText('$1,200.00')).toBeInTheDocument();
  expect(screen.getByText('Без статуса в CRM', { selector: 'small' })).toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText('Ответственный'), '7');
  await user.selectOptions(screen.getByLabelText('Статус оплаты'), 'waiting');
  expect(screen.getByText('Сделки не найдены.')).toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText('Статус оплаты'), 'unpaid');
  expect(screen.getByText('$0.00')).toBeInTheDocument();
  expect(screen.queryByRole('textbox')).toBeNull();
  await user.click(screen.getByRole('button', { name: 'Способ оплаты 2 · 4672' }));
  await user.type(screen.getByRole('combobox', { name: 'Способ оплаты 2 · 4672' }), 'Wire');
  await user.click(screen.getByText('Сохранить'));
  await waitFor(() => expect(patch).toHaveBeenCalledWith('/gantt/payments/15', {
    field: 'method2', before: '', after: 'Wire',
  }));
  expect(await screen.findByText('Wire')).toBeInTheDocument();
  expect(screen.getByText('ACH')).toBeInTheDocument();
});
