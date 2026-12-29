import React from 'react';
import {
  Activity,
  BarChart3,
  FolderClock,
  HeartPulse,
  Home,
  LogIn,
  LogOut,
  PlusCircle,
  Settings,
  ShieldCheck,
} from 'lucide-react';
import type { SessionInfo } from '../types';
import type { ThemeMode } from '../utils/theme';
import { ThemeToggle } from './ThemeToggle';

export type NavRoute = 'landing' | 'workspace' | 'analytics' | 'history' | 'new' | 'settings' | 'system-health' | 'login' | 'detail';

interface NavRailProps {
  activeRoute: NavRoute;
  onNavigate: (route: NavRoute) => void;
  session: SessionInfo | null;
  onLogout: () => void;
  uploadMode: string;
  theme: ThemeMode;
  onToggleTheme: () => void;
}

export const NavRail: React.FC<NavRailProps> = ({
  activeRoute,
  onNavigate,
  session,
  onLogout,
  uploadMode,
  theme,
  onToggleTheme,
}) => {
  const isGuest = session?.role === 'guest';
  const navItems: { id: NavRoute; label: string; icon: React.ReactNode }[] = [
    { id: 'workspace', label: 'Workspace', icon: <Activity className="h-4 w-4" /> },
    { id: 'analytics', label: 'Analytics', icon: <BarChart3 className="h-4 w-4" /> },
    { id: 'history', label: 'Case History', icon: <FolderClock className="h-4 w-4" /> },
    { id: 'new', label: 'New Investigation', icon: <PlusCircle className="h-4 w-4" /> },
    { id: 'settings', label: 'AI & RAG Settings', icon: <Settings className="h-4 w-4" /> },
    ...(isGuest ? [] : [{ id: 'system-health' as NavRoute, label: 'System Health', icon: <HeartPulse className="h-4 w-4" /> }]),
  ];

  return (
    <>
      {/* Desktop navigation rail */}
      <aside
        aria-label="Primary navigation"
        className="hidden md:flex md:w-60 md:flex-col md:border-r md:border-slate-200 md:bg-white dark:md:border-[#263244] dark:md:bg-[#111827] md:shrink-0"
      >
        <div className="flex items-center justify-between gap-2 border-b border-slate-100 px-4 py-4">
          <button
            type="button"
            onClick={() => onNavigate('landing')}
            title="View TracePilot overview"
            className="flex items-center gap-2.5 text-left"
          >
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-cobalt text-white shadow-sm">
              <ShieldCheck className="h-4.5 w-4.5" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight text-navy">TracePilot</div>
              <div className="text-[11px] font-medium text-slate-500">Incident Investigation</div>
            </div>
          </button>
          <ThemeToggle theme={theme} onToggle={onToggleTheme} compact />
        </div>

        <nav className="flex-1 space-y-1 px-3 py-4">
          <button
            type="button"
            onClick={() => onNavigate('landing')}
            className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium text-slate-600 transition-colors hover:bg-slate-50 hover:text-navy"
          >
            <Home className="h-4 w-4" />
            <span>Overview</span>
          </button>
          <div className="my-2 border-t border-slate-100" />
          {navItems.map((item) => {
            const isActive =
              activeRoute === item.id ||
              (activeRoute === 'detail' && item.id === 'history');
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onNavigate(item.id)}
                className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-cobalt-soft text-cobalt'
                    : 'text-slate-600 hover:bg-slate-50 hover:text-navy'
                }`}
                aria-current={isActive ? 'page' : undefined}
              >
                {item.icon}
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="border-t border-slate-100 p-3 space-y-2">
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              Mode
            </div>
            <div className="mt-0.5 text-xs font-medium text-navy">
              {uploadMode === 'sample_only' || isGuest ? 'Guest Access' : 'Private + Samples'}
            </div>
            <div className="mt-1 flex items-center gap-1.5 text-[11px] text-amber-700">
              <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
              Rules-first · Redacted
            </div>
          </div>

          {session ? (
            <div className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2">
              <div className="min-w-0">
                <div className="truncate text-xs font-semibold text-navy">
                  {session.role === 'guest' ? 'Guest User' : session.login}
                </div>
                <div className="text-[11px] text-slate-500">
                  {session.role === 'guest' ? 'Sample-only · Daily AI limits' : 'Signed in'}
                </div>
              </div>
              <button
                type="button"
                onClick={onLogout}
                title="Sign out"
                aria-label="Sign out"
                className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-navy"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => onNavigate('login')}
              className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-navy hover:bg-slate-50"
            >
              <LogIn className="h-3.5 w-3.5" />
              Sign In
            </button>
          )}
        </div>
      </aside>

      {/* Mobile top bar */}
      <header className="sticky top-0 z-30 flex items-center justify-between gap-2 border-b border-slate-200 bg-white/95 px-3 py-2.5 backdrop-blur md:hidden">
        <button
          type="button"
          onClick={() => onNavigate('landing')}
          className="flex shrink-0 items-center gap-1.5"
        >
          <div className="flex h-7 w-7 items-center justify-center rounded-md bg-cobalt text-white">
            <ShieldCheck className="h-4 w-4" />
          </div>
          <span className="text-sm font-bold text-navy">TracePilot</span>
        </button>

        <div className="flex items-center gap-0.5 overflow-x-auto">
          {navItems.map((item) => {
            const isActive = activeRoute === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onNavigate(item.id)}
                aria-label={item.label}
                className={`shrink-0 rounded-md p-1.5 ${
                  isActive ? 'bg-cobalt-soft text-cobalt' : 'text-slate-600'
                }`}
              >
                {item.icon}
              </button>
            );
          })}
          <ThemeToggle theme={theme} onToggle={onToggleTheme} compact />
          {session ? (
            <button
              type="button"
              onClick={onLogout}
              aria-label="Sign out"
              className="shrink-0 rounded-md p-1.5 text-slate-600"
            >
              <LogOut className="h-4 w-4" />
            </button>
          ) : (
            <button
              type="button"
              onClick={() => onNavigate('login')}
              aria-label="Sign in"
              className="shrink-0 rounded-md p-1.5 text-slate-600"
            >
              <LogIn className="h-4 w-4" />
            </button>
          )}
        </div>
      </header>
    </>
  );
};
