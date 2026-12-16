import type { GanttSettings } from '../../../api/gantt';

/** Runs one settings change, then the page reads the settings back. */
export type RunAction = (action: () => Promise<unknown>) => Promise<void>;

export interface TabProps {
  settings: GanttSettings;
  run: RunAction;
}
