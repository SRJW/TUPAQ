import React, { useState } from 'react';
import {
  BatteryCharging,
  HardDrive,
  RefreshCw,
  ShieldCheck,
  Copy,
  Check,
  FolderOpen,
  Thermometer,
  Zap,
  Wrench,
  Smartphone,
} from 'lucide-react';
import { CleanSwitch } from './Primitives';
import { formatBytes } from '../utils/format';

function MetricTile({ label, value, sub, icon: Icon, accent = 'text-emerald-600 dark:text-emerald-400' }) {
  return (
    <div className="rounded-xl bg-[#fafafa] dark:bg-[#111113] border border-black/[0.06] dark:border-white/[0.07] p-3.5 flex items-start justify-between gap-2">
      <div className="min-w-0">
        <span className="text-[11px] text-neutral-500 dark:text-[#85858b] block">{label}</span>
        <span className="text-base font-semibold font-mono tabular-nums text-neutral-900 dark:text-[#ededed] mt-0.5 block truncate">
          {value}
        </span>
        {sub && <span className="text-[11px] text-neutral-500 dark:text-[#a1a1a6] mt-0.5 block">{sub}</span>}
      </div>
      {Icon && (
        <span className="w-8 h-8 rounded-lg bg-white dark:bg-[#19191b] border border-black/[0.06] dark:border-white/[0.08] flex items-center justify-center shrink-0">
          <Icon className={`w-4 h-4 ${accent}`} />
        </span>
      )}
    </div>
  );
}

export function DiagnosticsPage({
  device,
  libraryCount = 0,
  transfer,
  onScanUsb,
  onVerifyAudios,
  onResumePending,
  onRepairMetadata,
  t,
}) {
  const [copied, setCopied] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);

  const connected = Boolean(device?.connected);
  const details = device?.details || {};
  const bat = details.battery || {};
  const totalBytes = Number(details.total_bytes) || 0;
  const freeBytes = Number(details.free_bytes) || 0;
  const usedBytes = Math.max(0, totalBytes - freeBytes);
  const usedPct = totalBytes > 0 ? Math.min(100, Math.round((usedBytes / totalBytes) * 100)) : 0;

  const copyReport = async () => {
    const payload =
      device?.lastDiagnostic ||
      JSON.stringify(
        {
          connected,
          name: device?.name,
          details,
          libraryCount,
        },
        null,
        2
      );
    await window.electronAPI?.writeClipboard?.(payload);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="flex-1 overflow-y-auto px-5 pt-5 pb-6 select-none min-w-0">
      <div className="max-w-5xl w-full mx-auto flex flex-col gap-5">
        {/* Header */}
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-[#ededed] leading-tight">
              {t('diag.title')}
            </h1>
            <p className="text-xs text-neutral-500 dark:text-[#a1a1a6] mt-1">{t('diag.subtitle')}</p>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <button
              type="button"
              onClick={onScanUsb}
              className="h-8 px-3 rounded-lg text-xs font-medium bg-white hover:bg-[#f4f4f5] dark:bg-[#19191b] dark:hover:bg-[#232325] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5 text-emerald-500" />
              <span>{t('diag.scanUsb')}</span>
            </button>

            <button
              type="button"
              disabled={!connected || transfer?.active}
              onClick={onVerifyAudios}
              className="h-8 px-3.5 rounded-lg text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 dark:bg-emerald-500 dark:hover:bg-emerald-400 text-white dark:text-[#06150e] inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-45"
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              <span>{t('diag.verifyAudios')}</span>
            </button>

            <button
              type="button"
              onClick={copyReport}
              className="h-8 px-3 rounded-lg text-xs font-medium bg-white hover:bg-[#f4f4f5] dark:bg-[#19191b] dark:hover:bg-[#232325] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 cursor-pointer"
            >
              {copied ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
              <span>{copied ? 'Copiado' : t('diag.copyReport')}</span>
            </button>

            {device?.backupPath && (
              <button
                type="button"
                onClick={() => window.electronAPI?.openPath?.(device.backupPath)}
                className="h-8 px-3 rounded-lg text-xs font-medium bg-white hover:bg-[#f4f4f5] dark:bg-[#19191b] dark:hover:bg-[#232325] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 cursor-pointer"
              >
                <FolderOpen className="w-3.5 h-3.5 text-emerald-500" />
                <span>{t('diag.openBackups')}</span>
              </button>
            )}
          </div>
        </div>

        {/* Device Readiness Banner Card */}
        <div className="dh-surface-card bg-white dark:bg-[#19191b] border border-emerald-600/30 dark:border-emerald-500/30 rounded-2xl p-4 flex items-center justify-between gap-4 flex-wrap">
          <div className="flex items-center gap-3.5 min-w-0">
            <div className="w-11 h-11 rounded-xl bg-emerald-500/12 border border-emerald-500/25 flex items-center justify-center text-emerald-600 dark:text-emerald-400 shrink-0">
              <Smartphone className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className="px-2 py-0.5 rounded-md text-[11px] font-medium bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border border-emerald-500/20">
                  {connected ? 'Device Ready · Lockdown Pair' : 'Waiting for USB iPhone'}
                </span>
                {details.version && (
                  <span className="text-xs font-mono text-neutral-500 dark:text-[#a1a1a6]">iOS {details.version}</span>
                )}
              </div>
              <h3 className="text-base font-semibold text-neutral-900 dark:text-[#ededed] mt-0.5 truncate">
                {connected ? `${device.name} (${details.model || 'iPhone'})` : 'Ningún iPhone detectado'}
              </h3>
            </div>
          </div>

          <div className="text-right font-mono text-xs text-neutral-500 dark:text-[#a1a1a6]">
            <div>Catálogo: {libraryCount} canciones</div>
            <div>AFC / SQLite / CDB verificado</div>
          </div>
        </div>

        {/* 2-Column Telemetry Grid (Power Toolbox style) */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* Battery Telemetry */}
          <section className="lg:col-span-6 dh-surface-card bg-white dark:bg-[#19191b] border border-black/[0.08] dark:border-white/[0.08] rounded-2xl p-5 flex flex-col gap-3.5">
            <span className="text-xs font-medium text-neutral-500 dark:text-[#85858b]">{t('diag.batteryCard')}</span>
            <div className="grid grid-cols-2 gap-3">
              <MetricTile
                label="Carga actual"
                value={bat.charge_percent != null ? `${bat.charge_percent}%` : '—'}
                sub={bat.is_charging ? 'Cargando por USB' : 'En batería'}
                icon={BatteryCharging}
              />
              <MetricTile
                label="Salud real"
                value={bat.health_percent != null ? `${bat.health_percent}%` : '—'}
                sub={bat.max_capacity_mah ? `${bat.max_capacity_mah} / ${bat.design_capacity_mah} mAh` : 'Capacidad nominal'}
                icon={ShieldCheck}
              />
              <MetricTile
                label="Ciclos de carga"
                value={bat.cycle_count != null ? String(bat.cycle_count) : '—'}
                sub=" Apple SmartBattery"
                icon={RefreshCw}
                accent="text-sky-500"
              />
              <MetricTile
                label="Temperatura / Voltaje"
                value={bat.temperature_c != null ? `${bat.temperature_c} °C` : '—'}
                sub={bat.voltage_v != null ? `${bat.voltage_v} V` : ''}
                icon={bat.temperature_c != null ? Thermometer : Zap}
                accent="text-amber-500"
              />
            </div>
          </section>

          {/* Storage & Recovery */}
          <section className="lg:col-span-6 dh-surface-card bg-white dark:bg-[#19191b] border border-black/[0.08] dark:border-white/[0.08] rounded-2xl p-5 flex flex-col justify-between gap-4">
            <div className="flex flex-col gap-3">
              <span className="text-xs font-medium text-neutral-500 dark:text-[#85858b]">{t('diag.storageCard')}</span>
              <div className="rounded-xl bg-[#fafafa] dark:bg-[#111113] border border-black/[0.06] dark:border-white/[0.07] p-4">
                <div className="flex items-center justify-between text-xs mb-2">
                  <span className="inline-flex items-center gap-1.5 font-medium text-neutral-800 dark:text-[#ededed]">
                    <HardDrive className="w-4 h-4 text-emerald-500" />
                    <span>Capacidad del iPhone</span>
                  </span>
                  <span className="font-mono text-neutral-600 dark:text-[#a1a1a6]">
                    {totalBytes > 0 ? `${formatBytes(freeBytes)} libres de ${formatBytes(totalBytes)}` : '—'}
                  </span>
                </div>
                <div className="w-full h-2 rounded-full bg-neutral-200 dark:bg-[#27272a] overflow-hidden">
                  <div className="h-full rounded-full bg-emerald-500" style={{ width: `${usedPct}%` }} />
                </div>
              </div>

              {device?.lastDiagnostic && (
                <pre className="rounded-xl bg-[#fafafa] dark:bg-[#111113] border border-black/[0.06] dark:border-white/[0.07] p-3 font-mono text-[11px] text-neutral-600 dark:text-[#a1a1a6] max-h-28 overflow-y-auto whitespace-pre-wrap select-text">
                  {device.lastDiagnostic}
                </pre>
              )}
            </div>

            <div className="pt-3 border-t border-black/[0.06] dark:border-white/[0.07] flex flex-col gap-3">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-2 text-xs font-medium text-neutral-800 dark:text-[#ededed]">
                  <Wrench className="w-3.5 h-3.5 text-emerald-500" />
                  <span>{t('diag.recoveryCard')}</span>
                </span>
                <CleanSwitch checked={showAdvanced} onChange={setShowAdvanced} ariaLabel={t('diag.recoveryCard')} />
              </div>

              {showAdvanced && (
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={!connected || !device?.hasPendingRecovery || transfer?.active}
                    onClick={onResumePending}
                    className="h-8 px-3 rounded-lg text-xs font-medium bg-[#fafafa] dark:bg-[#232326] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] cursor-pointer disabled:opacity-45"
                  >
                    {t('diag.resumeImport')}
                  </button>
                  <button
                    type="button"
                    disabled={!connected || transfer?.active}
                    onClick={onRepairMetadata}
                    className="h-8 px-3 rounded-lg text-xs font-medium bg-[#fafafa] dark:bg-[#232326] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] cursor-pointer disabled:opacity-45"
                  >
                    {t('diag.repairMeta')}
                  </button>
                </div>
              )}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
