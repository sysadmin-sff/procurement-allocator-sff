import { pmApi } from '../../api/pm';
import { Panel } from './Panel';
import { Navigate, useSearchParams } from 'react-router-dom';
import { useCurrentUser } from '../../auth/AuthContext';
import { Observer } from './Observer';
import { Analysis } from './Analysis';
import './observer.css';

export function PmPage() {
  const [query] = useSearchParams();
  const { role } = useCurrentUser();
  const observing = query.get('tab') === 'observer';
  const analysis = observing && query.get('analysis') === '1';
  // ADR-0107: these tabs are owner-only; the API enforces the same rule.
  if (observing && role !== 'superadmin') return <Navigate to="/pm" replace />;
  if (analysis) return <Analysis />;
  if (observing) return <Observer pilot={query.get('pilot') === '1'} />;
  return <Panel api={pmApi} embedded />;
}
