import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { authApi } from '../api/auth';
import { useCurrentUser } from '../auth/AuthContext';
import { useMeasurementsAccess } from '../hooks/useMeasurementsAccess';
import styles from './AppLayout.module.css';

/* Навигация — одна строка: «Закупки › Проекты · Поставщики · … │ Замеры».
   Подразделы закупок видны, пока открыт раздел закупок; в «Замерах» строка
   сворачивается до «Закупки  Замеры». «Пользователи» — не раздел, а администрирование: пункт живёт в
   выпадающем меню под именем пользователя.

   Права по ролям — ADR-0055 (поверх ADR-0024 §4). Сотрудник ведёт проекты,
   поставщиков (включая импорт прайс-листа со страницы поставщика),
   материалы и шаблоны. Сводная матрица «Цены», справочник категорий и
   пользователи — только admin: пункт скрывается полностью, а прямой
   переход на адрес отсекает RequireAdmin в App.tsx. Порядок пунктов один
   для обеих ролей, у employee просто нет adminOnly. */
const PROCUREMENT_NAV_ITEMS = [
  { to: '/projects', label: 'Проекты', adminOnly: false },
  { to: '/suppliers', label: 'Поставщики', adminOnly: false },
  { to: '/materials', label: 'Материалы', adminOnly: false },
  { to: '/prices', label: 'Цены', adminOnly: true },
  { to: '/categories', label: 'Категории', adminOnly: true },
  { to: '/project-templates', label: 'Шаблоны', adminOnly: false },
];

const USER_MENU_ITEMS = [{ to: '/users', label: 'Пользователи', adminOnly: true }];

/* «Замеры» — только admin (ADR-0055). Пункт по-прежнему показывается по
   ответу /measurements/access, а не по роли: так он скрыт и при выключенном
   модуле (MEASUREMENTS_ENABLED=false). Любая ошибка — пункт скрыт. */
const MEASUREMENTS_PATH = '/measurements';

function isUnder(pathname: string, prefix: string): boolean {
  return pathname === prefix || pathname.startsWith(`${prefix}/`);
}

/* Всё, что не «Замеры» и не пункты меню пользователя, — раздел закупок:
   проекты, ордера, импорты прайсов и т.д. */
function isProcurementPath(pathname: string): boolean {
  if (isUnder(pathname, MEASUREMENTS_PATH)) return false;
  return !USER_MENU_ITEMS.some((item) => isUnder(pathname, item.to));
}

export function AppLayout() {
  const user = useCurrentUser();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const hasMeasurementsAccess = useMeasurementsAccess();
  const allowed = <T extends { adminOnly: boolean }>(item: T) => user.role === 'admin' || !item.adminOnly;
  const procurementItems = PROCUREMENT_NAV_ITEMS.filter(allowed);
  const userMenuItems = USER_MENU_ITEMS.filter(allowed);
  const inProcurement = isProcurementPath(pathname);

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
          <Link
            to="/projects"
            className={inProcurement ? styles.navItemActive : styles.navItem}
            aria-current={inProcurement ? 'page' : undefined}
          >
            Закупки
          </Link>
          {inProcurement && (
            <>
              <span className={styles.crumbSeparator} aria-hidden="true">
                ›
              </span>
              <nav className={styles.subnav} aria-label="Закупки">
                {procurementItems.map((item) => (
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
