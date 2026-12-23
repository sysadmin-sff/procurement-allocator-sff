import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { canEditGantt } from '../routes/gantt/access';
import { authApi } from '../api/auth';
import { useCurrentUser } from '../auth/AuthContext';
import styles from './AppLayout.module.css';

const PROCUREMENT_NAV_ITEMS = [
  { to: '/projects', label: 'Проекты' },
  { to: '/suppliers', label: 'Поставщики' },
  { to: '/materials', label: 'Материалы' },
  { to: '/prices', label: 'Цены' },
  { to: '/categories', label: 'Категории' },
  { to: '/project-templates', label: 'Шаблоны' },
];

const USER_MENU_ITEMS = [{ to: '/users', label: 'Пользователи' }];

const MEASUREMENTS_PATH = '/measurements';
const GANTT_PATH = '/gantt';

function isUnder(pathname: string, prefix: string): boolean {
  return pathname === prefix || pathname.startsWith(`${prefix}/`);
}

/* Всё, что не «Замеры», не «Гант» и не пункты меню пользователя, — раздел закупок:
   проекты, ордера, импорты прайсов и т.д. */
function isProcurementPath(pathname: string): boolean {
  if (
    isUnder(pathname, '/installation') ||
    isUnder(pathname, MEASUREMENTS_PATH) ||
    isUnder(pathname, GANTT_PATH)
  )
    return false;
  return !USER_MENU_ITEMS.some((item) => isUnder(pathname, item.to));
}

export function AppLayout() {
  const user = useCurrentUser();
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const modules = user.modules ?? [];
  const hasMeasurementsAccess = modules.includes('measurements');
  const hasGanttAccess = modules.includes('gantt');
  const inGantt = hasGanttAccess && isUnder(pathname, GANTT_PATH);
  const inInstallation = isUnder(pathname, '/installation');
  const userMenuItems = modules.includes('users') ? USER_MENU_ITEMS : [];
  const inProcurement = modules.includes('procurement') && isProcurementPath(pathname);

  const [menuOpen, setMenuOpen] = useState(false);
  const userBlockRef = useRef<HTMLDivElement>(null);

  // Меню закрывается при переходе, клике вне его и по Escape.
  useEffect(() => {
    setMenuOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!menuOpen) return;
    function onPointerDown(event: MouseEvent) {
      if (!userBlockRef.current?.contains(event.target as Node)) setMenuOpen(false);
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') setMenuOpen(false);
    }
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [menuOpen]);

  async function handleLogout() {
    await authApi.logout();
    navigate('/login', { replace: true });
  }

  const userInfo = (
    <>
      <span className={styles.userName}>{user.name ?? user.email}</span>
      <span className={styles.userEmail}>{user.email}</span>
    </>
  );

  return (
    <div className={styles.shell}>
      <header className={styles.topbar}>
        <div className={styles.brand}>
          <img src="/logo-horizontal.svg" alt="Screen Factory Florida" className={styles.logo} />
        </div>
        <div className={styles.divider} />
        <nav className={styles.nav} aria-label="Разделы">
          {modules.includes('procurement') && (
            <Link
              to="/projects"
              className={inProcurement ? styles.navItemActive : styles.navItem}
              aria-current={inProcurement ? 'page' : undefined}
            >
              Закупки
            </Link>
          )}
          {inProcurement && (
            <>
              <span className={styles.crumbSeparator} aria-hidden="true">
                ›
              </span>
              <nav className={styles.subnav} aria-label="Закупки">
                {PROCUREMENT_NAV_ITEMS.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    className={({ isActive }) => (isActive ? styles.subnavItemActive : styles.subnavItem)}
                  >
                    {item.label}
                  </NavLink>
                ))}
              </nav>
            </>
          )}
          {hasMeasurementsAccess && (
            <>
              {inProcurement && <span className={styles.sectionDivider} aria-hidden="true" />}
              <NavLink
                to={MEASUREMENTS_PATH}
                className={({ isActive }) => (isActive ? styles.navItemActive : styles.navItem)}
              >
                Замеры
              </NavLink>
            </>
          )}
          {hasGanttAccess && (
            <>
              {inProcurement && !hasMeasurementsAccess && (
                <span className={styles.sectionDivider} aria-hidden="true" />
              )}
              <NavLink
                to={GANTT_PATH}
                className={({ isActive }) => (isActive ? styles.navItemActive : styles.navItem)}
              >
                Гант
              </NavLink>
              {inGantt && (
                <span className={styles.crumbSeparator} aria-hidden="true">
                  ›
                </span>
              )}
              {inGantt && (
                <nav className={styles.subnav} aria-label="Гант">
                  {[
                    { to: '/gantt', label: 'График' },
                    { to: '/gantt/problems', label: 'Проблемы' },
                    ...(canEditGantt(user.role) ? [{ to: '/gantt/crews', label: 'Бригады' }] : []),
                    ...(user.role === 'admin' || user.role === 'superadmin'
                      ? [{ to: '/gantt/history', label: 'История' }, { to: '/gantt/settings', label: 'Настройки' }]
                      : []),
                  ].map((item) => (
                    <NavLink
                      key={item.to}
                      end
                      to={item.to}
                      className={({ isActive }) => (isActive ? styles.subnavItemActive : styles.subnavItem)}
                    >
                      {item.label}
                    </NavLink>
                  ))}
                </nav>
              )}
            </>
          )}
          {modules.includes('installation') && (
            <>
              {(inGantt || inInstallation) && <span className={styles.sectionDivider} aria-hidden="true" />}
              <NavLink
                to="/installation"
                className={({ isActive }) => (isActive ? styles.navItemActive : styles.navItem)}
              >
                Аналитика монтажа
              </NavLink>
              {inInstallation && (
                <span className={styles.crumbSeparator} aria-hidden="true">
                  ›
                </span>
              )}
              {inInstallation && (
                <nav className={styles.subnav} aria-label="Аналитика монтажа">
                  {[
                    ['', 'Дашборд'],
                    ['/projects', 'Проекты'],
                    ['/data', 'Data'],
                  ].map(([path, label]) => (
                    <NavLink
                      end
                      key={path}
                      to={'/installation' + path + search}
                      className={({ isActive }) => (isActive ? styles.subnavItemActive : styles.subnavItem)}
                    >
                      {label}
                    </NavLink>
                  ))}
                </nav>
              )}
            </>
          )}
          {modules.includes('pm') && (
            <NavLink to="/pm" className={({ isActive }) => (isActive ? styles.navItemActive : styles.navItem)}>
              Контроль PM
            </NavLink>
          )}
        </nav>
        <div className={styles.userBlock} ref={userBlockRef}>
          {userMenuItems.length > 0 ? (
            <div className={styles.userMenuAnchor}>
              <button
                type="button"
                className={styles.userMenuButton}
                aria-haspopup="menu"
                aria-expanded={menuOpen}
                onClick={() => setMenuOpen((open) => !open)}
              >
                <span className={styles.userInfo}>{userInfo}</span>
                <span className={menuOpen ? styles.chevronOpen : styles.chevron} aria-hidden="true" />
              </button>
              {menuOpen && (
                <div className={styles.userMenu} role="menu">
                  {userMenuItems.map((item) => (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      role="menuitem"
                      className={({ isActive }) =>
                        isActive ? styles.userMenuItemActive : styles.userMenuItem
                      }
                    >
                      {item.label}
                    </NavLink>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className={styles.userInfo}>{userInfo}</div>
          )}
          <button type="button" className={styles.logoutButton} onClick={() => void handleLogout()}>
            Выйти
          </button>
        </div>
      </header>
      <main className={styles.content}>
        <Outlet />
      </main>
    </div>
  );
}
