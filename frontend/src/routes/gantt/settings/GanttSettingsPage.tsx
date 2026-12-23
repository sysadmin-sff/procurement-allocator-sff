import { useState } from 'react';
import { useCurrentUser } from '../../../auth/AuthContext';
import { Link, Navigate } from 'react-router-dom';
import { ganttSettingsApi } from '../../../api/gantt';
import { ErrorBanner } from '../../../components/ErrorBanner';
import { useMeasurementsRequest } from '../../measurements/useMeasurementsRequest';
import { canEditGantt } from '../access';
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
  const { role } = useCurrentUser();
  if (!canEditGantt(role) || (!crewsOnly && role === 'project_manager')) {
    return <Navigate to="/gantt" replace />;
  }
  return <SettingsContent crewsOnly={crewsOnly} />;
}

function SettingsContent({ crewsOnly }: { crewsOnly: boolean }) {
  const [tab, setTab] = useState<TabKey>('crews');
  const [version, setVersion] = useState(0);
  const request = useMeasurementsRequest(`${crewsOnly ? 'crews' : 'settings'}-${version}`, async () =>
    crewsOnly
      ? { directory: await ganttSettingsApi.getCrews(), full: null }
      : { directory: null, full: await ganttSettingsApi.get() },
  );
  const [actionError, setActionError] = useState<unknown>(null);
  const settings = request.data?.full;
  const directory = request.data?.directory ?? settings;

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
      {directory && (
        <div className={styles.panel} role="tabpanel">
          {(crewsOnly || tab === 'crews') && <CrewsTab settings={directory} run={run} />}
          {settings && tab === 'sections' && <SectionsTab settings={settings} run={run} />}
          {settings && tab === 'statuses' && <StatusGroupsTab settings={settings} run={run} />}
          {settings && tab === 'general' && <GeneralTab settings={settings} />}
          {settings && tab === 'sync' && <SyncTab />}
        </div>
      )}
    </div>
  );
}
