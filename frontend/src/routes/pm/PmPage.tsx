import { pmApi } from '../../api/pm';
import { Panel } from './Panel';

export function PmPage() {
  return <Panel api={pmApi} embedded />;
}
