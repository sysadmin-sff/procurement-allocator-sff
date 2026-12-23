import { http } from './client';
import type { PanelApi, PmSnapshot } from '../routes/pm/Panel';

/* «Контроль PM» (ADR-0091). Все проценты и группы считает backend/app/pm/report.py. */
export const pmApi: PanelApi = {
  load: (query = '') => http.get<PmSnapshot>('/pm' + query),
  decide: (body, query) => http.post<PmSnapshot>('/pm/verdict' + query, body),
  addNote: (task, snapshot, note, query) =>
    http.post<PmSnapshot>(`/pm/tasks/${task}/notes` + query, {
      snapshot,
      note,
    }),
};
