import { useCurrentUser } from '../../auth/AuthContext';
import { canEditGantt } from './access';
import { useLiveRefresh } from '../../hooks/useLiveRefresh';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '../../api/client';
import { ganttApi, type GanttBar as GanttBarData, type GanttTimeline } from '../../api/gantt';
import { Button } from '../../components/Button';
import { EmptyState } from '../../components/EmptyState';
import { ErrorBanner } from '../../components/ErrorBanner';
import { useMeasurementsRequest } from '../measurements/useMeasurementsRequest';
import { GanttGrid } from './GanttGrid';
import { GanttToolbar, type Option } from './GanttToolbar';
import { timelineQuery, useGanttUrlState } from './useGanttUrlState';
import { WorkCard } from './WorkCard';
import styles from './Gantt.module.css';

/* Screen «Гант» (ADR-0065, design §8.2): view only. Every bar, lane and
   counter is a field of GET /gantt/timeline — nothing is derived here. */

function LoadError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  if (error instanceof ApiError && error.status === 403) {
    return <EmptyState title="Нет доступа к разделу «Гант»" description="Доступ выдаёт администратор." />;
  }
  if (error instanceof ApiError && error.status === 404) {
    return <EmptyState title="Раздел «Гант» выключен" description="Модуль не включён на этом сервере." />;
  }
  return (
    <div>
      <ErrorBanner error={error} />
      <Button variant="secondary" onClick={onRetry}>
        Повторить
      </Button>
    </div>
  );
}

/** Keeps every option seen so far: a filtered response lists only what the
 * filter let through, and the select must still offer the rest. */
function useKnownOptions(timeline: GanttTimeline | null) {
  const [sections, setSections] = useState<Map<string, string>>(new Map());
  const [crews, setCrews] = useState<Map<string, string>>(new Map());

  useEffect(() => {
    if (!timeline) return;
    setSections((prev) => {
      const next = new Map(prev);
      for (const section of timeline.sections) if (section.id) next.set(section.id, section.name);
      return next.size === prev.size ? prev : next;
    });
    setCrews((prev) => {
      const next = new Map(prev);
      for (const section of timeline.sections) for (const crew of section.crews) next.set(crew.id, crew.name);
      return next.size === prev.size ? prev : next;
    });
  }, [timeline]);

  const toOptions = (map: Map<string, string>): Option[] =>
    [...map].map(([value, label]) => ({ value, label }));
  return { sections: toOptions(sections), crews: toOptions(crews) };
}

export function GanttPage() {
  const { view, update } = useGanttUrlState();
  const editable = canEditGantt(useCurrentUser().role);
  const [savingDay, setSavingDay] = useState(false);
  const [dayError, setDayError] = useState<unknown>(null);
  const query = timelineQuery(view);
  const key = JSON.stringify(query);
  const request = useMeasurementsRequest(key, () => ganttApi.timeline(query));
  const timeline = request.data;
  const refresh = request.reload;
  async function setDayOff(date: string, marked: boolean) {
    if (savingDay) return;
    setDayError(null);
    setSavingDay(true);
    try {
      await ganttApi.setDayOff(date, marked);
      refresh();
    } catch (error) {
      setDayError(error);
    } finally {
      setSavingDay(false);
    }
  }
  useLiveRefresh('gantt', refresh);
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') refresh();
    }, 120_000);
    return () => window.clearInterval(timer);
  }, [refresh]);
  const known = useKnownOptions(timeline);
  const [selected, setSelected] = useState<GanttBarData | null>(null);
  const activeBar = selected && timeline?.sections.flatMap((s) => s.crews)
    .flatMap((c) => c.bars).find((bar) => bar.work_id === selected.work_id);
  const gridRef = useRef<HTMLDivElement>(null);

  const regions = timeline?.regions ?? [];
  const regionOptions = view.region.filter((region) => !regions.includes(region)).concat(regions);

  const scrollToMatch = useCallback(() => {
    const first = gridRef.current?.querySelector<HTMLElement>('[data-match="true"]');
    first?.scrollIntoView?.({ block: 'center', inline: 'center', behavior: 'smooth' });
    first?.focus();
  }, []);
  const draft = useRef(false);
  const markDraft = useCallback((dirty: boolean) => { draft.current = dirty; }, []);
  const selectCard = useCallback((next: GanttBarData | null) => {
    if (next?.work_id === selected?.work_id) return;
    if (draft.current && !window.confirm('Закрыть карточку без сохранения комментариев?')) return;
    draft.current = false;
    setSelected(next);
  }, [selected]);
  const closeCard = useCallback(() => selectCard(null), [selectCard]);

  if (request.status === 'error') {
    return (
      <div className={styles.page}>
        <LoadError error={request.error} onRetry={request.reload} />
      </div>
    );
  }

  return (
    <div className={styles.page}>
      <GanttToolbar
        view={view}
        update={update}
        timeline={timeline}
        sections={known.sections}
        crews={known.crews}
        legend={timeline?.legend ?? []}
        regions={regionOptions}
        onSearchEnter={scrollToMatch}
      />
      <ErrorBanner error={dayError} />
      <div ref={gridRef}>
        {timeline == null ? (
          <div className={styles.empty}>Загрузка…</div>
        ) : timeline.sections.length === 0 ? (
          <EmptyState title="Нет бригад" description="Под выбранные фильтры не попала ни одна бригада." />
        ) : (
          <GanttGrid
            onDayOff={editable ? setDayOff : undefined}
            dayBusy={savingDay || request.status === 'loading'}
            reload={request.reload}
            timeline={timeline}
            search={view.q}
            selectedId={selected?.work_id ?? null}
            onSelect={selectCard}
          />
        )}
      </div>
      {selected && (
        <WorkCard
          key={selected.work_id}
          bar={activeBar ?? selected}
          revision={activeBar
            ? JSON.stringify([activeBar.version, activeBar.materials_status, activeBar.status, activeBar.deal_statuses, activeBar.responsible_id])
            : timeline?.synced_at}
          onDraft={markDraft}
          workId={selected.work_id}
          label={selected.label}
          resizeVersion={activeBar?.resizable ? activeBar.version : undefined}
          reload={refresh}
          onClose={closeCard}
        />
      )}
    </div>
  );
}
