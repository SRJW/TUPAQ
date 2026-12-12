import React from 'react';
import { BatteryCharging, Cpu, HardDrive, RefreshCw, Activity } from 'lucide-react';
import { cn, formatBytes } from '../utils/format';

function PhoneVectorVisual({ connected, hasError }) {
  if (!connected) {
    return (
      <div className="rounded-xl aspect-square w-full flex items-center justify-center relative overflow-hidden border border-black/[0.08] dark:border-white/[0.08] bg-white dark:bg-[#19191b]">
        <svg viewBox="0 0 160 160" className="w-full h-full max-w-[152px] absolute inset-0 m-auto pointer-events-none">
          <circle cx="80" cy="80" r="58" fill="none" className="stroke-neutral-100 dark:stroke-[#232325]" strokeWidth="1.5" />
          <circle cx="80" cy="80" r="43" fill="rgba(16, 185, 129, 0.03)" stroke="#10B981" strokeOpacity="0.25" strokeWidth="1.2" strokeDasharray="3 3" />
          <circle cx="80" cy="80" r="56" fill="none" stroke="#10B981" strokeWidth="0.9" className="dh-svg-radar" />
        </svg>

        <svg viewBox="0 0 160 160" className="w-full h-full max-w-[152px] relative z-10 dh-html-float-phone">
          <rect x="66.5" y="51" width="27" height="48" rx="5.5" className="fill-white dark:fill-[#232325]" stroke="#10B981" strokeWidth="1.5" />
          <rect x="69" y="53.5" width="22" height="43" rx="3.5" className="fill-neutral-50 dark:fill-[#141415] stroke-neutral-200 dark:stroke-white/[0.08]" strokeWidth="0.8" />
          <rect x="76" y="55" width="8" height="1.5" rx="0.75" fill="#71717A" />
          <g className="dh-svg-soft-pulse">
            <line x1="80" y1="66" x2="80" y2="82" stroke="#10B981" strokeWidth="1.25" strokeLinecap="round" />
            <path d="M 78 68.5 L 80 65 L 82 68.5 Z" fill="#10B981" />
            <circle cx="80" cy="83" r="1.4" fill="#10B981" />
          </g>
          <line x1="80" y1="101" x2="80" y2="110" stroke="#10B981" strokeWidth="1.3" strokeDasharray="2 2" />
          <rect x="77.5" y="110" width="5" height="5.5" rx="1.1" className="fill-white dark:fill-[#232325]" stroke="#10B981" strokeWidth="1" />
        </svg>
      </div>
    );
  }

  return (
    <div
      className={cn(
        'rounded-xl aspect-square w-full flex items-center justify-center relative overflow-hidden transition-colors duration-200',
        hasError
          ? 'bg-amber-50/40 dark:bg-amber-950/20 border border-amber-500/40'
          : 'bg-emerald-50/40 dark:bg-emerald-950/20 border border-emerald-500/35'
      )}
    >
      <svg viewBox="0 0 160 160" className="w-full h-full max-w-[152px] relative z-10">
        <circle
          cx="80"
          cy="80"
          r="52"
          fill="none"
          stroke={hasError ? '#F59E0B' : '#10B981'}
          strokeWidth="1"
          strokeDasharray="3 3"
          opacity="0.45"
        />
        <circle
          cx="80"
          cy="80"
          r="43"
          fill={hasError ? 'rgba(245, 158, 11, 0.08)' : 'rgba(16, 185, 129, 0.08)'}
          stroke={hasError ? 'rgba(245, 158, 11, 0.28)' : 'rgba(16, 185, 129, 0.28)'}
          strokeWidth="1"
        />
        <rect
          x="66.5"
          y="51"
          width="27"
          height="54"
          rx="5"
          className="fill-white dark:fill-[#232325]"
          stroke={hasError ? '#F59E0B' : '#10B981'}
          strokeWidth="1.5"
        />
        <rect
          x="68.8"
          y="53.3"
          width="22.4"
          height="49.4"
          rx="3.6"
          className="fill-neutral-50 dark:fill-[#141415] stroke-neutral-200 dark:stroke-white/[0.08]"
          strokeWidth="0.8"
        />
        {/* Dynamic Island pill */}
        <rect x="75.5" y="55" width="9" height="2" rx="1" fill="#52525B" />
        <circle cx="80" cy="75" r="10.2" fill={hasError ? '#F59E0B' : '#10B981'} className="dh-svg-badge-aura" />
        <circle cx="80" cy="75" r="7.4" fill={hasError ? '#F59E0B' : '#10B981'} />
        <path
          d="M 76.8 75 L 79 77.2 L 83.2 73"
          fill="none"
          stroke="#FFFFFF"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <rect x="75" y="99.5" width="10" height="0.8" rx="0.4" className="fill-neutral-300 dark:fill-neutral-700" />
        <line x1="80" y1="105.5" x2="80" y2="117" stroke={hasError ? '#F59E0B' : '#10B981'} strokeWidth="1.6" strokeLinecap="round" />
      </svg>
    </div>
  );
}

function StatusRow({ label, active, valueText }) {
  return (
    <div
      className={cn(
        'flex items-center justify-between px-3 py-2 rounded-lg border text-xs transition-colors',
        active
          ? 'bg-emerald-500/[0.08] border-emerald-500/25 text-emerald-900 dark:text-emerald-200'
          : 'bg-white/70 dark:bg-[#19191b]/80 border-black/[0.06] dark:border-white/[0.06] text-neutral-600 dark:text-[#a1a1a6]'
      )}
    >
      <span className="flex items-center gap-2 min-w-0">
        <span className={cn('w-1.5 h-1.5 rounded-full shrink-0', active ? 'bg-emerald-500' : 'bg-neutral-400 dark:bg-[#63636a]')} />
        <span className="truncate font-medium">{label}</span>
      </span>
      <span className={cn('text-[11px] font-mono tabular-nums shrink-0', active ? 'text-emerald-700 dark:text-emerald-400 font-medium' : 'text-neutral-400 dark:text-[#73737a]')}>
        {valueText}
      </span>
    </div>
  );
}

export function LiveIphoneMonitor({ device, libraryCount = 0, appsCount = 0, onRefresh, onOpenDiagnostics, t }) {
  const connected = Boolean(device?.connected);
  const details = device?.details || {};
  const bat = details.battery || {};
  const hasError = Boolean(device?.error);

  const totalBytes = Number(details.total_bytes) || 0;
  const freeBytes = Number(details.free_bytes) || 0;
  const usedPct = totalBytes > 0 ? Math.min(100, Math.round(((totalBytes - freeBytes) / totalBytes) * 100)) : 0;

  return (
    <aside className="py-3 pr-3 pl-0 h-full relative z-10 no-drag-region shrink-0 select-none hidden xl:flex">
      <div className="w-[254px] dh-glass-chrome dh-floating-panel border rounded-2xl p-4 h-full flex flex-col justify-between transition-colors overflow-y-auto no-scrollbar">
        <div>
          <div className="flex items-center justify-between mb-3">
            <h4 className="font-medium text-neutral-800 dark:text-[#ededed] text-[13px]">{t('monitor.title')}</h4>
            <span className="flex h-2 w-2 relative">
              {connected && <span className="animate-ping absolute inline-flex h-full w-full rounded-full opacity-60 bg-emerald-400" />}
              <span className={cn('relative inline-flex rounded-full h-2 w-2', connected ? 'bg-emerald-500' : 'bg-neutral-400 dark:bg-[#85858b]')} />
            </span>
          </div>

          <div className="mb-3">
            <PhoneVectorVisual connected={connected} hasError={hasError} />
          </div>

          <div className="text-center mb-3.5 min-h-[52px] flex flex-col items-center justify-center">
            {connected ? (
              <div className="flex flex-col items-center w-full px-1">
                <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-md text-[11px] font-medium border mb-1 bg-emerald-600/10 text-emerald-700 dark:text-emerald-300 border-emerald-600/20">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                  <span>{t('monitor.connected')}</span>
                </div>
                <h5 className="text-[13px] font-semibold text-neutral-900 dark:text-[#ededed] leading-tight truncate max-w-full">
                  {device?.name || 'iPhone'}
                </h5>
                <div className="inline-flex items-center gap-1 mt-1 px-2 py-0.5 rounded-md text-[11px] font-medium bg-white dark:bg-[#19191b] text-neutral-700 dark:text-[#a1a1a6] border border-black/[0.08] dark:border-white/[0.08]">
                  <Cpu className="w-3 h-3 text-emerald-600 dark:text-emerald-400 shrink-0" />
                  <span>{details.model || 'Apple Silicon'}</span>
                  {details.version && <span className="opacity-75 font-mono text-[10.5px]">· iOS {details.version}</span>}
                </div>
              </div>
            ) : (
              <p className="text-xs text-neutral-500 dark:text-[#85858b] leading-relaxed px-2">
                {t('monitor.connectHint')}
              </p>
            )}
          </div>

          <div className="flex flex-col gap-1.5">
            <StatusRow
              label={t('monitor.usbLink')}
              active={connected}
              valueText={connected ? t('monitor.active') : t('monitor.waiting')}
            />
            <StatusRow
              label={t('monitor.afcMusic')}
              active={connected && device?.libraryReady}
              valueText={connected && device?.libraryReady ? `${libraryCount}` : t('monitor.waiting')}
            />
            <StatusRow
              label={t('monitor.houseArrest')}
              active={connected}
              valueText={connected ? (appsCount ? `${appsCount} apps` : t('monitor.active')) : t('monitor.waiting')}
            />
          </div>

          {connected && (bat.charge_percent != null || totalBytes > 0) && (
            <div className="mt-3 pt-3 border-t border-black/[0.06] dark:border-white/[0.06] flex flex-col gap-2">
              {bat.charge_percent != null && (
                <div className="rounded-lg bg-white/75 dark:bg-[#19191b]/85 border border-black/[0.06] dark:border-white/[0.06] px-2.5 py-2">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="inline-flex items-center gap-1.5 text-neutral-600 dark:text-[#a1a1a6]">
                      <BatteryCharging className="w-3.5 h-3.5 text-emerald-500" />
                      <span>{t('monitor.batteryHealth')}</span>
                    </span>
                    <span className="font-mono font-medium text-neutral-900 dark:text-[#ededed]">
                      {bat.charge_percent}% {bat.health_percent ? `· ${Math.round(bat.health_percent)}%` : ''}
                    </span>
                  </div>
                </div>
              )}

              {totalBytes > 0 && (
                <div className="rounded-lg bg-white/75 dark:bg-[#19191b]/85 border border-black/[0.06] dark:border-white/[0.06] px-2.5 py-2">
                  <div className="flex items-center justify-between text-[11px] mb-1">
                    <span className="inline-flex items-center gap-1.5 text-neutral-600 dark:text-[#a1a1a6]">
                      <HardDrive className="w-3.5 h-3.5 text-sky-500" />
                      <span>{t('monitor.freeSpace')}</span>
                    </span>
                    <span className="font-mono font-medium text-neutral-900 dark:text-[#ededed]">
                      {formatBytes(freeBytes)}
                    </span>
                  </div>
                  <div className="w-full h-1.5 rounded-full bg-neutral-200 dark:bg-[#27272a] overflow-hidden">
                    <div
                      className="h-full rounded-full bg-emerald-500 transition-[width] duration-300"
                      style={{ width: `${usedPct}%` }}
                    />
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        <div className="mt-3 pt-2.5 border-t border-black/[0.06] dark:border-white/[0.06] flex items-center gap-1.5">
          <button
            type="button"
            onClick={onRefresh}
            disabled={device?.libraryLoading}
            className="flex-1 h-8 px-2.5 rounded-lg text-xs font-medium bg-white hover:bg-[#f4f4f5] dark:bg-[#19191b] dark:hover:bg-[#232325] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer active:scale-[0.98] disabled:opacity-50"
          >
            <RefreshCw className={cn('w-3.5 h-3.5', device?.libraryLoading && 'animate-spin text-emerald-500')} />
            <span>{t('library.refresh')}</span>
          </button>
          <button
            type="button"
            onClick={onOpenDiagnostics}
            title={t('nav.diagnostics')}
            className="h-8 w-8 rounded-lg bg-white hover:bg-[#f4f4f5] dark:bg-[#19191b] dark:hover:bg-[#232325] text-neutral-700 dark:text-[#d4d4d8] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center justify-center transition-colors cursor-pointer active:scale-[0.98]"
          >
            <Activity className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
          </button>
        </div>
      </div>
    </aside>
  );
}
