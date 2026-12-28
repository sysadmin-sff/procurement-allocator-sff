import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { navigation } from './navigation';
import { authApi } from '../api/auth';
import { useCurrentUser } from '../auth/AuthContext';
import styles from './AppLayout.module.css';

const USER_MENU_ITEMS = [{ to: '/users', label: 'Пользователи' }];

export function AppLayout() {
  const user = useCurrentUser();
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const { visible, current } = navigation(user, pathname, search);
  const userMenuItems = user.modules?.includes('users') ? USER_MENU_ITEMS : [];
  const account = pathname === '/users';
  const sectionName = current?.label;
  const pageName = account ? 'Пользователи' : current?.pages.find((item) => item.active)?.label;
  useEffect(() => {
    const original = document.title;
    document.title = [pageName, sectionName, 'Screen Factory Florida'].filter(Boolean).join(' · ');
    return () => {
      document.title = original;
    };
  }, [pageName, sectionName]);
  const [menuOpen, setMenuOpen] = useState(false);
  const userBlockRef = useRef<HTMLDivElement>(null);

  // Меню закрывается при переходе, клике вне его и по Escape.
  useEffect(() => {
    setMenuOpen(false);
  }, [pathname, search]);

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
          {visible.map((section) => (
            <Link
              key={section.to}
              to={section.to}
              className={styles.navItem}
              aria-current={section === current ? 'page' : undefined}
            >
              <svg
                viewBox="0 0 24 24"
                width="17"
                height="17"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d={section.icon} />
              </svg>
              {section.label}
            </Link>
          ))}
        </nav>
        <select
          aria-label="Перейти в раздел"
          className={styles.switcher}
          value={current?.to ?? ''}
          onChange={(e) => navigate(e.target.value)}
        >
          {!current && (
            <option value="" disabled>
              {account ? 'Пользователи' : 'Разделы'}
            </option>
          )}
          {visible.map((s) => (
            <option key={s.to} value={s.to}>
              {s.label}
            </option>
          ))}
        </select>{' '}
        <div className={styles.userBlock} ref={userBlockRef}>
          {userMenuItems.length > 0 ? (
            <div className={styles.userMenuAnchor}>
              <button
                type="button"
                className={styles.userMenuButton}
                aria-label={user.name ?? user.email}
                aria-haspopup="menu"
                aria-expanded={menuOpen}
                onClick={() => setMenuOpen((open) => !open)}
              >
                <span className={styles.avatar} aria-hidden="true">
                  {(user.name || user.email).slice(0, 1).toUpperCase()}
                </span>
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
      {current && current.pages.length > 0 && (
        <nav className={styles.subnav} aria-label={current.label}>
          {current.pages.map((item) => (
            <Link
              key={item.to}
              to={item.to}
              className={styles.subnavItem}
              aria-current={item.active ? 'page' : undefined}
            >
              {item.label}
            </Link>
          ))}
        </nav>
      )}
      {account && userMenuItems.length > 0 && (
        <nav className={styles.subnav} aria-label="Администрирование">
          <Link className={styles.subnavItem} aria-current="page" to="/users">
            Пользователи
          </Link>
        </nav>
      )}
      <main className={styles.content}>
        <Outlet />
      </main>
    </div>
  );
}
