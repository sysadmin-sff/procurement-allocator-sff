import { render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { GanttGrid } from './GanttGrid';
import { monthTimeline } from './fixtures';

function renderGrid(search = '') {
  const onSelect = vi.fn();
  const view = render(<GanttGrid timeline={monthTimeline()} search={search} onSelect={onSelect} />);
  return { ...view, onSelect };
}

describe('GanttGrid', () => {
  it('renders a row for every crew under its section header', () => {
    renderGrid();

    expect(screen.getByText('Монтаж')).toBeInTheDocument();
    expect(screen.getByRole('rowheader', { name: /Бригада 1 - Шамиль/ })).toBeInTheDocument();
    expect(screen.getByRole('rowheader', { name: /Рори/ })).toBeInTheDocument();
    expect(screen.getByRole('rowheader', { name: /Хосе/ })).toBeInTheDocument();
    expect(screen.getByText(/Нет в справочнике/)).toHaveTextContent('⚠');
  });

  it('marks a crew that needs review as new', () => {
    renderGrid();

    expect(within(screen.getByRole('rowheader', { name: /Рори/ })).getByText('новая')).toBeInTheDocument();
  });

  it('places a bar by its columns and lane', () => {
    renderGrid();

    const first = screen.getByRole('button', { name: '#4672' });
    expect(first).toHaveTextContent('#4672');
    expect(first.style.gridColumn).toBe('3 / 8');
    expect(first.style.gridRow).toBe('1');
    expect(first.style.background).toBe('rgb(67, 160, 71)');

    const second = screen.getByRole('button', { name: '#4690 доп 1' });
    expect(second.style.gridColumn).toBe('5 / 7');
    expect(second.style.gridRow).toBe('2');
  });

  it('shows a cut marker for a bar running past the period', () => {
    renderGrid();

    expect(screen.getByRole('button', { name: '#4829' })).toHaveTextContent('▶');
  });

  it('describes the work in the hover hint', () => {
    renderGrid();

    const hint = screen.getByRole('button', { name: '#4690 доп 1' }).getAttribute('title');
    expect(hint).toContain('#4690 доп 1');
    expect(hint).toContain('Докрутить');
    expect(hint).toContain('03.12.2026 – 04.12.2026 (2 дн.)');
    expect(hint).toContain('Статус: Доп работы');
    expect(screen.getByRole('button', { name: '#4672' }).getAttribute('title')).toContain(
      'Материалы: Заказано',
    );
  });

  it('shows busy crews per day in the footer row', () => {
    renderGrid();

    const footer = screen.getByRole('row', { name: /Занято бригад/ });
    expect(within(footer).getByText('15')).toBeInTheDocument();
    const cells = within(footer).getAllByRole('cell');
    expect(cells.map((cell) => cell.textContent).slice(0, 5)).toEqual(['1', '1', '2', '2', '1']);
    expect(cells).toHaveLength(31);
  });

  it('highlights the today column', () => {
    const { container } = renderGrid();

    const today = container.querySelector('[data-date="2026-12-14"]');
    expect(today?.className).toMatch(/today/);
    expect(container.querySelector('[data-date="2026-12-13"]')?.className).not.toMatch(/today/);
  });

  it('highlights search matches and dims the rest', () => {
    renderGrid('#4690');

    expect(screen.getByRole('button', { name: '#4690 доп 1' })).toHaveAttribute('data-match', 'true');
    expect(screen.getByRole('button', { name: '#4672' })).toHaveAttribute('data-dim', 'true');
  });

  it('reports the clicked bar', () => {
    const { onSelect } = renderGrid();

    screen.getByRole('button', { name: '#4672' }).click();

    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ work_id: 'w-4672' }));
  });
});

it('keeps a readable key for a one-day additional work in quarter view', () => {
  const timeline = monthTimeline();
  timeline.period.kind = 'quarter';
  const bar = timeline.sections[0].crews[0].bars[1];
  bar.col_end = bar.col_start;
  const { container } = render(<GanttGrid timeline={timeline} search="" onSelect={vi.fn()} />);
  const block = container.querySelector('[data-work-id="w-4690-dop"]');
  expect(block).toHaveAttribute('draggable', 'false');
  expect(block?.textContent).toMatch(/^[0-9A-Z]$/);
  expect(screen.getByRole('button', { name: /#4690 доп 1.*03.12/ })).toHaveTextContent(block!.textContent!);
});

it('shows the project number and additional work number on a single day', () => {
  const timeline = monthTimeline();
  const bar = timeline.sections[0].crews[0].bars[1];
  bar.col_end = bar.col_start;
  const { container } = render(<GanttGrid timeline={timeline} search="" onSelect={vi.fn()} />);
  expect(container.querySelector('[data-work-id="w-4690-dop"]')).toHaveTextContent('4690 доп 1');
});
