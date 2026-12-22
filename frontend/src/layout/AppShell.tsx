import { useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { HOME, useAuth } from '@/auth/AuthProvider';
import type { Role } from '@/api/types';
import { Button, Drawer, Icon, IconButton, type IconName } from '@/ui';
import { Brand } from './Brand';
import s from './AppShell.module.css';

interface NavItem { to: string; label: string; icon: IconName; end?: boolean }

const NAV: Record<Role, NavItem[]> = {
  end_user: [
    { to: '/', label: 'Ask', icon: 'search', end: true },
    { to: '/questions', label: 'My questions', icon: 'list' },
  ],
  admin: [
    { to: '/admin', label: 'Overview', icon: 'home', end: true },
    { to: '/', label: 'Try a question', icon: 'search', end: true },
    { to: '/documents', label: 'Documents', icon: 'files' },
    { to: '/review', label: 'Review queue', icon: 'inbox' },
    { to: '/escalations', label: 'Escalations', icon: 'flag' },
    { to: '/conflicts', label: 'Conflicts', icon: 'merge' },
    { to: '/passports', label: 'Passports', icon: 'fingerprint' },
    { to: '/trust', label: 'Trust rules', icon: 'sliders' },
  ],
  auditor: [
    { to: '/audit', label: 'Overview', icon: 'home', end: true },
    { to: '/conflicts', label: 'Conflict register', icon: 'merge' },
    { to: '/passports', label: 'Evidence passports', icon: 'fingerprint' },
    { to: '/documents', label: 'Documents', icon: 'files' },
    { to: '/trust', label: 'Trust rules', icon: 'sliders' },
  ],
};

function NavList({ items, onNavigate }: { items: NavItem[]; onNavigate?: () => void }) {
  return (
    <nav aria-label="Main">
      <ul className={s.navList} role="list">
        {items.map((i) => (
          <li key={i.to + i.label}>
            <NavLink to={i.to} end={i.end} onClick={onNavigate} className={({ isActive }) => [s.navLink, isActive ? s.active : ''].join(' ')}>
              <Icon name={i.icon} size={18} />
              {i.label}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}

export function AppShell() {
  const { me, config, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const loc = useLocation();
  const nav = useNavigate();
  useEffect(() => setOpen(false), [loc.pathname]);
  if (!me) return null;

  const items = NAV[me.role];
  // The Dev Mode button exists only in builds made with VITE_DEV_MODE=1 and when the API reports dev mode.
  const devAvailable = Boolean(import.meta.env.VITE_DEV_MODE) && config?.dev_mode;
  const signOut = async () => { await logout(); nav('/login', { replace: true }); };

  return (
    <div className={s.shell}>
      <a href="#main" className={s.skip}>Skip to content</a>
      <header className={s.topbar}>
        <IconButton icon="menu" label="Open menu" className={s.menuBtn} onClick={() => setOpen(true)} />
        <Link to={HOME[me.role]} className={s.brandLink} aria-label="TruthGuard home"><Brand /></Link>
        <div className={s.spacer} />
        {devAvailable ? (
          <NavLink to="/dev" className={({ isActive }) => [s.devBtn, isActive ? s.devActive : ''].join(' ')}>
            <Icon name="terminal" size={16} />Dev Mode
          </NavLink>
        ) : null}
        <span className={s.role}><Icon name="user" size={16} /><span className={s.roleText}>{me.label}</span></span>
        <Button variant="ghost" size="sm" icon="logout" aria-label="Sign out" onClick={signOut}><span className={s.signOutText}>Sign out</span></Button>
      </header>
      <aside className={s.sidebar}><NavList items={items} /></aside>
      <Drawer open={open} onClose={() => setOpen(false)} title={me.label} side="left">
        <NavList items={items} onNavigate={() => setOpen(false)} />
      </Drawer>
      <main id="main" className={s.main} tabIndex={-1}>
        <div className={s.content}><Outlet /></div>
      </main>
    </div>
  );
}
