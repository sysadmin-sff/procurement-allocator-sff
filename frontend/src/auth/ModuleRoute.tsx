import { Navigate, Outlet } from 'react-router-dom';
import type { AppModule } from '../api/types';
import { useCurrentUser } from './AuthContext';

const home: Record<AppModule, string> = {
  procurement: '/projects',
  measurements: '/measurements',
  installation: '/installation',
  gantt: '/gantt',
  users: '/users',
  pm: '/pm',
};

export function ModuleRoute({ section }: { section?: AppModule }) {
  const { modules = [] } = useCurrentUser();
  if (section && modules.includes(section)) return <Outlet />;
  if (modules.length) return <Navigate to={home[modules[0]]} replace />;
  return <p role="status">Для вашей роли пока нет опубликованных разделов.</p>;
}
