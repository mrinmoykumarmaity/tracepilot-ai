import { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import {
  createGuestSession,
  createSampleCase,
  createUploadedCase,
  deleteCase,
  fetchAIStatus,
  fetchSamples,
  getStoredSession,
  listCases,
  storeSession,
} from './api';
import type {
  AIProviderChoice,
  AIStatusResponse,
  CaseSummary,
  SampleItem,
  SessionInfo,
} from './types';
import { generateIdempotencyKey } from './utils/format';
import { applyTheme, getStoredTheme, type ThemeMode } from './utils/theme';
import { NavRail, type NavRoute } from './components/NavRail';
import { DeleteConfirmModal } from './components/DeleteConfirmModal';
import { ErrorBoundary } from './components/ErrorBoundary';
import { LandingPage } from './pages/LandingPage';
const WorkspacePage = lazy(() => import('./pages/WorkspacePage').then((m) => ({ default: m.WorkspacePage })));
const AnalyticsPage = lazy(() => import('./pages/AnalyticsPage').then((m) => ({ default: m.AnalyticsPage })));
const CaseHistoryPage = lazy(() => import('./pages/CaseHistoryPage').then((m) => ({ default: m.CaseHistoryPage })));
const NewInvestigationPage = lazy(() => import('./pages/NewInvestigationPage').then((m) => ({ default: m.NewInvestigationPage })));
const CaseDetailPage = lazy(() => import('./pages/CaseDetailPage').then((m) => ({ default: m.CaseDetailPage })));
const LoginPage = lazy(() => import('./pages/LoginPage').then((m) => ({ default: m.LoginPage })));
const AISettingsPage = lazy(() => import('./pages/AISettingsPage').then((m) => ({ default: m.AISettingsPage })));
const SystemHealthPage = lazy(() => import('./pages/SystemHealthPage').then((m) => ({ default: m.SystemHealthPage })));

function AppInner() {
  const [theme, setTheme] = useState<ThemeMode>(() => getStoredTheme());
  const [session, setSession] = useState<SessionInfo | null>(() => getStoredSession());
  const [route, setRoute] = useState<NavRoute>(() => {
    if (typeof window !== 'undefined') {
      const view = new URLSearchParams(window.location.search).get('view');
      if (view === 'workspace') return 'workspace';
      if (view === 'landing') return 'landing';
    }
    return getStoredSession() ? 'workspace' : 'landing';
  });
  const [uploadMode, setUploadMode] = useState<string>('private');
  const [samples, setSamples] = useState<SampleItem[]>([]);
  const [aiStatus, setAiStatus] = useState<AIStatusResponse | null>(null);
  const [aiStatusLoading, setAiStatusLoading] = useState(false);
  const [aiProvider, setAiProvider] = useState<AIProviderChoice>('auto');
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [activeCaseId, setActiveCaseId] = useState<string | null>(null);
  const [launchingSampleId, setLaunchingSampleId] = useState<string | null>(null);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));
  }, []);

  const refreshAIStatus = useCallback(async () => {
    setAiStatusLoading(true);
    try {
      const s = await fetchAIStatus();
      setAiStatus(s);
    } catch {
      // Keep previous status silently if transient
    } finally {
      setAiStatusLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchSamples()
      .then((res) => {
        setUploadMode(res.upload_mode);
        setSamples(res.samples);
      })
      .catch(() => {
        setWorkspaceError('Could not connect to the TracePilot API. Ensure the backend is running on port 8000.');
      });
    refreshAIStatus();
  }, [refreshAIStatus]);

  const refreshCases = useCallback(
    async (tok?: string, from?: string, to?: string) => {
      const activeToken = tok ?? session?.access_token;
      if (!activeToken) return;
      setHistoryLoading(true);
      try {
        const res = await listCases(activeToken, { limit: 20, from, to });
        setCases(res.items);
        setNextCursor(res.next_cursor);
      } catch (err) {
        const status = (err as { status?: number }).status;
        if (status === 401) {
          storeSession(null);
          setSession(null);
          setCases([]);
        }
      } finally {
        setHistoryLoading(false);
      }
    },
    [session]
  );

  useEffect(() => {
    if (session?.access_token) {
      refreshCases(session.access_token);
    }
  }, [session, refreshCases]);

  const ensureSession = async (): Promise<SessionInfo> => {
    if (session) return session;
    const guest = await createGuestSession();
    setSession(guest);
    return guest;
  };

  const handleTrySample = async (
    sampleId: string,
    includePcap = true,
    chosenProvider?: AIProviderChoice
  ) => {
    setWorkspaceError(null);
    setLaunchingSampleId(sampleId);
    const providerToUse = chosenProvider || aiProvider;
    try {
      const s = await ensureSession();
      const created = await createSampleCase(
        s.access_token,
        sampleId,
        includePcap,
        generateIdempotencyKey(),
        providerToUse
      );
      setActiveCaseId(created.id);
      setRoute('detail');
      refreshCases(s.access_token);
    } catch (err) {
      const apiErr = err as { status?: number; message?: string };
      if (apiErr.status === 401) {
        storeSession(null);
        setSession(null);
        try {
          const guest = await createGuestSession();
          setSession(guest);
          const created = await createSampleCase(
            guest.access_token,
            sampleId,
            includePcap,
            generateIdempotencyKey(),
            providerToUse
          );
          setActiveCaseId(created.id);
          setRoute('detail');
          refreshCases(guest.access_token);
          return;
        } catch (inner) {
          setWorkspaceError((inner as { message?: string }).message || 'Unable to start sample.');
        }
      } else {
        setWorkspaceError(apiErr.message || 'Unable to launch sample investigation.');
      }
    } finally {
      setLaunchingSampleId(null);
    }
  };

  const handleSubmitUpload = async (params: {
    service: string;
    startUtc: string;
    endUtc: string;
    logFile: File;
    pcapFile?: File | null;
    aiProvider: AIProviderChoice;
  }) => {
    if (!session) throw new Error('Sign in required for private uploads.');
    const created = await createUploadedCase(session.access_token, {
      ...params,
      idempotencyKey: generateIdempotencyKey(),
    });
    setActiveCaseId(created.id);
    setRoute('detail');
    refreshCases(session.access_token);
  };

  const handleLoadMore = async () => {
    if (!session || !nextCursor) return;
    setHistoryLoading(true);
    try {
      const res = await listCases(session.access_token, { limit: 20, cursor: nextCursor });
      setCases((prev) => [...prev, ...res.items]);
      setNextCursor(res.next_cursor);
    } finally {
      setHistoryLoading(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget || !session) return;
    setDeleting(true);
    try {
      await deleteCase(session.access_token, deleteTarget);
      if (activeCaseId === deleteTarget) {
        setActiveCaseId(null);
        setRoute('workspace');
      }
      setDeleteTarget(null);
      await refreshCases(session.access_token);
    } catch (err) {
      setWorkspaceError((err as { message?: string }).message || 'Delete failed.');
      setDeleteTarget(null);
    } finally {
      setDeleting(false);
    }
  };

  const handleLogout = () => {
    storeSession(null);
    setSession(null);
    setCases([]);
    setActiveCaseId(null);
    setRoute('landing');
  };

  if (route === 'landing') {
    return (
      <LandingPage
        theme={theme}
        onToggleTheme={toggleTheme}
        launchingDemo={launchingSampleId === 'INC-042'}
        onTryLiveDemo={() => handleTrySample('INC-042', true, aiStatus?.ai_enabled ? 'auto' : 'ollama')}
        onOpenWorkspace={() => setRoute('workspace')}
        onOpenLogin={() => setRoute('login')}
      />
    );
  }

  return (
    <div className="flex min-h-screen flex-col md:flex-row bg-surface text-navy">
      <NavRail
        activeRoute={route}
        onNavigate={(r) => setRoute(r)}
        session={session}
        onLogout={handleLogout}
        uploadMode={uploadMode}
        theme={theme}
        onToggleTheme={toggleTheme}
      />

      <main className="flex-1 min-w-0 px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
        <div className="mx-auto max-w-[1440px]">
          <Suspense
            fallback={
              <div className="flex min-h-[240px] items-center justify-center text-sm text-slate-500">
                Loading view...
              </div>
            }
          >
            {route === 'workspace' && (
              <WorkspacePage
                samples={samples}
                recentCases={cases.slice(0, 6)}
                session={session}
                launchingSampleId={launchingSampleId}
                aiStatus={aiStatus}
                aiStatusLoading={aiStatusLoading}
                onRefreshAIStatus={refreshAIStatus}
                aiProvider={aiProvider}
                onChangeAIProvider={setAiProvider}
                onTrySample={(sid) => handleTrySample(sid, true)}
                onNewInvestigation={() => setRoute('new')}
                onOpenCase={(cid) => {
                  setActiveCaseId(cid);
                  setRoute('detail');
                }}
                onViewHistory={() => setRoute('history')}
                error={workspaceError}
              />
            )}

            {route === 'analytics' && (
              <AnalyticsPage
                session={session}
                onOpenCase={(cid) => {
                  setActiveCaseId(cid);
                  setRoute('detail');
                }}
                onGoLogin={() => setRoute('login')}
              />
            )}

            {route === 'history' && (
              <CaseHistoryPage
                cases={cases}
                loading={historyLoading}
                hasMore={nextCursor !== null}
                onRefresh={(from, to) => refreshCases(undefined, from, to)}
                onLoadMore={handleLoadMore}
                onOpenCase={(cid) => {
                  setActiveCaseId(cid);
                  setRoute('detail');
                }}
                onDeleteCase={(cid) => setDeleteTarget(cid)}
              />
            )}

            {route === 'new' && (
              <NewInvestigationPage
                session={session}
                uploadMode={uploadMode}
                samples={samples}
                aiProvider={aiProvider}
                onChangeAIProvider={setAiProvider}
                onSubmitUpload={handleSubmitUpload}
                onLaunchSample={(sid, pcap, prov) => handleTrySample(sid, pcap, prov)}
                onGoLogin={() => setRoute('login')}
              />
            )}

            {route === 'detail' && activeCaseId && session && (
              <CaseDetailPage
                token={session.access_token}
                caseId={activeCaseId}
                onBack={() => {
                  refreshCases(session.access_token);
                  setRoute('workspace');
                }}
                onRequestDelete={(cid) => setDeleteTarget(cid)}
              />
            )}

            {route === 'settings' && (
              <AISettingsPage
                status={aiStatus}
                statusLoading={aiStatusLoading}
                onRefreshStatus={refreshAIStatus}
              />
            )}

            {route === 'system-health' && (
              <SystemHealthPage
                session={session}
                onGoLogin={() => setRoute('login')}
                onOpenCase={(cid) => {
                  setActiveCaseId(cid);
                  setRoute('detail');
                }}
              />
            )}

            {route === 'login' && (
              <LoginPage
                onAuthenticated={(info) => {
                  setSession(info);
                  setRoute('workspace');
                }}
              />
            )}
          </Suspense>
        </div>
      </main>

      <DeleteConfirmModal
        open={deleteTarget !== null}
        caseId={deleteTarget || ''}
        deleting={deleting}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <AppInner />
    </ErrorBoundary>
  );
}
