import { pmApi } from '../../api/pm';
import { Panel } from './Panel';
import { useSearchParams } from 'react-router-dom';
import { Observer } from './Observer';
import { Analysis } from './Analysis';
import './observer.css';

export function PmPage() {
  const [query, setQuery] = useSearchParams();
  const observing = query.get('tab') === 'observer';
  const analysis = observing && query.get('analysis') === '1';
  return (
    <>
      <nav aria-label="Контроль PM" className="pm-tabs">
        <button aria-pressed={!observing} onClick={() => setQuery({})}>
          Показатели PM
        </button>
        <button
          aria-pressed={observing && !analysis}
          onClick={() => setQuery({ tab: 'observer' })}
        >
          Наблюдатель
        </button>
        <button
          aria-pressed={analysis}
          onClick={() => setQuery({ tab: 'observer', analysis: '1' })}
        >
          ИИ-анализ
        </button>
      </nav>
      {analysis ? (
        <Analysis />
      ) : observing ? (
        <Observer pilot={query.get('pilot') === '1'} />
      ) : (
        <Panel api={pmApi} embedded />
      )}
    </>
  );
}
