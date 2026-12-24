import { pmApi } from '../../api/pm';
import { Panel } from './Panel';
import { useSearchParams } from 'react-router-dom';
import { Observer } from './Observer';
import './observer.css';

export function PmPage() {
  const [query, setQuery] = useSearchParams();
  const observing = query.get('tab') === 'observer';
  return (
    <>
      <nav aria-label="Контроль PM" className="pm-tabs">
        <button aria-pressed={!observing} onClick={() => setQuery({})}>
          Показатели PM
        </button>
        <button
          aria-pressed={observing}
          onClick={() => setQuery({ tab: 'observer' })}
        >
          Наблюдатель
        </button>
      </nav>
      {observing ? (
        <Observer pilot={query.get('pilot') === '1'} />
      ) : (
        <Panel api={pmApi} embedded />
      )}
    </>
  );
}
