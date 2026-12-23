import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { http } from '../../api/client';
import type { UserRole } from '../../api/types';
import { AuthContext } from '../../auth/AuthContext';
import { HistoryPage } from './HistoryPage';

function open(role: UserRole, query = '') {
  const get = vi.spyOn(http, 'get').mockResolvedValue({
    start:'2026-12-14', end:'2026-12-14', total:1, works:['Монтаж'],
    items:[{id:'a', actor:'amo:2', name:'Анна', source:'amo', lead_id:15, number:'4672',
      at:'2026-12-15T04:59:00Z', state:'pending',
      changes:[{kind:'days', work:'Монтаж', label:'Дней', before:'2', after:'3'}]}],
    summary:[{name:'Иван',actor:'user:2',fields:2,deals:1}],
  });
  render(<MemoryRouter initialEntries={['/gantt/history'+query]}>
    <AuthContext.Provider value={{id:'x',role,name:'Test',email:'x@example.org'}}>
      <Routes>
        <Route path="/gantt/history" element={<HistoryPage/>}/>
        <Route path="/gantt" element={<p>График</p>}/>
      </Routes>
    </AuthContext.Provider>
  </MemoryRouter>);
  return get;
}
afterEach(() => vi.restoreAllMocks());

it.each(['employee','gantt_viewer','project_manager'] as const)('blocks global history for %s', async role=>{
  const get = open(role);
  expect(await screen.findByText('График')).toBeInTheDocument();
  expect(get).not.toHaveBeenCalled();
});

it('blocks a manager opening a direct work link', async ()=>{
  const get = open('project_manager','?lead_id=15&work_id=abc');
  expect(await screen.findByText('График')).toBeInTheDocument();
  expect(get).not.toHaveBeenCalled();
});

it.each(['admin','superadmin'] as const)('opens deal history for %s', async role=>{
  const get = open(role,'?lead_id=15&work_id=abc');
  expect(await screen.findByText('Требует сверки')).toBeInTheDocument();
  expect(screen.getByText('Активность сотрудников')).toBeInTheDocument();
  await userEvent.click(screen.getByText('Вся сделка'));
  await waitFor(()=>expect(get).toHaveBeenCalledWith('/gantt/history?lead_id=15'));
});

it('filters the journal by employee', async ()=>{
  const get=open('admin');
  await userEvent.click(await screen.findByText('Иван · Гант'));
  await waitFor(()=>expect(get).toHaveBeenCalledWith('/gantt/history?actor=user%3A2'));
});
