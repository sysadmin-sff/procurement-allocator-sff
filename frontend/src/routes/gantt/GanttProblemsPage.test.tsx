import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { ganttApi } from '../../api/gantt';
import { GanttProblemsPage } from './GanttProblemsPage';

vi.mock('../../api/gantt', () => ({
  ganttApi: { problems: vi.fn() },
}));

describe('GanttProblemsPage', () => {
  it('lists missing amo fields first, with the incomplete works and new values', async () => {
    vi.mocked(ganttApi.problems).mockResolvedValue({
      works: [
        {
          work_id: 'w1',
          lead_id: 8,
          label: '#8 доп 2',
          kind: 'dop_mount',
          flags: ['invalid_days'],
          deal_url: 'https://screenfactory.amocrm.ru/leads/detail/8',
        },
      ],
      crews_needs_review: [{ id: 'c1', name: 'Бригада 15 - Горацио' }],
      new_statuses: ['Инспекция не пройдена'],
      missing_fields: ['region'],
    });

    render(
      <MemoryRouter>
        <GanttProblemsPage />
      </MemoryRouter>,
    );

    const fields = await screen.findByRole('region', { name: /Поля amo не найдены/ });
    expect(within(fields).getByText(/region/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '#8 доп 2' })).toHaveAttribute(
      'href',
      'https://screenfactory.amocrm.ru/leads/detail/8',
    );
    expect(screen.getByText('дни не читаются')).toBeInTheDocument();
    expect(screen.getByText('Бригада 15 - Горацио')).toBeInTheDocument();
    expect(screen.getByText('Инспекция не пройдена')).toBeInTheDocument();
  });
});
