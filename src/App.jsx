import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, LayoutGroup, motion } from 'motion/react';
import {
  Search,
  Library,
  Upload,
  FolderOpen,
  Activity,
  Settings,
  Disc3,
  Pause,
  Play,
  X,
  Music2,
  PanelRight,
  Terminal,
} from 'lucide-react';
import {
  apiGet,
  apiPost,
  connectEventStream,
  resolveBridgeConfig,
} from './utils/bridgeClient';
import {
  applyLiquidGlass,
  applyThemeDom,
  runSmoothViewTransition,
} from './utils/liquidGlass';
import { createTranslator } from './utils/i18n';
import { cn, DROPLET_SPRING, formatBytes, formatDuration } from './utils/format';
import { GlassModal, FormatBadge } from './components/Primitives';
import { ToastTray } from './components/ToastTray';
import { LiveLogsConsole } from './components/LiveLogsConsole';
import { LiveIphoneMonitor } from './components/LiveIphoneMonitor';
import { QuickSearchPalette } from './components/QuickSearchPalette';
import { LibraryPage } from './components/LibraryPage';
import { ImportPage } from './components/ImportPage';
import { AppFilesPage } from './components/AppFilesPage';
import { DiagnosticsPage } from './components/DiagnosticsPage';
import { SettingsPage } from './components/SettingsPage';

function NavItem({ icon: Icon, label, active, badgeCount = 0, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        'group relative flex items-center justify-between h-9 px-3 rounded-lg text-[13px] transition-colors duration-150 whitespace-nowrap cursor-pointer border border-transparent text-left active:scale-[0.98]',
        active
          ? 'text-orange-900 dark:text-orange-200 font-medium'
          : 'text-neutral-600 dark:text-[#a1a1a6] font-normal hover:bg-black/[0.04] dark:hover:bg-white/[0.04] hover:text-neutral-900 dark:hover:text-[#ededed]'
      )}
    >
      {active && (
        <span className="absolute inset-0 rounded-lg dh-glass-pill border pointer-events-none" />
      )}
      <span className="relative z-10 flex items-center gap-2.5 min-w-0">
        <Icon
          className={cn(
            'w-4 h-4 stroke-[1.75] shrink-0 transition-colors',
            active
              ? 'text-orange-600 dark:text-orange-400'
              : 'text-neutral-500 dark:text-[#85858b] group-hover:text-neutral-800 dark:group-hover:text-[#ededed]'
          )}
        />
        <span className="truncate">{label}</span>
      </span>

      {badgeCount > 0 && (
        <span className="relative z-10 px-1.5 py-0.2 rounded-full text-[10.5px] font-mono font-semibold bg-orange-500/15 text-orange-700 dark:text-orange-300 border border-orange-500/30">
          {badgeCount}
        </span>
      )}
    </button>
  );
}

export default function App() {
  const [bridgeCfg, setBridgeCfg] = useState(null);
  const [snap, setSnap] = useState(null);
  const [activeTab, setActiveTab] = useState('library');
  const [isMaximized, setIsMaximized] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [toasts, setToasts] = useState([]);
  const [artworkRev, setArtworkRev] = useState(0);
  const [inspectedTrack, setInspectedTrack] = useState(null);
  const snapRef = useRef(null);
  const toastSeq = useRef(0);

  const pushToast = useCallback((type, body) => {
    toastSeq.current += 1;
    const id = toastSeq.current;
    setToasts((prev) => [...prev.slice(-4), { id, type, body }]);
  }, []);

  const dismissToast = useCallback((id) => {
    setToasts((prev) => prev.filter((x) => x.id !== id));
  }, []);

  const applySettingsSideEffects = useCallback((s) => {
    if (!s) return;
    applyThemeDom(s.theme || 'dark');
    document.documentElement.dataset.reduceMotion = s.reduceMotion ? 'true' : 'false';
    applyLiquidGlass({
      glassMode: s.glassMode || 'frosted',
      glassFrost: s.glassFrost,
      glassScene: s.glassScene || 'tupaq',
      reduceTransparency: Boolean(s.reduceTransparency),
    });
  }, []);

  // Bootstrap Python bridge connection + SSE stream
  useEffect(() => {
    let cleanupStream = () => {};
    let alive = true;

    (async () => {
      try {
        const cfg = await resolveBridgeConfig();
        if (!alive) return;
        setBridgeCfg(cfg);
        const initial = await apiGet('/api/state');
        if (!alive) return;
        snapRef.current = initial;
        setSnap(initial);
        applySettingsSideEffects(initial.settings);
        window.__TUPAQ_UI_READY__ = true;

        cleanupStream = connectEventStream(cfg, {
          onState: (next) => {
            snapRef.current = next;
            setSnap(next);
          },
          onLog: (entry) => {
            setSnap((prev) => {
              if (!prev) return prev;
              const logs = [...(prev.logs || []), entry].slice(-120);
              const next = { ...prev, logs };
              snapRef.current = next;
              return next;
            });
          },
          onTransferProgress: (prog) => {
            setSnap((prev) => {
              if (!prev) return prev;
              const next = {
                ...prev,
                transfer: {
                  ...prev.transfer,
                  active: true,
                  mode: prog.mode || prev.transfer?.mode,
                  phase: prog.phase ?? prev.transfer?.phase,
                  progress: prog,
                },
              };
              snapRef.current = next;
              return next;
            });
          },
          onAppProgress: (prog) => {
            setSnap((prev) => {
              if (!prev) return prev;
              const next = {
                ...prev,
                apps: {
                  ...prev.apps,
                  busy: true,
                  progress: prog,
                },
              };
              snapRef.current = next;
              return next;
            });
          },
          onToast: (t) => pushToast(t.type || 'info', t.body || ''),
          onArtwork: () => setArtworkRev((r) => r + 1),
          onSettings: (s) => applySettingsSideEffects(s),
        });
      } catch (err) {
        pushToast('error', `Bridge connection error: ${err.message}`);
      }
    })();

    const offMax = window.electronAPI?.onWindowMaximizedChanged?.(setIsMaximized);
    window.electronAPI?.windowIsMaximized?.().then(setIsMaximized).catch(() => {});

    const offNativeTheme = window.electronAPI?.onNativeThemeUpdated?.((info) => {
      if ((snapRef.current?.settings?.theme || 'dark') === 'system') {
        runSmoothViewTransition(() => applyThemeDom('system', info?.shouldUseDarkColors));
      }
    });

    const mql = window.matchMedia?.('(prefers-color-scheme: dark)');
    const onMediaChange = (e) => {
      if ((snapRef.current?.settings?.theme || 'dark') === 'system') {
        runSmoothViewTransition(() => applyThemeDom('system', Boolean(e?.matches)));
      }
    };
    mql?.addEventListener?.('change', onMediaChange);

    return () => {
      alive = false;
      cleanupStream();
      offMax?.();
      offNativeTheme?.();
      mql?.removeEventListener?.('change', onMediaChange);
    };
  }, [applySettingsSideEffects, pushToast]);

  // Global Ctrl+K / Cmd+K shortcut
  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const settings = snap?.settings || {
    theme: 'dark',
    glassMode: 'frosted',
    glassFrost: 20,
    glassScene: 'tupaq',
    language: 'es',
    showRightMonitor: true,
    showLiveLogs: true,
  };
  const t = useMemo(() => createTranslator(settings.language || 'es'), [settings.language]);

  const updateSetting = useCallback(
    async (key, val) => {
      if (key === 'theme') {
        runSmoothViewTransition(() => applyThemeDom(val));
      }
      if (key === 'reduceMotion') {
        document.documentElement.dataset.reduceMotion = val ? 'true' : 'false';
      }
      setSnap((prev) => {
        if (!prev) return prev;
        const next = { ...prev, settings: { ...prev.settings, [key]: val } };
        snapRef.current = next;
        return next;
      });
      try {
        await apiPost('/api/settings/save', { [key]: val });
      } catch (err) {
        pushToast('error', err.message);
      }
    },
    [pushToast]
  );

  const updateGlass = useCallback(
    (mode, frost, scene) => {
      const applied = applyLiquidGlass({ glassMode: mode, glassFrost: frost, glassScene: scene });
      setSnap((prev) => {
        if (!prev) return prev;
        const next = {
          ...prev,
          settings: {
            ...prev.settings,
            glassMode: applied.glassMode,
            glassFrost: applied.glassFrost,
            glassScene: applied.glassScene,
          },
        };
        snapRef.current = next;
        return next;
      });
      apiPost('/api/settings/save', {
        glassMode: applied.glassMode,
        glassFrost: applied.glassFrost,
        glassScene: applied.glassScene,
      }).catch(() => {});
    },
    []
  );

  // Expose headless verification & screenshot hooks for CI/smoke
  useEffect(() => {
    window.__TUPAQ_TEST_API__ = {
      getSnapshot: () => snapRef.current,
      setTab: (tab) => setActiveTab(tab),
      setTheme: (th) => updateSetting('theme', th),
      setLanguage: (lng) => updateSetting('language', lng),
    };
  }, [updateSetting]);

  // Action handlers
  const handleInspectTrack = async (source, trackId) => {
    try {
      const details = await apiPost('/api/track/details', { source, trackId });
      setInspectedTrack(details);
    } catch (err) {
      pushToast('error', err.message);
    }
  };

  const handleTogglePreview = async (source, trackId) => {
    try {
      await apiPost('/api/player/toggle', { source, trackId });
    } catch (err) {
      pushToast('warning', err.message);
    }
  };

  const handleExportPc = async (trackIds) => {
    const dest = await window.electronAPI?.pickFolder?.(t('library.exportPc'));
    if (!dest) return;
    try {
      await apiPost('/api/transfer/start', { mode: 'export', options: { trackIds, destination: dest } });
    } catch (err) {
      pushToast('error', err.message);
    }
  };

  const handleExportApp = async (options) => {
    try {
      await apiPost('/api/transfer/start', { mode: 'export_app', options });
    } catch (err) {
      pushToast('error', err.message);
    }
  };

  const handleDeleteLibraryTracks = async (trackIds) => {
    try {
      await apiPost('/api/transfer/start', { mode: 'delete', options: { trackIds } });
    } catch (err) {
      pushToast('error', err.message);
    }
  };

  const device = snap?.device || {};
  const library = snap?.library || { tracks: [], playlists: [], duplicateIds: [] };
  const queue = snap?.queue || { tracks: [], errors: [] };
  const appsState = snap?.apps || { apps: [], entries: [] };
  const transfer = snap?.transfer || { active: false };
  const logs = snap?.logs || [];

  const activeProgress = transfer.active
    ? {
        kind: 'transfer',
        label: transfer.progress?.label || 'Procesando transferencia…',
        value: Number(transfer.progress?.value) || 0,
        total: Math.max(1, Number(transfer.progress?.total) || 100),
        paused: Boolean(transfer.paused),
        canControl: true,
        indeterminate: false,
      }
    : appsState.busy
    ? {
        kind: 'apps',
        label: appsState.progress?.label || 'Procesando archivos del iPhone…',
        value: Number(appsState.progress?.value) || 0,
        total: Math.max(1, Number(appsState.progress?.total) || 100),
        paused: Boolean(appsState.paused),
        canControl: true,
        indeterminate: !appsState.progress?.value,
      }
    : queue.preparing
    ? {
        kind: 'queue',
        label: queue.progress?.label || 'Preparando archivos de música…',
        value: Number(queue.progress?.done) || 0,
        total: Math.max(1, Number(queue.progress?.total) || 1),
        paused: false,
        canControl: false,
        indeterminate: !queue.progress?.done,
      }
    : device.libraryLoading
    ? {
        kind: 'library',
        label: 'Leyendo catálogo musical del iPhone por USB…',
        value: 0,
        total: 100,
        paused: false,
        canControl: false,
        indeterminate: true,
      }
    : null;
  const activePct = activeProgress
    ? Math.min(100, Math.max(0, Math.round((activeProgress.value / activeProgress.total) * 100)))
    : 0;

  return (
    <div
      data-tupaq-shell="true"
      className="h-screen w-screen overflow-hidden flex flex-col relative bg-[#fafafa] dark:bg-[#141415] text-neutral-900 dark:text-[#ededed]"
    >
      {/* Ambient Emerald / Scene Refractive Glows */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 z-0 overflow-hidden"
        style={{
          background: `
            radial-gradient(circle at 8% 96%, var(--dh-ambient-a) 0%, transparent 46%),
            radial-gradient(circle at 92% 6%, var(--dh-ambient-b) 0%, transparent 44%)
          `,
        }}
      />

      {/* 1. CUSTOM FRAMELESS TITLEBAR (Identical to DriverHub on Windows & macOS) */}
      <header
        onDoubleClick={(e) => {
          if (e.target.closest('.no-drag-region')) return;
          window.electronAPI?.windowToggleMaximize?.();
        }}
        className="h-10 w-full dh-glass-header border-b flex items-center justify-between pl-4 pr-0 select-none drag-region shrink-0 z-40"
      >
        <div className="flex items-center gap-2.5 no-drag-region">
          <img
            src="./tupaq.png"
            alt="TUPAQ"
            className="w-6 h-6 rounded-md object-contain shrink-0"
          />
          <div className="flex items-baseline gap-2">
            <span className="font-semibold text-[15px] tracking-tight leading-none text-neutral-900 dark:text-[#ededed]">
              <span className="text-orange-600 dark:text-orange-400">TU</span>PAQ
            </span>
            <span className="text-xs text-neutral-500 dark:text-[#85858b] font-normal leading-none hidden sm:inline">
              {t('header.subtitle')}
            </span>
          </div>
        </div>

        {/* Right Titlebar Quick Toggles + Custom Caption Buttons */}
        <div className="flex items-stretch h-full no-drag-region shrink-0">
          <div className="flex items-center gap-1 pr-2">
            <button
              type="button"
              onClick={() => updateSetting('showLiveLogs', !(settings.showLiveLogs !== false))}
              title={t('nav.logsToggle')}
              className={cn(
                'h-7 px-2 rounded-md text-[11px] inline-flex items-center gap-1 transition-colors cursor-pointer',
                settings.showLiveLogs !== false
                  ? 'bg-orange-500/12 text-orange-700 dark:text-orange-300'
                  : 'text-neutral-500 dark:text-[#85858b] hover:bg-black/[0.05] dark:hover:bg-white/[0.06]'
              )}
            >
              <Terminal className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => updateSetting('showRightMonitor', !(settings.showRightMonitor !== false))}
              title={t('nav.monitorToggle')}
              className={cn(
                'h-7 px-2 rounded-md text-[11px] hidden xl:inline-flex items-center gap-1 transition-colors cursor-pointer',
                settings.showRightMonitor !== false
                  ? 'bg-orange-500/12 text-orange-700 dark:text-orange-300'
                  : 'text-neutral-500 dark:text-[#85858b] hover:bg-black/[0.05] dark:hover:bg-white/[0.06]'
              )}
            >
              <PanelRight className="w-3.5 h-3.5" />
            </button>
          </div>

          <button
            type="button"
            aria-label="Minimize window"
            onClick={() => window.electronAPI?.windowMinimize?.()}
            className="w-11 h-full flex items-center justify-center text-neutral-600 dark:text-[#a1a1a6] hover:bg-black/[0.06] dark:hover:bg-white/[0.08] hover:text-neutral-900 dark:hover:text-[#ededed] transition-colors cursor-pointer"
          >
            <svg width="10" height="10" viewBox="0 0 10 10" fill="none">
              <path d="M1.5 5.25H8.5" stroke="currentColor" strokeWidth="1.15" strokeLinecap="round" />
            </svg>
          </button>
          <button
            type="button"
            aria-label="Maximize window"
            onClick={() => window.electronAPI?.windowToggleMaximize?.()}
            className="w-11 h-full flex items-center justify-center text-neutral-600 dark:text-[#a1a1a6] hover:bg-black/[0.06] dark:hover:bg-white/[0.08] hover:text-neutral-900 dark:hover:text-[#ededed] transition-colors cursor-pointer"
          >
            {isMaximized ? (
              <svg width="10" height="10" viewBox="0 0 10 10" fill="none">
                <path d="M3 2.5H7.5V7" stroke="currentColor" strokeWidth="1.05" strokeLinecap="round" strokeLinejoin="round" />
                <rect x="1.5" y="3.5" width="5" height="5" rx="0.6" stroke="currentColor" strokeWidth="1.05" />
              </svg>
            ) : (
              <svg width="10" height="10" viewBox="0 0 10 10" fill="none">
                <rect x="1.75" y="1.75" width="6.5" height="6.5" rx="0.7" stroke="currentColor" strokeWidth="1.05" />
              </svg>
            )}
          </button>
          <button
            type="button"
            aria-label="Close window"
            onClick={() => window.electronAPI?.windowClose?.()}
            className="w-11 h-full flex items-center justify-center text-neutral-600 dark:text-[#a1a1a6] hover:bg-[#e81123] hover:text-white transition-colors cursor-pointer"
          >
            <svg width="10" height="10" viewBox="0 0 10 10" fill="none">
              <path d="M2 2L8 8M8 2L2 8" stroke="currentColor" strokeWidth="1.15" strokeLinecap="round" />
            </svg>
          </button>
        </div>
      </header>

      {/* 2. BODY SHELL: LEFT FLOATING SIDEBAR + CENTER STAGE + RIGHT LIVE IPHONE MONITOR */}
      <div className="flex flex-1 overflow-hidden h-[calc(100vh-40px)] w-full relative z-10">
        {/* LEFT FLOATING LIQUID GLASS SIDEBAR */}
        <aside className="py-3 pl-3 pr-0 h-full relative z-10 no-drag-region shrink-0 select-none flex">
          <div className="w-[222px] dh-glass-chrome dh-floating-panel border rounded-2xl flex flex-col justify-between p-3.5 h-full overflow-y-auto no-scrollbar">
            <div className="flex flex-col gap-3">
              {/* Quick Search Trigger (Ctrl+K) */}
              <div className="pb-3 border-b border-black/[0.06] dark:border-white/[0.06]">
                <button
                  type="button"
                  onClick={() => setPaletteOpen(true)}
                  className="group w-full h-9 px-3 rounded-lg bg-black/[0.035] hover:bg-black/[0.06] dark:bg-white/[0.04] dark:hover:bg-white/[0.07] border border-transparent hover:border-black/[0.06] dark:hover:border-white/[0.06] flex items-center justify-between gap-2 text-[13px] text-neutral-600 dark:text-[#a1a1a6] transition-colors cursor-pointer active:scale-[0.98]"
                >
                  <span className="flex items-center gap-2.5 min-w-0">
                    <Search className="w-4 h-4 stroke-[1.75] text-neutral-500 dark:text-[#85858b] group-hover:text-neutral-800 dark:group-hover:text-[#ededed] shrink-0" />
                    <span className="truncate group-hover:text-neutral-900 dark:group-hover:text-[#ededed]">
                      {t('nav.quickSearch')}
                    </span>
                  </span>
                  <span className="text-[11px] font-mono text-neutral-400 dark:text-[#73737a] shrink-0">Ctrl K</span>
                </button>
              </div>

              {/* Navigation Sections */}
              <LayoutGroup id="tupaq-sidebar-nav">
                <div className="flex flex-col">
                  <span className="text-[11px] font-medium text-neutral-500 dark:text-[#73737a] px-3 pt-1 pb-1.5">
                    {t('nav.zoneMusic')}
                  </span>
                  <nav className="flex flex-col gap-0.5">
                    <NavItem
                      icon={Library}
                      label={t('nav.library')}
                      active={activeTab === 'library'}
                      badgeCount={library.tracks?.length || 0}
                      onClick={() => setActiveTab('library')}
                    />
                    <NavItem
                      icon={Upload}
                      label={t('nav.import')}
                      active={activeTab === 'import'}
                      badgeCount={queue.tracks?.length || 0}
                      onClick={() => setActiveTab('import')}
                    />
                  </nav>

                  <span className="text-[11px] font-medium text-neutral-500 dark:text-[#73737a] px-3 pt-4 pb-1.5">
                    {t('nav.zoneTools')}
                  </span>
                  <nav className="flex flex-col gap-0.5">
                    <NavItem
                      icon={FolderOpen}
                      label={t('nav.apps')}
                      active={activeTab === 'apps'}
                      onClick={() => {
                        setActiveTab('apps');
                        if (device.connected && (!appsState.apps || appsState.apps.length === 0)) {
                          apiPost('/api/apps/action', { action: 'list_apps' }).catch(() => {});
                        }
                      }}
                    />
                    <NavItem
                      icon={Activity}
                      label={t('nav.diagnostics')}
                      active={activeTab === 'diagnostics'}
                      onClick={() => setActiveTab('diagnostics')}
                    />
                  </nav>

                  <span className="text-[11px] font-medium text-neutral-500 dark:text-[#73737a] px-3 pt-4 pb-1.5">
                    {t('nav.zoneSystem')}
                  </span>
                  <nav className="flex flex-col gap-0.5">
                    <NavItem
                      icon={Settings}
                      label={t('nav.settings')}
                      active={activeTab === 'settings'}
                      badgeCount={snap?.updates?.update_available ? 1 : 0}
                      onClick={() => setActiveTab('settings')}
                    />
                  </nav>
                </div>
              </LayoutGroup>
            </div>

            {/* Bottom USB Status Card inside Left Sidebar (like DriverHub's bottom status card) */}
            <button
              type="button"
              onClick={() => setActiveTab('diagnostics')}
              className="mt-3 w-full text-left rounded-xl p-3 bg-white/80 dark:bg-[#19191b]/90 border border-black/[0.07] dark:border-white/[0.08] hover:border-orange-500/35 transition-colors cursor-pointer"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-2 text-xs font-semibold text-neutral-900 dark:text-[#ededed] truncate">
                  <span className={cn('w-2 h-2 rounded-full shrink-0', device.connected ? 'bg-orange-500' : 'bg-neutral-400')} />
                  <span className="truncate">{device.connected ? device.name || 'iPhone' : t('monitor.disconnected')}</span>
                </span>
                <span className="px-1.5 py-0.2 rounded text-[10px] font-mono bg-orange-500/12 text-orange-700 dark:text-orange-300 border border-orange-500/25 shrink-0">
                  USB
                </span>
              </div>
              <p className="text-[11px] text-neutral-500 dark:text-[#85858b] mt-1 truncate">
                {device.connected
                  ? `iOS ${device.details?.version || '—'} · ${formatBytes(device.details?.free_bytes)} free`
                  : 'Click to open USB diagnostics'}
              </p>
            </button>
          </div>
        </aside>

        {/* CENTER WORKSPACE + ACTIVE TRANSFER BAR + OPTIONAL LIVE CONSOLE */}
        <main className="flex-1 flex flex-col min-w-0 h-full overflow-hidden no-drag-region">
          {/* Unified Active Operation / USB Transfer Progress Banner */}
          <AnimatePresence>
            {activeProgress && (
              <motion.div
                initial={{ opacity: 0, y: -8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -8 }}
                className="mx-5 mt-3 px-4 py-2.5 rounded-xl bg-orange-500/10 border border-orange-500/30 flex items-center justify-between gap-3 shrink-0"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between text-xs font-medium text-orange-950 dark:text-orange-200 mb-1.5">
                    <span className="truncate">{activeProgress.label}</span>
                    {!activeProgress.indeterminate && (
                      <span className="font-mono tabular-nums ml-2">{activePct}%</span>
                    )}
                  </div>
                  <div className="w-full h-1.5 rounded-full bg-black/10 dark:bg-white/10 overflow-hidden relative">
                    {activeProgress.indeterminate ? (
                      <motion.div
                        className="h-full w-1/3 rounded-full bg-orange-500"
                        animate={{ x: ['-100%', '300%'] }}
                        transition={{ repeat: Infinity, duration: 1.25, ease: 'easeInOut' }}
                      />
                    ) : (
                      <div
                        className="h-full rounded-full bg-orange-500 transition-[width] duration-200"
                        style={{ width: `${activePct}%` }}
                      />
                    )}
                  </div>
                </div>
                {activeProgress.canControl && (
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => apiPost('/api/transfer/pause')}
                      className="h-7 px-2.5 rounded-lg text-xs bg-white dark:bg-[#19191b] border border-black/10 dark:border-white/10 inline-flex items-center gap-1 cursor-pointer"
                    >
                      {activeProgress.paused ? <Play className="w-3 h-3" /> : <Pause className="w-3 h-3" />}
                      <span>{activeProgress.paused ? 'Reanudar' : 'Pausar'}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => apiPost('/api/transfer/cancel')}
                      className="h-7 px-2.5 rounded-lg text-xs bg-rose-500/15 text-rose-700 dark:text-rose-300 border border-rose-500/30 inline-flex items-center gap-1 cursor-pointer"
                    >
                      <X className="w-3 h-3" />
                      <span>Cancelar</span>
                    </button>
                  </div>
                )}
              </motion.div>
            )}
          </AnimatePresence>

          {/* Active Page View */}
          <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
            {activeTab === 'library' && (
              <LibraryPage
                tracks={library.tracks}
                playlists={library.playlists}
                duplicateIds={library.duplicateIds}
                device={device}
                apps={appsState.apps}
                player={snap?.player}
                artworkRev={artworkRev}
                bridgeCfg={bridgeCfg}
                onRefresh={() => apiPost('/api/library/refresh').catch((e) => pushToast('error', e.message))}
                onGoImport={() => setActiveTab('import')}
                onExportPc={handleExportPc}
                onExportApp={handleExportApp}
                onDeleteTracks={handleDeleteLibraryTracks}
                onInspectTrack={handleInspectTrack}
                onTogglePreview={handleTogglePreview}
                t={t}
              />
            )}

            {activeTab === 'import' && (
              <ImportPage
                queue={queue}
                transfer={transfer}
                device={device}
                history={snap?.history || []}
                player={snap?.player}
                artworkRev={artworkRev}
                bridgeCfg={bridgeCfg}
                onPickFiles={async () => {
                  const files = await window.electronAPI?.pickAudioFiles?.();
                  if (files?.length) apiPost('/api/queue/add', { paths: files }).catch((e) => pushToast('error', e.message));
                }}
                onPickFolder={async () => {
                  const dir = await window.electronAPI?.pickFolder?.(t('import.pickFolder'));
                  if (dir) apiPost('/api/queue/add', { paths: [dir] }).catch((e) => pushToast('error', e.message));
                }}
                onDropPaths={(paths) =>
                  apiPost('/api/queue/add', { paths }).catch((e) => pushToast('error', e.message))
                }
                onEditTrack={(trackId, edits) =>
                  apiPost('/api/queue/edit', { trackId, edits })
                    .then(() => setArtworkRev((r) => r + 1))
                    .catch((e) => pushToast('error', e.message))
                }
                onRemoveTracks={(trackIds, duplicatesOnly) =>
                  apiPost('/api/queue/remove', { trackIds, duplicatesOnly }).catch((e) => pushToast('error', e.message))
                }
                onExportCsv={async () => {
                  const p = await window.electronAPI?.saveCsvDialog?.('tupaq-import-queue.csv');
                  if (p) apiPost('/api/queue/export-csv', { path: p }).catch((e) => pushToast('error', e.message));
                }}
                onStartImport={() =>
                  apiPost('/api/transfer/start', { mode: 'import', options: {} }).catch((e) => pushToast('error', e.message))
                }
                onTogglePreview={handleTogglePreview}
                t={t}
              />
            )}

            {activeTab === 'apps' && (
              <AppFilesPage
                appsState={appsState}
                device={device}
                bridgeCfg={bridgeCfg}
                onListApps={() => apiPost('/api/apps/action', { action: 'list_apps' }).catch((e) => pushToast('error', e.message))}
                onNavigateFolder={(bundleId, relative) =>
                  apiPost('/api/apps/action', { action: 'list_folder', bundleId, relative }).catch((e) =>
                    pushToast('error', e.message)
                  )
                }
                onCreateFolder={(bundleId, relative, name) =>
                  apiPost('/api/apps/action', { action: 'mkdir', bundleId, relative, payload: { name } }).catch((e) =>
                    pushToast('error', e.message)
                  )
                }
                onRenameEntry={(bundleId, target, newName) =>
                  apiPost('/api/apps/action', {
                    action: 'rename',
                    bundleId,
                    relative: appsState.currentPath,
                    payload: { target, newName },
                  }).catch((e) => pushToast('error', e.message))
                }
                onUploadLocal={(bundleId, relative, localPaths, conflictPolicy) =>
                  apiPost('/api/apps/action', {
                    action: 'upload',
                    bundleId,
                    relative,
                    payload: { localPaths, conflictPolicy },
                  }).catch((e) => pushToast('error', e.message))
                }
                onExportEntries={async (bundleId, relative, paths, conflictPolicy) => {
                  const dest = await window.electronAPI?.pickFolder?.(t('apps.export'));
                  if (!dest) return;
                  apiPost('/api/apps/action', {
                    action: 'export',
                    bundleId,
                    relative,
                    payload: { paths, destination: dest, conflictPolicy },
                  }).catch((e) => pushToast('error', e.message));
                }}
                onStageToMusic={(bundleId, relative, paths) =>
                  apiPost('/api/apps/action', {
                    action: 'stage_music',
                    bundleId,
                    relative,
                    payload: { paths },
                  })
                    .then(() => setActiveTab('import'))
                    .catch((e) => pushToast('error', e.message))
                }
                onDeleteEntries={(bundleId, relative, paths) =>
                  apiPost('/api/apps/action', {
                    action: 'delete',
                    bundleId,
                    relative,
                    payload: { paths },
                  }).catch((e) => pushToast('error', e.message))
                }
                t={t}
              />
            )}

            {activeTab === 'diagnostics' && (
              <DiagnosticsPage
                device={device}
                libraryCount={library.tracks?.length || 0}
                transfer={transfer}
                onScanUsb={() => apiPost('/api/device/scan').catch((e) => pushToast('error', e.message))}
                onVerifyAudios={() =>
                  apiPost('/api/transfer/start', { mode: 'diagnose', options: {} }).catch((e) =>
                    pushToast('error', e.message)
                  )
                }
                onResumePending={() =>
                  apiPost('/api/transfer/start', { mode: 'resume', options: {} }).catch((e) =>
                    pushToast('error', e.message)
                  )
                }
                onRepairMetadata={() =>
                  apiPost('/api/transfer/start', { mode: 'repair', options: {} }).catch((e) =>
                    pushToast('error', e.message)
                  )
                }
                t={t}
              />
            )}

            {activeTab === 'settings' && (
              <SettingsPage
                settings={settings}
                version={snap?.version || '0.3.0'}
                ffmpegDetected={snap?.ffmpegDetected || ''}
                updates={snap?.updates}
                onUpdateSetting={updateSetting}
                onUpdateGlass={updateGlass}
                onResetDefaults={async () => {
                  const res = await apiPost('/api/settings/reset');
                  applySettingsSideEffects(res);
                  pushToast('info', 'Preferences restored to defaults.');
                }}
                onCheckUpdates={() =>
                  apiPost('/api/updates/check')
                    .then((r) =>
                      pushToast(
                        'info',
                        r.update_available ? `Update available: ${r.latest}` : `TUPAQ v${snap?.version} is up to date.`
                      )
                    )
                    .catch((e) => pushToast('error', e.message))
                }
                onPickLibraryFolder={async () => {
                  const dir = await window.electronAPI?.pickFolder?.(t('settings.defaultFolder'));
                  if (dir) updateSetting('libraryPath', dir);
                }}
                onPickFfmpeg={async () => {
                  const exe = await window.electronAPI?.pickExecutable?.();
                  if (exe) updateSetting('ffmpegPath', exe);
                }}
                t={t}
              />
            )}
          </div>

          {/* Bottom Docked Live Transfer & USB Logs Console */}
          {settings.showLiveLogs !== false && activeTab !== 'settings' && (
            <div className="px-5 pb-3 shrink-0">
              <LiveLogsConsole
                logs={logs}
                onClear={() => apiPost('/api/logs/clear').catch(() => {})}
                t={t}
              />
            </div>
          )}
        </main>

        {/* RIGHT FLOATING LIVE IPHONE MONITOR RAIL */}
        {settings.showRightMonitor !== false && (
          <LiveIphoneMonitor
            device={device}
            libraryCount={library.tracks?.length || 0}
            appsCount={appsState.apps?.length || 0}
            onRefresh={() => apiPost('/api/library/refresh').catch((e) => pushToast('error', e.message))}
            onOpenDiagnostics={() => setActiveTab('diagnostics')}
            t={t}
          />
        )}
      </div>

      {/* Track Inspector Modal */}
      <GlassModal
        isOpen={Boolean(inspectedTrack)}
        onClose={() => setInspectedTrack(null)}
        title={inspectedTrack?.title || 'Detalles de canción'}
        subtitle={`${inspectedTrack?.artist || ''} · ${inspectedTrack?.album || ''}`}
        width={520}
      >
        {inspectedTrack && (
          <div className="flex flex-col gap-4 text-xs">
            <div className="flex items-start gap-4">
              <div className="w-24 h-24 rounded-xl overflow-hidden bg-orange-500/10 border border-orange-500/20 flex items-center justify-center shrink-0">
                {inspectedTrack.artwork_data_url ? (
                  <img src={inspectedTrack.artwork_data_url} alt="" className="w-full h-full object-cover" />
                ) : (
                  <Music2 className="w-8 h-8 text-orange-500" />
                )}
              </div>
              <div className="flex-1 min-w-0 flex flex-col gap-1.5">
                <div className="flex items-center gap-2 flex-wrap">
                  <FormatBadge label={inspectedTrack.format_label} />
                  {inspectedTrack.artwork_dimensions && (
                    <span className="font-mono text-[11px] text-neutral-500 dark:text-[#a1a1a6]">
                      Cover {inspectedTrack.artwork_dimensions}
                    </span>
                  )}
                </div>
                <div className="grid grid-cols-2 gap-x-4 gap-y-1 mt-1 text-neutral-600 dark:text-[#a1a1a6] font-mono text-[11px]">
                  <span>Duración: {formatDuration(inspectedTrack.duration)}</span>
                  <span>Tamaño: {formatBytes(inspectedTrack.size)}</span>
                  {inspectedTrack.sample_rate && <span>Sample: {inspectedTrack.sample_rate} Hz</span>}
                  {inspectedTrack.bitrate && <span>Bitrate: {inspectedTrack.bitrate} kbps</span>}
                </div>
                <div className="font-mono text-[10.5px] text-neutral-400 dark:text-[#73737a] truncate mt-1 select-text">
                  {inspectedTrack.path}
                </div>
              </div>
            </div>

            {inspectedTrack.lyrics && (
              <div className="rounded-xl bg-[#fafafa] dark:bg-[#111113] border border-black/[0.06] dark:border-white/[0.07] p-3 max-h-44 overflow-y-auto whitespace-pre-wrap text-neutral-700 dark:text-[#d4d4d8] select-text">
                {inspectedTrack.lyrics}
              </div>
            )}
          </div>
        )}
      </GlassModal>

      {/* Global Ctrl+K Quick Search Palette */}
      <QuickSearchPalette
        isOpen={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        tracks={library.tracks}
        appEntries={appsState.entries}
        onNavigate={(tab) => setActiveTab(tab)}
        onSelectTrack={(tr) => {
          setActiveTab('library');
          handleInspectTrack('library', tr.id);
        }}
        onSelectAppEntry={(e) => {
          setActiveTab('apps');
          if (e.kind === 'dir' && appsState.currentBundle) {
            apiPost('/api/apps/action', {
              action: 'list_folder',
              bundleId: appsState.currentBundle,
              relative: e.relative,
            }).catch(() => {});
          }
        }}
        onAction={(act) => {
          if (act === 'refresh') apiPost('/api/library/refresh').catch(() => {});
          if (act === 'theme-dark') updateSetting('theme', 'dark');
          if (act === 'theme-light') updateSetting('theme', 'light');
        }}
        t={t}
      />

      {/* Floating Notification Toasts */}
      <ToastTray toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}
