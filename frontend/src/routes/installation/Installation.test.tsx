import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { expect, it, vi, afterEach } from 'vitest';
import { http } from '../../api/client';
import { Installation } from './Installation';
const sample = {
  year: 2026,
  years: [2026],
  month: 11,
  undated: [
    { C: 'Started', D: '2026-07-01', id: 'id:x', version: 1 },
    { C: 'Unknown', id: 'id:y', version: 1 },
    { C: 'Previous', D: '2025-08-01', id: 'id:z', version: 1 },
  ],
  review: [{ C: 'Unlinked', A: 900, E: '2026-03-01', id: 'review:0', review: 'n8ndata' }],
  unmatched: 0,
  updated: null,
  months: Array.from({ length: 12 }, (_, i) => ({
    month: i + 1,
    name: 'Месяц ' + (i + 1),
    stats: { L: 1000, AI: 123.45, count: 1 },
    types: {},
    rows: [
      {
        C: 'Test project',
        id: 'id:4',
        deal_url: 'https://screenfactory.amocrm.ru/leads/detail/4',
        version: 4,
        V: 22,
      },
    ],
  })),
};
function open(path: string, data: unknown = sample) {
  vi.spyOn(http, 'get').mockResolvedValue(data);
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/installation/:view?" element={<Installation />} />
      </Routes>
    </MemoryRouter>,
  );
}
afterEach(() => {
  vi.restoreAllMocks();
});
it('opens the overview first by default', async () => {
  open('/installation');
  const group = await screen.findByRole('group', { name: 'Вид дашборда' });
  const buttons = group.querySelectorAll('button');
  expect(buttons[0]).toHaveTextContent('Обзор');
  expect(buttons[0]).toHaveAttribute('aria-pressed', 'true');
  expect(buttons[1]).toHaveTextContent('Как в таблице');
  expect(buttons[1]).toHaveAttribute('aria-pressed', 'false');
});

it('opens legacy dashboard links with the existing report values', async () => {
  open('/installation?dashboard=classic');
  expect(await screen.findByText('Выполнено работ')).toBeInTheDocument();
  expect(screen.getByText('Обзор')).toHaveAttribute('aria-pressed', 'true');
  expect(screen.getAllByText('$123.45').length).toBeGreaterThan(0);
  expect(screen.getByText('Нет плана')).toBeInTheDocument();
  expect(screen.queryByText(/Классика|Tremor|shadcn/)).toBeNull();
});
it('uses the annual backend snapshot for cards, costs and products including concrete', async () => {
  const annual = {
    concrete: { AI: 48 },
    stats: { U: 444, L: 880, progress: 126, AI: -122, Z: 336, AA: 37 },
    types: { 'New Cage': { L: 321, share: 33 } },
    combined: { stats: { L: 1098 }, types: { Бетон: { L: 218 } } },
  };
  open('/installation?dashboard=overview&month=year', { ...sample, annual });
  expect(await screen.findByText('126%')).toBeInTheDocument();
  fireEvent.click(screen.getByText('Бетон отдельно · вне итогов'));
  expect(screen.getByText('$48')).toBeVisible();
  fireEvent.click(screen.getByText('План и закупки за период'));
  expect(screen.getByText('$444')).toBeVisible();
  expect(screen.getByText('Сверх плана')).toBeInTheDocument();
  expect(screen.getByText('37%')).toBeInTheDocument();
  expect(screen.getByText('33%')).toBeInTheDocument();
  expect(screen.getAllByText('-$122')).toHaveLength(2);
  const toggle = screen.getByLabelText('Учитывать бетон');
  fireEvent.click(toggle);
  expect(screen.getAllByText('$1,098')).toHaveLength(2);
  expect(screen.getByText('$218')).toBeInTheDocument();
  expect(screen.queryByText('Бетон отдельно · вне итогов')).toBeNull();
  fireEvent.click(toggle);
});
it('switches product trends and opens monthly expenses without changing the period', async () => {
  const months = sample.months.map((m) => ({
    ...m,
    types: {
      'New Cage': { AC: 13.15, AB: 455 },
      Repair: { AC: 24.12, AB: 612 },
    },
  }));
  open('/installation?dashboard=overview&month=2', { ...sample, months });
  const products = await screen.findByRole('checkbox',{name:'New Cage'});
  expect(products).toBeChecked();
  expect(screen.getAllByText('13.15%')).toHaveLength(12);
  fireEvent.click(products);
  fireEvent.click(screen.getByRole('checkbox',{name:'Repair'}));
  expect(screen.getAllByText('24.12%')).toHaveLength(12);
  fireEvent.click(screen.getByText('Сумма, тыс. $'));
  expect(screen.getByTitle('Месяц 2, Монтаж $612')).toHaveAttribute('aria-pressed', 'true');
  fireEvent.click(screen.getByText('Весь отдел'));
  expect(screen.getByTitle('Месяц 2, Монтаж —')).toHaveAttribute('aria-pressed', 'true');
  fireEvent.click(screen.getByRole('button',{name:'Repair'}));
  expect(screen.getAllByText('$612')).toHaveLength(12);
  expect(screen.getByLabelText('Месяц')).toHaveValue('2');
});
it('keeps only changed accounting fields in the update and retains input on conflict', async () => {
  vi.spyOn(http, 'patch').mockRejectedValue(new Error('Конфликт'));
  open('/installation/projects?month=11');
  const link = await screen.findByRole('link', { name: /Test project/ });
  expect(link).toHaveAttribute('target', '_blank');
  expect(link).toHaveAttribute('href', 'https://screenfactory.amocrm.ru/leads/detail/4');
  const input = screen.getByLabelText('Инж. план · Test project');
  input.focus();
  fireEvent.change(input, { target: { value: '15.25' } });
  fireEvent.blur(input);
  await waitFor(() =>
    expect(http.patch).toHaveBeenCalledWith('/installation/projects/id%3A4', {
      version: 4,
      changes: { V: '15.25' },
    }),
  );
  expect(await screen.findByRole('alert')).toHaveTextContent('Конфликт');
  expect(input).toHaveValue('15.25');
});
it('shows monthly values without hover and changes the period from the chart', async () => {
  open('/installation?dashboard=sheet');
  const month = await screen.findByRole('button', { name: /Месяц 3, План/ }, { timeout: 4000 });
  expect(month).toHaveTextContent('1K');
  fireEvent.click(month);
  expect(screen.getByLabelText('Месяц')).toHaveValue('3');
  expect(month).toHaveAttribute('aria-pressed', 'true');
});

it('keeps open projects separate, including unknown years and read-only exceptions', async () => {
  open('/installation/projects?year=2026');
  expect(await screen.findByLabelText('Месяц')).toHaveValue('year');
  expect(screen.queryByText(/Started/)).toBeNull();
  expect(screen.queryByText(/Unknown/)).toBeNull();
  expect(screen.queryByText(/Previous/)).toBeNull();
  expect(screen.queryByText(/Unlinked/)).toBeNull();
  expect(screen.getAllByText('Итого за месяц')).toHaveLength(12);
  fireEvent.click(screen.getByText('Все за период'));
  expect(screen.getByText(/Started/)).toBeInTheDocument();
  expect(screen.getByText(/Unlinked/).closest('button')).toBeNull();
  expect(screen.queryByText(/Unknown/)).toBeNull();
  expect(screen.queryByText(/Previous/)).toBeNull();
  fireEvent.change(screen.getByLabelText('Месяц'), { target: { value: 'undated' } });
  expect(screen.getByText(/Unknown/)).toBeInTheDocument();
  expect(screen.queryByText(/Started/)).toBeNull();
  fireEvent.change(screen.getByLabelText('Месяц'), { target: { value: 'waiting' } });
  expect(screen.getByText(/Previous/)).toBeInTheDocument();
  expect(screen.queryByText(/Unlinked/)).toBeNull();
  fireEvent.change(screen.getByLabelText('Месяц'), { target: { value: 'review' } });
  expect(screen.getByText(/Unlinked/)).toBeInTheDocument();
  expect(screen.queryByText(/Started/)).toBeNull();
});
it('keeps the chosen period when switching dashboard layouts', async () => {
  open('/installation?dashboard=overview&month=3');
  fireEvent.click(await screen.findByRole('button', { name: /^Месяц 7, Факт/ }));
  fireEvent.click(screen.getByText('Как в таблице'));
  expect(screen.getByLabelText('Месяц')).toHaveValue('7');
  fireEvent.click(screen.getByText('Обзор'));
  expect(screen.getByRole('button', { name: /^Месяц 7, Факт/ })).toHaveAttribute('aria-pressed','true');
});

it('opens the requested manual field on a CRM project and saves without including it', async () => {
  const patch = vi.spyOn(http, 'patch').mockResolvedValue({ version: 3 });
  const include = vi.spyOn(http, 'post');
  open('/installation/projects?month=review', {
    ...sample,
    crm: true,
    review: [{ C: 'Pending project', id: 'id:42', A: 42, E: '2026-12-01', pending: true, version: 2 }],
  });
  const field = await screen.findByLabelText('Монтаж · Pending project');
  field.focus();
  expect(screen.queryByRole('dialog')).toBeNull();
  fireEvent.change(field, { target: { value: '321' } });
  fireEvent.keyDown(field, { key: 'Enter' });
  await waitFor(() =>
    expect(patch).toHaveBeenCalledWith('/installation/projects/id%3A42', {
      version: 2,
      changes: { AB: '321' },
    }),
  );
  expect(include).not.toHaveBeenCalled();
  expect(await screen.findByText('Изменения сохранены')).toBeInTheDocument();
});

it('cancels the cell with Escape and moves down the column on Enter', async () => {
  const patch = vi.spyOn(http, 'patch').mockResolvedValue({ version: 5 });
  open('/installation/projects?month=waiting');
  const first = await screen.findByLabelText('Монтаж · Started');
  first.focus();
  fireEvent.change(first, { target: { value: '123' } });
  fireEvent.keyDown(first, { key: 'Escape' });
  expect(patch).not.toHaveBeenCalled();
  first.focus();
  fireEvent.change(first, { target: { value: '41+2' } });
  fireEvent.keyDown(first, { key: 'Enter' });
  expect(screen.getByLabelText('Монтаж · Previous')).toHaveFocus();
  await screen.findByText('Изменения сохранены');
  expect(patch).toHaveBeenCalledTimes(1);
});

it('uses each work date even when the same deal has concrete in a different period', async () => {
  const deal_url = 'https://screenfactory.amocrm.ru/leads/detail/20505787';
  const main = { id: 'id:20505787', C: '#4377', D: '2027-01-25', deal_url, version: 1 };
  const concrete = { id: 'id:20505787_beton', C: '#4377 бетон', E: '2026-11-19', deal_url, version: 1, concrete: true };
  open('/installation/projects?year=2026', {
    ...sample,
    months: sample.months.map((m) => ({ ...m, rows: m.month === 11 ? [concrete] : [] })),
    undated: [main],
    review: [],
    history: [{ C: '#4321', id: 'id:123', E: '2025-04-20', version: 1 }],
  });
  const toggle = await screen.findByLabelText('Учитывать бетон');
  expect(screen.queryByText(/4377 бетон/)).toBeNull();
  fireEvent.click(toggle);
  expect(await screen.findByText(/4377 бетон/)).toBeInTheDocument();
  fireEvent.click(screen.getByText('Все за период'));
  expect(screen.queryByText('25.01.2027')).toBeNull();
  expect(screen.queryByText('#4321')).toBeNull();
  fireEvent.change(screen.getByLabelText('Месяц'), { target: { value: '11' } });
  expect(screen.getAllByRole('link', { name: /4377/ })).toHaveLength(1);
  expect(screen.queryByText('25.01.2027')).toBeNull();
  expect(screen.getAllByText('Итого за месяц')).toHaveLength(1);
  fireEvent.click(toggle);
  expect(screen.queryByText(/4377 бетон/)).toBeNull();
});

it('edits all source cells of a closed month directly and keeps derived fields calculated', async () => {
  const patch = vi.spyOn(http, 'patch').mockResolvedValue({ version: 2 });
  const other = {
    id: 'other:2026-11',
    other: true,
    C: 'Прочее ноябрь',
    E: '2026-11-30',
    F: 'Прочее',
    version: 1,
  };
  open('/installation/projects?month=11', {
    ...sample,
    months: sample.months.map((m) => ({ ...m, rows: [other] })),
  });
  const income = await screen.findByLabelText('Доход · Прочее ноябрь');
  expect(screen.getByLabelText('Проект · Прочее ноябрь')).toHaveValue(other.C);
  expect(screen.getByLabelText('Окончание · Прочее ноябрь')).toHaveValue(other.E);
  expect(screen.getByLabelText('Тип · Прочее ноябрь')).toHaveValue('Прочее');
  expect(screen.getByLabelText('Тип · Прочее ноябрь')).toHaveDisplayValue('Прочие расходы отдела');
  expect(income.closest('tr')!.querySelectorAll('[data-field]')).toHaveLength(19);
  expect(screen.queryByLabelText('Прибыль · Прочее ноябрь')).toBeNull();
  income.focus();
  fireEvent.change(income, { target: { value: '20+3,25' } });
  fireEvent.keyDown(income, { key: 'Enter' });
  await screen.findByText('Изменения сохранены');
  expect(patch).toHaveBeenCalledWith('/installation/projects/other%3A2026-11', {
    version: 1,
    changes: { L: '20+3,25' },
  });
});

it('keeps accounting editable and shows CRM differences separately', async () => {
  const row = {
    id: 'id:8',
    C: 'Example',
    version: 2,
    Z: 133,
    origin_Z: 'formula',
    V: 0,
    comparison_V: 150,
    AB: 0,
    origin_AB: 'crm',
  };
  open('/installation/projects?month=11', {
    ...sample,
    crm: true,
    months: sample.months.map((m) => ({ ...m, rows: [...m.rows, row] })),
  });
  expect(await screen.findByText('CRM $150')).toBeInTheDocument();
  expect(screen.getByLabelText('Инж. план · Example')).toBeInTheDocument();
  expect(screen.getByText('ƒ $133')).toHaveAttribute('title', expect.stringContaining('дозакупка + освещение − возврат'));
  expect(screen.queryByLabelText('Монтаж · Example')).toBeNull();
  expect(screen.getByLabelText('Пермит · Example')).toBeInTheDocument();
  fireEvent.click(screen.getByText('Только расхождения расходов'));
  expect(screen.queryByText('Итого за месяц')).toBeNull();
  expect(screen.queryByText(/Test project/)).toBeNull();
  expect(screen.getByText('CRM $150')).toBeInTheDocument();
});

it('shows the CRM repair type and blocks conflicting sales from inclusion', async () => {
  const repair = { id:'id:77', C:'Repair A', F:'Repair', repair_cost:101, L:101, version:1 };
  open('/installation/projects?month=11', {
    ...sample, crm:true,
    months:sample.months.map(m=>({...m,rows:[repair]})),
    review:[{id:'id:78',C:'Conflict',pending:true,E:'2026-11-01',version:1,
      reason:'cost',cost_issue:'Structure Cost и Repair Cost'}],
  });
  expect(await screen.findByText('Repair Cost · amoCRM')).toBeVisible();
  expect(screen.queryByLabelText('Тип · Repair A')).toBeNull();
  expect(screen.getByText(/Structure Cost и Repair Cost/)).toBeVisible();
  expect(screen.queryByText('Включить в отчёт')).toBeNull();
});

it('creates extra work without a deal and exposes all 19 source fields', async () => {
  const post = vi.spyOn(http, 'post').mockResolvedValue({ id: 'manual:8' });
  open('/installation/projects?month=11');
  fireEvent.click(await screen.findByText('+ Доп. работа'));
  fireEvent.change(screen.getByLabelText('Название работы'), { target: { value: 'Сетка' } });
  const row = { id: 'manual:8', C: 'Сетка', manual: true, version: 1, F: 'Доп. работы' };
  vi.mocked(http.get).mockResolvedValue({ ...sample, undated: [row] });
  fireEvent.click(screen.getByText('Добавить строку'));
  const name = await screen.findByLabelText('Проект · Сетка');
  expect(name.closest('tr')!.querySelectorAll('[data-field]')).toHaveLength(19);
  expect(screen.getByLabelText('Тип · Сетка')).toHaveValue('Доп. работы');
  expect(screen.getByLabelText('Окончание · Сетка')).not.toBeRequired();
  expect(post).toHaveBeenCalledWith('/installation/projects/manual', { name: 'Сетка', end: null });
});

it('switches the annual sheet totals without changing the original project data', async () => {
  const annual = {
    stats: { AI: 987 },
    types: {},
    concrete: { AI: 42 },
    combined: { stats: { AI: 1029 }, types: { Бетон: { AI: 42 } } },
  };
  open('/installation?dashboard=sheet&month=year', { ...sample, annual });
  expect(await screen.findByText('$987')).toBeInTheDocument();
  const checkbox = screen.getByLabelText('Учитывать бетон');
  fireEvent.click(checkbox);
  expect(screen.getByText('$1,029')).toBeInTheDocument();
  expect(screen.queryByText('$987')).toBeNull();
  fireEvent.click(checkbox);
  expect(screen.getByText('$987')).toBeInTheDocument();
});

it('shows Motorized status and dedicated CRM expenses', async () => {
  const row = {
    id: 'id:8_motorized', C: 'Example Motorized', F: 'Motorized', version: 2,
    motor_status: 'Доставлено', Z: 133, origin_Z: 'crm', AB: 42, origin_AB: 'crm',
  };
  open('/installation/projects?month=11', {
    ...sample,
    crm: true,
    months: sample.months.map((m) => ({ ...m, rows: [...m.rows, row] })),
  });
  expect(await screen.findByText('Доставлено')).toBeInTheDocument();
  expect(screen.getByText('$133')).toHaveAttribute('title', expect.stringContaining('Цена закупки'));
  expect(screen.getByText('$42')).toHaveAttribute('title', expect.stringContaining('Цена монтажа'));
});

it('separates comparisons from the permit list and shows accounting gaps', async () => {
  open('/installation/projects?month=review&reason=same', {
    ...sample, crm: true,
    review: [
      { id: 'id:82', A: '82', C: 'Pair', pending: true, duplicate: true, reason: 'same', E: '2026-11-01', version: 1 },
      { id: 'id:83', A: '83', C: 'Open permit', permit: true, pipeline: 'Пермит', stage: 'Загрузить пермит', pending: true, reason: 'undated', version: 1 },
    ],
    comparisons: { 'id:82': [{ id: 'legacy:82', C: '#Pair', L: 500, Z: 0, E: '2026-11-01' }] },
  });
  expect(await screen.findByText(/Реестр · 01.11.2026/)).toBeInTheDocument();
  expect(screen.queryByText('Open permit')).toBeNull();
  fireEvent.click(screen.getByText(/^Пермит · 1$/));
  expect(screen.getByText('Open permit')).toBeInTheDocument();
  expect(screen.getByText('Пермит · Загрузить пермит')).toBeInTheDocument();
  expect(screen.queryByText('Pair')).toBeNull();
});

it('labels monthly overhead as a share of period revenue without a project margin', async () => {
  const overhead = { overhead: true, rows: 1, L: 0, AG: 3456.96, AH: 2.67, AI: -3456.96 };
  open('/installation?dashboard=sheet&month=9', {
    ...sample,
    months: sample.months.map((m) => ({
      ...m, types: { 'Прочие расходы отдела': overhead, Прочее: { rows: 0 } },
    })),
  });
  expect(await screen.findByText('от выручки периода')).toBeInTheDocument();
  expect(screen.getByText('2.67%')).toBeInTheDocument();
  expect(screen.getByText('Влияние на прибыль').closest('td')).not.toHaveTextContent('Маржа');
  expect(screen.queryByText('Прочее')).toBeNull();
});

it('distinguishes miscellaneous work and monthly overhead in both dashboard tables', async () => {
  const types = {
    Прочее: { count: 1, rows: 1, L: 2023 },
    'Прочие расходы отдела': { overhead: true, rows: 1, AG: 2734.66 },
  };
  open('/installation?dashboard=sheet&month=11', {
    ...sample, months: sample.months.map((m) => ({ ...m, types })),
  });
  expect(await screen.findAllByText('Прочие типы работ', { selector: 'th' })).toHaveLength(2);
  expect(screen.getAllByText('Прочие расходы отдела', { selector: 'th' })).toHaveLength(2);
});

it('moves only the selected row after explicit confirmation, or cancels without posting', async () => {
  const post = vi.spyOn(http, 'post').mockResolvedValue({});
  const proto = HTMLDialogElement.prototype;
  const { showModal, close } = proto;
  proto.showModal = function () {
    this.setAttribute('open', '');
  };
  proto.close = function () { this.removeAttribute('open'); };
  open('/installation/projects?month=11', { ...sample, crm: true, can_manage: true });
  const remove = await screen.findByRole('button', { name: 'Удалить Test project' });
  fireEvent.click(remove);
  expect(screen.getByRole('dialog')).toBeInTheDocument();
  expect(screen.getByText('Отмена')).toHaveFocus();
  fireEvent.click(screen.getByText('Отмена'));
  expect(post).not.toHaveBeenCalled();
  fireEvent.click(remove);
  vi.mocked(http.get).mockResolvedValue({
    ...sample, crm: true, can_manage: true, trash: [{
      id: 'id:4', C: 'Deleted', version: 5, deleted_at: '2026-12-16T12:00:00Z',
    }],
  });
  fireEvent.click(screen.getByText('Переместить в корзину'));
  await screen.findByText('Строка перенесена в корзину');
  expect(post).toHaveBeenCalledWith('/installation/projects/id%3A4/trash', { version: 4, confirmed: true });
  fireEvent.click(screen.getByText(/^Корзина · /));
  fireEvent.click(await screen.findByRole('button', { name: 'Восстановить Deleted' }));
  expect(screen.queryByLabelText('Монтаж · Deleted')).toBeNull();
  fireEvent.click(screen.getByText('Восстановить строку'));
  await screen.findByText('Строка восстановлена');
  expect(post).toHaveBeenCalledWith('/installation/projects/id%3A4/restore', { version: 5, confirmed: true });
  Object.assign(proto, { showModal, close });
});

it('opens a full-year search from review without carrying its reason filter', async () => {
  open('/installation/projects?month=review&reason=similar', {
    ...sample, crm: true,
    review: [{ C: '#20605 - B2B', A: '55', id: 'id:55', pending: true, reason: 'similar', version: 1 }],
    comparisons: { 'id:55': [{ id: 'legacy:15', C: '20605' }] },
  });
  const link = await screen.findByText('Найти за все годы ↗');
  for (const el of [link, screen.getByText('Найти в реестре ↗')]) {
    expect(el).toHaveAttribute('target', '_blank');
    expect(el).toHaveAttribute('href', '/installation/projects?month=search&q=%2320605');
  }
  const form = screen.getByRole('search') as HTMLFormElement;
  expect(form.target).toBe('_blank');
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: '20605' } });
  expect(Object.fromEntries(new FormData(form))).toEqual({ month: 'search', q: '20605' });
  expect(screen.getByLabelText('Причина')).toHaveValue('similar');
});

it('groups exact numbers across years and queues and keeps trash separate', async () => {
  const row = { C: '# 20605', A: '123', id: 'id:123', E: '2026-02-15', version: 1 };
  open('/installation/projects?month=search&q=%2320605', {
    ...sample, crm: true, can_manage: true,
    months: sample.months.map((m) => ({ ...m, rows: m.month === 2 ? [row] : [] })),
    history: [{ ...row, id: 'legacy:1', C: '20605 FIN', E: '2024-02-01' }],
    undated: [{ ...row, id: 'id:123_beton', C: '#20605 бетон', E: null }],
    review: [{ ...row, id: 'id:78', C: '#20605 - B2B', pending: true, reason: 'similar' },
      { ...row, id: 'id:80', C: '#206050', pending: true }],
    trash: [{ ...row, id: 'id:79', C: '#20605/2', deleted_at: '2026-01-01' }],
  });
  expect(await screen.findByText('Найдено строк · 5.')).toBeInTheDocument();
  expect(screen.getByText('В реестре · 2024 · 1')).toBeInTheDocument();
  expect(screen.getByText('В реестре · без окончания · 1')).toBeInTheDocument();
  expect(screen.getByText('Корзина · вне итогов · 1')).toBeInTheDocument();
  expect(screen.queryByText('#206050')).toBeNull();
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'fin' } });
  expect(screen.getByText('Найдено строк · 1.')).toBeInTheDocument();
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: '' } });
  expect(screen.getByText('Введите запрос для поиска.')).toBeInTheDocument();
});

it('shows both open parts in their start month and keeps them outside the totals', async () => {
  const main = { id: 'id:12', A: '12', C: '#5172', D: '2026-12-17', version: 1 };
  const motor = { ...main, id: 'id:12_motorized', A: '12_motorized', C: '#5172 Motorized',
    pending: true, reason: 'started', origin_queue: 'crm' };
  open('/installation/projects?year=2026&month=12', {
    ...sample, crm: true, undated: [main, ...sample.undated], review: [motor],
  });
  expect(await screen.findByText('#5172')).toBeInTheDocument();
  expect(screen.getByText('#5172 Motorized')).toBeInTheDocument();
  expect(screen.getAllByText('17.12.2026')).toHaveLength(2);
  expect(screen.queryByText(/Unknown/)).toBeNull();
  fireEvent.click(screen.getByText('На проверке за период · 1', { selector: 'button' }));
  expect(screen.queryByText('#5172')).toBeNull();
  expect(screen.getByText('#5172 Motorized')).toBeInTheDocument();
  expect(screen.queryByText('Итого за месяц')).toBeNull();
  fireEvent.click(screen.getByText('Поступления CRM · 1'));
  expect(screen.getByText('Начало · 12.2026 ↗')).toHaveAttribute('href', '/installation/projects?year=2026&month=12');
});

it('orders CRM arrivals by first appearance and separates older imports', async () => {
  const base = { version: 1, pending: true, reason: 'started', origin_queue: 'crm' };
  open('/installation/projects?month=incoming', {
    ...sample, crm: true, review: [
      { ...base, id: 'id:1', C: 'Old', origin_queue: 'import' },
      { ...base, id: 'id:2', C: 'Earlier', received_at: '2026-12-17T01:00:00Z' },
      { ...base, id: 'id:3', C: 'Recent', received_at: '2026-12-17T02:00:00Z' },
      { ...base, id: 'id:4', C: 'Untracked' },
    ],
  });
  expect(await screen.findByText('Recent')).toBeInTheDocument();
  expect(screen.getByText('Recent').compareDocumentPosition(screen.getByText('Earlier')) &
    Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.queryByText('Old')).toBeNull();
  expect(screen.getByText(/После импорта · время неизвестно/)).toBeInTheDocument();
  fireEvent.click(screen.getByText('На проверке · 4', { selector: 'button' }));
  fireEvent.change(screen.getByLabelText('Источник'), { target: { value: 'import' } });
  expect(screen.getByText('Old')).toBeInTheDocument();
  expect(screen.queryByText('Recent')).toBeNull();
});
