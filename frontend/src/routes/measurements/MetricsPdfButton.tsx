import { useState } from 'react';
import { ApiError } from '../../api/client';
import { measurementsApi, type MeasurementsMetricsQuery } from '../../api/measurements';
import { Button } from '../../components/Button';
import { formatDate, formatRange } from './format';
import styles from './Measurements.module.css';

/** «Замеры 01.11–30.11.2026.pdf»: the requested range, the year once if shared. */
export function pdfFileName(from: string, to: string): string {
  const range = formatRange(from, to);
  const sameYear = from.slice(0, 4) === to.slice(0, 4);
  return `Замеры ${sameYear ? `${range}.${to.slice(0, 4)}` : range}.pdf`;
}

function saveBlob(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

interface Props {
  /** The applied filter of the page (URL), the same the numbers on screen use. */
  query: MeasurementsMetricsQuery;
  /** `requested` of the loaded response: the range the PDF is named after. */
  requested: { from: string; to: string } | undefined;
}

/** «Сформировать PDF» (ADR-0063): the backend builds the file from the same
 * metrics; nothing is computed here. */
export function MetricsPdfButton({ query, requested }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function download() {
    if (requested == null) return;
    setBusy(true);
    setError(null);
    try {
      const blob = await measurementsApi.metricsPdf(query);
      saveBlob(blob, pdfFileName(requested.from, requested.to));
    } catch (caught) {
      setError(
        caught instanceof ApiError ? caught.message : 'Не удалось сформировать PDF. Попробуйте ещё раз.',
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={styles.pdfAction}>
      <Button
        type="button"
        variant="secondary"
        disabled={busy || requested == null}
        onClick={() => void download()}
        title={requested != null ? `PDF за ${formatDate(requested.from)}–${formatDate(requested.to)}` : undefined}
      >
        {busy ? 'Формируем PDF…' : 'Сформировать PDF'}
      </Button>
      {error != null && (
        <div className={styles.pdfError} role="alert">
          {error}
        </div>
      )}
    </div>
  );
}
