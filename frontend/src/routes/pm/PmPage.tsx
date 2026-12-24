import { pmApi } from '../../api/pm';
import { Panel } from './Panel';
import { useSearchParams } from 'react-router-dom';
import { Observer } from './Observer';
import { Analysis } from './Analysis';
import './observer.css';

export function PmPage() {
  const [query] = useSearchParams();
  const observing = query.get('tab') === 'observer';
  const analysis = observing && query.get('analysis') === '1';
  if (analysis) return <Analysis />;
  if (observing) return <Observer pilot={query.get('pilot') === '1'} />;
  return <Panel api={pmApi} embedded />;
}
