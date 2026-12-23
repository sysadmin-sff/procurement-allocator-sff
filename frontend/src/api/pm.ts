import { http } from './client';
import type { PanelApi, PmSnapshot } from '../routes/pm/Panel';

/* «Контроль PM» (ADR-0091). Все проценты и группы считает backend/app/pm/report.py. */
export const pmApi: PanelApi = {
  load: () => http.get<PmSnapshot>('/pm'),
  addNote: (task, snapshot, note) =>
    http.post<PmSnapshot>(`/pm/tasks/${task}/notes`, { snapshot, note }),
};
