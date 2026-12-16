import { ganttApi } from '../../../api/gantt';
import { ErrorBanner } from '../../../components/ErrorBanner';
import { useMeasurementsRequest } from '../../measurements/useMeasurementsRequest';
import styles from './Settings.module.css';

const STREAM_LABEL: Record<string, string> = {
  poll: 'Опрос сделок',
  reference: 'Справочники amo',
  reconcile: 'Ночная сверка',
};

const DATE_TIME = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'America/New_York',
  day: '2-digit',
  month: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

function when(iso: string | null): string {
  return iso ? DATE_TIME.format(new Date(iso)) : '—';
}

/* State of the gantt worker (GET /gantt/status), New York time. */
export function SyncTab() {
  const request = useMeasurementsRequest('status', () => ganttApi.status());
  const data = request.data;

  if (request.status === 'error') return <ErrorBanner error={request.error} />;
  if (!data) return <p className={styles.hint}>Загрузка…</p>;

  return (
    <div className={styles.stack}>
      <p className={styles.hint}>Последняя успешная синхронизация: {when(data.last_sync_at)}</p>
      <table className={styles.table}>
        <thead>
          <tr>
            <th>Поток</th>
            <th>Успех</th>
            <th>Попытка</th>
            <th>Статус</th>
            <th>Ошибок подряд</th>
            <th>Пульс</th>
          </tr>
        </thead>
        <tbody>
          {data.streams.map((stream) => (
            <tr key={stream.stream}>
              <td>{STREAM_LABEL[stream.stream] ?? stream.stream}</td>
              <td>{when(stream.last_success_at)}</td>
              <td>{when(stream.last_attempt_at)}</td>
              <td>
                {stream.last_status ?? '—'}
                {stream.last_http_status ? ` (HTTP ${stream.last_http_status})` : ''}
              </td>
              <td>{stream.consecutive_failures}</td>
              <td>{when(stream.heartbeat_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h2 className={styles.subTitle}>Журнал</h2>
      <table className={styles.table}>
        <thead>
          <tr>
            <th>Начало</th>
            <th>Источник</th>
            <th>Результат</th>
            <th>Сделок</th>
            <th>Работ изменено</th>
            <th>мс</th>
            <th>Ошибка</th>
          </tr>
        </thead>
        <tbody>
          {data.recent.map((entry) => (
            <tr key={`${entry.started_at}-${entry.source}`}>
              <td>{when(entry.started_at)}</td>
              <td>{entry.source}</td>
              <td>{entry.result}</td>
              <td>{entry.leads_seen}</td>
              <td>{entry.works_changed}</td>
              <td>{entry.duration_ms}</td>
              <td>{entry.error_class ?? ''}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
