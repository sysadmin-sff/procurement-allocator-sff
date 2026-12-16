import { useLiveRefresh } from '../../hooks/useLiveRefresh';
import { Link } from 'react-router-dom';
import { ganttApi } from '../../api/gantt';
import { EmptyState } from '../../components/EmptyState';
import { ErrorBanner } from '../../components/ErrorBanner';
import { useMeasurementsRequest } from '../measurements/useMeasurementsRequest';
import { flagLabel } from './format';
import styles from './Gantt.module.css';

/* «Проблемы» of the gantt (design §6.1, §6.4): works amo filled in only
   partly, crews new in amo, statuses that no group knows. */
export function GanttProblemsPage() {
  const request = useMeasurementsRequest('problems', () => ganttApi.problems());
  const data = request.data;
  useLiveRefresh('gantt', request.reload);

  return (
    <div className={styles.page}>
      <div className={styles.toolbar}>
        <div className={styles.toolbarLine}>
          <Link className={styles.toolButton} to="/gantt">
            ← Гант
          </Link>
          <h1 className={styles.title}>Проблемы Ганта</h1>
        </div>
      </div>
      {request.status === 'error' && <ErrorBanner error={request.error} />}
      {data && (
        <div className={styles.toolbar}>
          {data.missing_fields.length > 0 && (
            <section aria-label="Поля amo не найдены">
              <h2 className={styles.cardTitle}>Поля amo не найдены ({data.missing_fields.length})</h2>
              <p className={styles.synced}>
                Поле удалено, пересоздано или сменило тип: работы, которые от него зависят, могут
                пропасть с Ганта. Нужна правка номеров полей в настройках воркера.
              </p>
              <ul className={styles.problemsList}>
                {data.missing_fields.map((name) => (
                  <li key={name}>{name}</li>
                ))}
              </ul>
            </section>
          )}
          <section>
            <h2 className={styles.cardTitle}>Неполные работы ({data.works.length})</h2>
            {data.works.length === 0 ? (
              <p className={styles.synced}>Нет.</p>
            ) : (
              <ul className={styles.problemsList}>
                {data.works.map((work) => (
                  <li key={work.work_id}>
                    <a href={work.deal_url} target="_blank" rel="noopener">
                      {work.label}
                    </a>
                    <span className={styles.flag}>
                      {work.flags.map((flag) => flagLabel(flag)).join(', ')}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section>
            <h2 className={styles.cardTitle}>Новые бригады из amo ({data.crews_needs_review.length})</h2>
            {data.crews_needs_review.length === 0 ? (
              <p className={styles.synced}>Нет.</p>
            ) : (
              <ul className={styles.problemsList}>
                {data.crews_needs_review.map((crew) => (
                  <li key={crew.id}>{crew.name}</li>
                ))}
              </ul>
            )}
          </section>
          <section>
            <h2 className={styles.cardTitle}>Статусы без группы ({data.new_statuses.length})</h2>
            {data.new_statuses.length === 0 ? (
              <p className={styles.synced}>Нет.</p>
            ) : (
              <ul className={styles.problemsList}>
                {data.new_statuses.map((status) => (
                  <li key={status}>{status}</li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}
      {data &&
        data.missing_fields.length === 0 &&
        data.works.length === 0 &&
        data.crews_needs_review.length === 0 &&
        data.new_statuses.length === 0 && (
          <EmptyState title="Проблем нет" description="Все работы из amo разложены по бригадам." />
        )}
    </div>
  );
}
