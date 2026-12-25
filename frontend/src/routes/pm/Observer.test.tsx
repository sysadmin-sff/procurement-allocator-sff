import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { http } from '../../api/client';
import { AuthContext } from '../../auth/AuthContext';
import type { UserRole } from '../../api/types';
import { PmPage } from './PmPage';

function show(path: string, role: UserRole = 'superadmin') {
  render(
    <MemoryRouter initialEntries={[path]}>
      <AuthContext.Provider
        value={{ id: '1', name: 'User', email: 'user@example.com', role, modules: ['pm'] }}
      >
        <PmPage />
      </AuthContext.Provider>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
});
it('starts a portfolio review only on request and shows the previous step', async () => {
  const run = { id: 7, at: '12:30', state: 'done', total: 1 };
  const row = {
    id: 1,
    pm: 'Jackie',
    number: '123',
    priority: 1,
    answer: {
      step: 'Проверить срок',
      sources: [],
      difference: 'Дата согласована',
    },
    previous: { at: '09:00', answer: { step: 'Уточнить дату' } },
  };
  vi.spyOn(http, 'get').mockResolvedValue({
    runs: [run],
    current: run,
    groups: { team: { total: 1, compared: 1 } },
    cards: [row],
    left: null,
  });
  const post = vi.spyOn(http, 'post').mockResolvedValue({ id: 8 });
  show('/pm?tab=observer&analysis=1');
  expect(await screen.findByText('Дата согласована')).toBeInTheDocument();
  await userEvent.click(screen.getByText(/Предыдущий разбор/));
  expect(screen.getByText('Уточнить дату')).toBeVisible();
  expect(post).not.toHaveBeenCalled();
  await userEvent.click(screen.getByText('Запустить новый анализ'));
  expect(post).toHaveBeenCalledWith('/pm/analysis', { latest: 7 });
});
it('opens dated AI recommendations with source labels, using GET only', async () => {
  const ai = {
    at: '24.12.2026 06:00',
    model: 'test',
    evidence: 'Есть замечания',
    uncertainty: 'Нет даты',
    step: 'Сверить дату подачи',
    check: 'Нужна квитанция',
    sources: ['Заметка · 23.12'],
  };
  const api = vi.spyOn(http, 'get').mockResolvedValue({
    ...report,
    groups: { team: { total: 2, ai: 1 } },
    rows: [
      { ...row, ai },
      { ...row, id: 3, number: '333' },
    ],
  });
  show('/pm?tab=observer&pilot=1');
  expect(await screen.findByText(ai.step)).toBeInTheDocument();
  expect(screen.getAllByRole('link')).toHaveLength(1);
  expect(screen.getByText(ai.sources[0])).toBeInTheDocument();
  expect(api).toHaveBeenCalledWith('/pm/observer?on=2026-12-24');
});
const row = {
  id: 1,
  number: '123',
  pm: 'Jackie',
  pipe: 'Монтаж',
  stage: 'Проверить документы',
  priority: 1,
  schedule: [],
  flags: [],
  topics: [],
  evidence: [],
  changes: ['Изменён этап'],
  delta: 'changed',
  action: 'Сверить документы',
};
const report = {
  at: '24.12.2026 07:10',
  dates: ['2026-12-24', '2026-12-23'],
  previous: '23.12.2026 07:00',
  groups: { team: { total: 1, changed: 1, left: 1 } },
  rows: [row],
  left: [{ ...row, id: 2, number: '987' }],
};
function open() {
  show('/pm?tab=observer');
}
it('opens observer by URL, shows changes and separates departed deals', async () => {
  const api = vi.spyOn(http, 'get').mockResolvedValue(report);
  const user = userEvent.setup();
  open();
  expect(await screen.findByText('Изменён этап')).toBeInTheDocument();
  expect(api).toHaveBeenCalledWith('/pm/observer');
  await user.click(screen.getByText('Вышли из выборки'));
  expect(screen.getByRole('link')).toHaveAttribute(
    'href',
    'https://screenfactory.amocrm.ru/leads/detail/2',
  );
  await user.selectOptions(
    screen.getByLabelText('Дата проверки'),
    '2026-12-23',
  );
  expect(api).toHaveBeenCalledWith('/pm/observer?on=2026-12-23');
});
it('does not treat the first run as new deals', async () => {
  vi.spyOn(http, 'get').mockResolvedValue({ ...report, previous: null });
  open();
  expect(await screen.findByText(/За вчера нет/)).toBeInTheDocument();
  expect(screen.queryByText('Вошли в выборку')).toBeNull();
});
it('can display a failed first scan', async () => {
  vi.spyOn(http, 'get').mockResolvedValue({
    dates: [],
    failed: '24.12.2026 07:00',
  });
  open();
  expect(await screen.findByRole('alert')).toHaveTextContent('не удалась');
});
it.each(['/pm?tab=observer', '/pm?tab=observer&analysis=1'])(
  'returns admin from %s to PM indicators',
  async (path) => {
    const api = vi.spyOn(http, 'get').mockRejectedValue(new Error('offline'));
    show(path, 'admin');
    await vi.waitFor(() => expect(api).toHaveBeenCalled());
    for (const [url] of api.mock.calls) expect(url).not.toMatch(/observer|analysis/);
  },
);
