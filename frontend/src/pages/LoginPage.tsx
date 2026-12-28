import React, { useState } from 'react';
import { AlertCircle, Loader2, ShieldCheck, UserCheck, UserPlus } from 'lucide-react';
import { createGuestSession, loginWithPassword, registerUser } from '../api';
import type { SessionInfo } from '../types';

interface LoginPageProps {
  onAuthenticated: (session: SessionInfo) => void;
}

export const LoginPage: React.FC<LoginPageProps> = ({ onAuthenticated }) => {
  const [tab, setTab] = useState<'login' | 'register'>('login');
  const [login, setLogin] = useState('alice@tracepilot.demo');
  const [password, setPassword] = useState('TracePilot!Alice2026');
  const [loading, setLoading] = useState(false);
  const [guestLoading, setGuestLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const info =
        tab === 'register'
          ? await registerUser(login, password)
          : await loginWithPassword(login, password);
      onAuthenticated(info);
    } catch (err) {
      setError((err as { message?: string }).message || 'Authentication failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleGuest = async () => {
    setGuestLoading(true);
    setError(null);
    try {
      const info = await createGuestSession();
      onAuthenticated(info);
    } catch (err) {
      setError((err as { message?: string }).message || 'Guest session unavailable.');
    } finally {
      setGuestLoading(false);
    }
  };

  return (
    <div className="animate-fade-in mx-auto max-w-md py-6">
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-card sm:p-8">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-cobalt text-white">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-navy">
              {tab === 'login' ? 'Sign in to TracePilot' : 'Create TracePilot Account'}
            </h1>
            <p className="text-xs text-slate-500">Short-lived JWT · Owner-isolated cases</p>
          </div>
        </div>

        {/* Login / Register Toggle */}
        <div className="mt-5 grid grid-cols-2 rounded-lg border border-slate-200 bg-slate-50 p-1 text-xs font-semibold">
          <button
            type="button"
            onClick={() => {
              setTab('login');
              setError(null);
            }}
            className={`rounded-md py-1.5 transition-colors ${
              tab === 'login' ? 'bg-white text-cobalt shadow-sm' : 'text-slate-600 hover:text-navy'
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => {
              setTab('register');
              setLogin('');
              setPassword('');
              setError(null);
            }}
            className={`rounded-md py-1.5 transition-colors ${
              tab === 'register' ? 'bg-white text-cobalt shadow-sm' : 'text-slate-600 hover:text-navy'
            }`}
          >
            Register
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          <label className="flex flex-col gap-1 text-xs font-medium text-slate-700">
            Email
            <input
              type="email"
              required
              value={login}
              onChange={(e) => setLogin(e.target.value)}
              placeholder="developer@example.com"
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm text-navy"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs font-medium text-slate-700">
            Password {tab === 'register' && <span className="text-slate-400">(min. 8 characters)</span>}
            <input
              type="password"
              required
              minLength={tab === 'register' ? 8 : 1}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm text-navy"
            />
          </label>

          {error && (
            <div role="alert" className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
              <AlertCircle className="h-4 w-4 shrink-0" />
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading || guestLoading}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-cobalt px-4 py-2.5 text-sm font-semibold text-white hover:bg-cobalt-hover disabled:opacity-60"
          >
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : tab === 'register' ? (
              <UserPlus className="h-4 w-4" />
            ) : null}
            {tab === 'login' ? 'Sign in' : 'Create account'}
          </button>
        </form>

        <div className="my-5 flex items-center gap-3 text-xs text-slate-400">
          <span className="h-px flex-1 bg-slate-200" />
          OR
          <span className="h-px flex-1 bg-slate-200" />
        </div>

        <button
          type="button"
          onClick={handleGuest}
          disabled={loading || guestLoading}
          className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-300 bg-slate-50 px-4 py-2.5 text-sm font-semibold text-navy hover:bg-slate-100 disabled:opacity-60"
        >
          {guestLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : <UserCheck className="h-4 w-4" />}
          Continue as guest (samples only)
        </button>

        <div className="mt-5 rounded-lg border border-slate-200 bg-slate-50 p-3 text-[11px] text-slate-600">
          <div className="font-semibold text-navy">Local Demo Accounts (for owner-isolation testing)</div>
          <div className="mt-1 font-mono">
            alice@tracepilot.demo / TracePilot!Alice2026
            <br />
            bob@tracepilot.demo &nbsp;/ TracePilot!Bob2026
          </div>
        </div>
      </div>
    </div>
  );
};
