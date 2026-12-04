import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../api/client';
import { measurementsApi } from '../../api/measurements';
import { MeasurementsPage } from './MeasurementsPage';
import { pdfFileName } from './MetricsPdfButton';
import { monthMetrics } from './fixtures';

vi.mock('../../api/measurements', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../api/measurements')>()),
  measurementsApi: {
    access: vi.fn(),
    metrics: vi.fn(),
    metricsPdf: vi.fn(),
    visits: vi.fn(),
    status: vi.fn(),
  },
}));

const metricsMock = vi.mocked(measurementsApi.metrics);
const pdfMock = vi.mocked(measurementsApi.metricsPdf);

function renderPage(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/measurements" element={<MeasurementsPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('«Сформировать PDF» (ADR-0063)', () => {
  let saved: { href: string; download: string }[];

  beforeEach(() => {
    metricsMock.mockReset();
    pdfMock.mockReset();
    saved = [];
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:pdf');
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      saved.push({ href: this.href, download: this.download });
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('downloads the PDF for the applied filter, named after the requested range', async () => {
    const user = userEvent.setup();
    metricsMock.mockResolvedValue(monthMetrics());
    pdfMock.mockResolvedValue(new Blob(['%PDF'], { type: 'application/pdf' }));
    renderPage('/measurements?from=2026-10-01&to=2026-10-31&group_by=week&measurer=Nazar');

    await user.click(await screen.findByRole('button', { name: 'Сформировать PDF' }));

    await waitFor(() => expect(saved).toHaveLength(1));
    expect(pdfMock).toHaveBeenCalledWith({
      from: '2026-10-01',
      to: '2026-10-31',
      group_by: 'week',
      measurer: 'Nazar',
    });
    expect(saved[0]).toEqual({ href: 'blob:pdf', download: 'Замеры 01.10–31.10.2026.pdf' });
    expect(screen.getByRole('button', { name: 'Сформировать PDF' })).toBeEnabled();
  });

  it('is disabled until the numbers are loaded', async () => {
    metricsMock.mockReturnValue(new Promise(() => {}));
    renderPage('/measurements');

    expect(await screen.findByRole('button', { name: 'Сформировать PDF' })).toBeDisabled();
  });

  it('shows the API message when the PDF cannot be built', async () => {
    const user = userEvent.setup();
    metricsMock.mockResolvedValue(monthMetrics());
    pdfMock.mockRejectedValue(
      new ApiError(503, { detail: 'PDF недоступен: на сервере нет шрифта с кириллицей' }),
    );
    renderPage('/measurements?from=2026-10-01&to=2026-10-31');

    await user.click(await screen.findByRole('button', { name: 'Сформировать PDF' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'PDF недоступен: на сервере нет шрифта с кириллицей',
    );
    expect(saved).toHaveLength(0);
  });
});

describe('pdfFileName', () => {
  it('names the file after the range, the year once within one year', () => {
    expect(pdfFileName('2026-11-01', '2026-11-30')).toBe('Замеры 01.11–30.11.2026.pdf');
    expect(pdfFileName('2025-12-29', '2026-01-04')).toBe('Замеры 29.12.2025–04.01.2026.pdf');
  });
});
