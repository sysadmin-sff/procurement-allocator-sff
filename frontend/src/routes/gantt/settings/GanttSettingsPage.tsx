import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ganttSettingsApi } from '../../../api/gantt';
import { ErrorBanner } from '../../../components/ErrorBanner';
import { useMeasurementsRequest } from '../../measurements/useMeasurementsRequest';
import { CrewsTab } from './CrewsTab';
import { GeneralTab } from './GeneralTab';
import { SectionsTab } from './SectionsTab';
import { StatusGroupsTab } from './StatusGroupsTab';
import { SyncTab } from './SyncTab';
import gantt from '../Gantt.module.css';
import styles from './Settings.module.css';

const TABS = [
  { key: 'crews', label: 'Бригады' },
  { key: 'sections', label: 'Секции' },
  { key: 'statuses', label: 'Статусы' },
  { key: 'general', label: 'Общие' },
  { key: 'sync', label: 'Синхронизация' },
] as const;

type TabKey = (typeof TABS)[number]['key'];

export function GanttSettingsPage({ crewsOnly = false }: { crewsOnly?: boolean }) {
  const [tab, setTab] = useState<TabKey>('crews');
  const [version, setVersion] = useState(0);
  const request = useMeasurementsRequest(`settings-${version}`, () => ganttSettingsApi.get());
  const [actionError, setActionError] = useState<unknown>(null);
  const settings = request.data;

  /** Runs one change, then reads the settings back. */
  async function run(action: () => Promise<unknown>) {
    setActionError(null);
    try {
      await action();
    } catch (error) {
      setActionError(error);
    }
    setVersion((n) => n + 1);
  }

  return (
    <div className={gantt.page}>
      <div className={gantt.toolbar}>
        <div className={gantt.toolbarLine}>
          <Link className={gantt.toolButton} to="/gantt">
            ← Гант
          </Link>
          <h1 className={gantt.title}>{crewsOnly ? 'Бригады на графике' : 'Настройки Ганта'}</h1>
        </div>
        {!crewsOnly && (
          <div className={styles.tabs} role="tablist">
            {TABS.map((item) => (
              <button
                key={item.key}
                type="button"
                role="tab"
                aria-selected={tab === item.key}
                className={tab === item.key ? styles.tabActive : styles.tab}
                onClick={() => setTab(item.key)}
              >
                {item.label}
              </button>
            ))}
          </div>
        )}
      </div>
      {actionError != null && <ErrorBanner error={actionError} />}
      {request.status === 'error' && <ErrorBanner error={request.error} />}
      {settings && (
        <div className={styles.panel} role="tabpanel">
          {(crewsOnly || tab === 'crews') && <CrewsTab settings={settings} run={run} />}
          {!crewsOnly && tab === 'sections' && <SectionsTab settings={settings} run={run} />}
          {!crewsOnly && tab === 'statuses' && <StatusGroupsTab settings={settings} run={run} />}
          {!crewsOnly && tab === 'general' && <GeneralTab settings={settings} />}
          {!crewsOnly && tab === 'sync' && <SyncTab />}
        </div>
      )}
    </div>
  );
}
