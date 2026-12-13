import React from 'react';
import {
  Sun,
  Moon,
  Monitor,
  Droplets,
  Sparkles,
  Layers,
  FolderOpen,
  RefreshCw,
  RotateCcw,
  ExternalLink,
  Disc3,
} from 'lucide-react';
import { CleanSwitch, SegmentedTabs } from './Primitives';
import {
  GLASS_MODES,
  GLASS_PRESET_FROST,
  GLASS_SCENES,
  clampFrost,
  getGlassSceneMeta,
  normalizeGlassMode,
  normalizeGlassScene,
} from '../utils/liquidGlass';
import { cn } from '../utils/format';

function SettingSwitchRow({ title, desc, checked, onChange, disabled = false }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <div className="flex flex-col min-w-0">
        <span className="text-sm font-medium text-neutral-900 dark:text-[#ededed] leading-tight">{title}</span>
        {desc && <span className="text-xs text-neutral-500 dark:text-[#a1a1a6] leading-snug mt-0.5">{desc}</span>}
      </div>
      <CleanSwitch checked={checked} onChange={onChange} disabled={disabled} ariaLabel={title} />
    </div>
  );
}

export function SettingsPage({
  settings,
  version,
  ffmpegDetected,
  updates,
  onUpdateSetting,
  onUpdateGlass,
  onResetDefaults,
  onCheckUpdates,
  onPickLibraryFolder,
  onPickFfmpeg,
  t,
}) {
  const activeGlassMode = normalizeGlassMode(settings.glassMode);
  const activeGlassScene = normalizeGlassScene(settings.glassScene);
  const sceneMeta = getGlassSceneMeta(activeGlassScene);
  const activeFrost =
    activeGlassMode === 'off'
      ? 0
      : clampFrost(
          typeof settings.glassFrost === 'number' ? settings.glassFrost : GLASS_PRESET_FROST[activeGlassMode],
          GLASS_PRESET_FROST[activeGlassMode]
        );
  const frostPct = Math.round((activeFrost / 28) * 100);

  return (
    <div className="flex-1 overflow-y-auto px-5 pt-5 pb-6 select-none min-w-0">
      <div className="max-w-5xl w-full mx-auto flex flex-col gap-5">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-[#ededed] leading-tight">
            {t('settings.title')}
          </h1>
          <p className="text-xs text-neutral-500 dark:text-[#a1a1a6] mt-1">{t('settings.subtitle')}</p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* LEFT COLUMN: General (Theme + Liquid Glass + Language + Workspace rails) + About TUPAQ */}
          <div className="lg:col-span-6 flex flex-col gap-5 min-w-0">
            <section className="dh-surface-card bg-white dark:bg-[#19191b] border border-black/[0.08] dark:border-white/[0.08] rounded-xl p-5 shadow-[0_1px_2px_rgba(0,0,0,0.04)] flex flex-col gap-4">
              <span className="text-xs font-medium text-neutral-500 dark:text-[#85858b]">{t('settings.general')}</span>

              {/* Row 1: Theme Selector (Light / Dark / System) */}
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-col min-w-0">
                  <span className="text-sm font-medium text-neutral-900 dark:text-[#ededed] leading-tight">
                    {t('settings.theme')}
                  </span>
                  <span className="text-xs text-neutral-500 dark:text-[#a1a1a6] mt-0.5">{t('settings.themeDesc')}</span>
                </div>
                <SegmentedTabs
                  layoutId="settings-theme-tabs"
                  value={settings.theme || 'dark'}
                  onChange={(val) => onUpdateSetting('theme', val)}
                  options={[
                    {
                      value: 'light',
                      label: t('settings.themeLight'),
                      icon: (
                        <Sun
                          className={cn(
                            'w-3.5 h-3.5',
                            settings.theme === 'light' ? 'text-orange-600 dark:text-orange-400' : 'opacity-70'
                          )}
                        />
                      ),
                    },
                    {
                      value: 'dark',
                      label: t('settings.themeDark'),
                      icon: (
                        <Moon
                          className={cn(
                            'w-3.5 h-3.5',
                            settings.theme === 'dark' ? 'text-orange-600 dark:text-orange-400' : 'opacity-70'
                          )}
                        />
                      ),
                    },
                    {
                      value: 'system',
                      label: t('settings.themeSystem'),
                      icon: (
                        <Monitor
                          className={cn(
                            'w-3.5 h-3.5',
                            settings.theme === 'system' ? 'text-orange-600 dark:text-orange-400' : 'opacity-70'
                          )}
                        />
                      ),
                    },
                  ]}
                />
              </div>

              {/* Row 2: DriverHub Liquid Glass Control Stage (Clear / Frosted / Off + Emerald Preview + Frost 0..28px) */}
              <div className="dh-clear-subsurface rounded-xl bg-[#fafafa] dark:bg-[#0f0f10] border border-black/[0.07] dark:border-white/[0.08] p-3.5 flex flex-col gap-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-col min-w-0">
                    <span className="text-sm font-medium text-neutral-900 dark:text-[#ededed] leading-tight">
                      {t('settings.liquidGlass')}
                    </span>
                    <span className="text-xs text-neutral-500 dark:text-[#a1a1a6] mt-0.5">
                      {t('settings.liquidGlassDesc')}
                    </span>
                  </div>

                  <SegmentedTabs
                    layoutId="settings-glass-tabs"
                    value={activeGlassMode}
                    onChange={(nextMode) => onUpdateGlass(nextMode, GLASS_PRESET_FROST[nextMode], activeGlassScene)}
                    options={[
                      {
                        value: 'clear',
                        label: t('settings.glassClear'),
                        icon: (
                          <Droplets
                            className={cn(
                              'w-3.5 h-3.5',
                              activeGlassMode === 'clear' ? 'text-orange-600 dark:text-orange-400' : 'opacity-70'
                            )}
                          />
                        ),
                      },
                      {
                        value: 'frosted',
                        label: t('settings.glassFrosted'),
                        icon: (
                          <Sparkles
                            className={cn(
                              'w-3.5 h-3.5',
                              activeGlassMode === 'frosted' ? 'text-orange-600 dark:text-orange-400' : 'opacity-70'
                            )}
                          />
                        ),
                      },
                      {
                        value: 'off',
                        label: t('settings.glassOff'),
                        icon: (
                          <Layers
                            className={cn(
                              'w-3.5 h-3.5',
                              activeGlassMode === 'off' ? 'text-orange-600 dark:text-orange-400' : 'opacity-70'
                            )}
                          />
                        ),
                      },
                    ]}
                  />
                </div>

                {/* Live Refractive Preview Bar (click cycles Emerald / Ocean / Sunset / Graphite) */}
                <button
                  type="button"
                  onClick={() => {
                    const idx = GLASS_SCENES.findIndex((s) => s.id === activeGlassScene);
                    const next = GLASS_SCENES[(idx + 1) % GLASS_SCENES.length].id;
                    onUpdateGlass(activeGlassMode, activeFrost, next);
                  }}
                  title="Click to cycle ambient glass scene"
                  className="relative h-14 w-full rounded-lg overflow-hidden border border-black/[0.07] dark:border-white/[0.08] flex items-center justify-center cursor-pointer group"
                  style={{ backgroundImage: sceneMeta.previewBg }}
                >
                  <span
                    className="h-8 px-3.5 rounded-full border inline-flex items-center gap-2 text-xs font-medium text-neutral-900 dark:text-[#f4f4f5] transition-transform duration-150 group-hover:scale-[1.03]"
                    style={{
                      backgroundColor: 'var(--dh-glass-surface)',
                      borderColor: 'var(--dh-glass-border)',
                      backdropFilter: 'blur(var(--dh-glass-blur)) saturate(var(--dh-glass-saturate))',
                      WebkitBackdropFilter: 'blur(var(--dh-glass-blur)) saturate(var(--dh-glass-saturate))',
                      boxShadow: '0 4px 14px rgba(0, 0, 0, 0.2), inset 0 1px 0 var(--dh-glass-edge)',
                    }}
                  >
                    <span className={cn('w-2 h-2 rounded-full', sceneMeta.dotClass)} />
                    <span>
                      {activeGlassMode === 'clear'
                        ? t('settings.glassClear')
                        : activeGlassMode === 'off'
                          ? t('settings.glassOff')
                          : t('settings.glassFrosted')}
                    </span>
                    <span className="text-[10.5px] font-mono tabular-nums opacity-75">{activeFrost}px</span>
                  </span>
                </button>

                {/* Frost Blur Slider (0px .. 28px) */}
                <div className="flex items-center gap-3">
                  <span className="text-xs text-neutral-500 dark:text-[#a1a1a6] w-10 shrink-0">
                    {t('settings.frost')}
                  </span>
                  <input
                    type="range"
                    min={0}
                    max={28}
                    step={1}
                    disabled={activeGlassMode === 'off'}
                    value={activeFrost}
                    onChange={(e) => onUpdateGlass(activeGlassMode, Number(e.target.value), activeGlassScene)}
                    className="dh-frost-slider flex-1 disabled:opacity-40"
                    style={{
                      background: `linear-gradient(to right, #f97316 0%, #f97316 ${frostPct}%, rgba(120,120,128,0.28) ${frostPct}%, rgba(120,120,128,0.28) 100%)`,
                    }}
                  />
                  <span className="text-xs font-mono tabular-nums text-neutral-600 dark:text-[#a1a1a6] w-11 text-right shrink-0">
                    {activeFrost} px
                  </span>
                </div>
              </div>

              {/* Row 3: Language */}
              <div className="flex items-center justify-between gap-3">
                <div className="flex flex-col min-w-0">
                  <span className="text-sm font-medium text-neutral-900 dark:text-[#ededed] leading-tight">
                    {t('settings.language')}
                  </span>
                  <span className="text-xs text-neutral-500 dark:text-[#a1a1a6] mt-0.5">{t('settings.languageDesc')}</span>
                </div>
                <select
                  value={settings.language || 'es'}
                  onChange={(e) => onUpdateSetting('language', e.target.value)}
                  className="h-8 px-3 rounded-lg text-xs font-medium bg-[#fafafa] dark:bg-[#111113] text-neutral-900 dark:text-[#ededed] border border-black/[0.09] dark:border-white/[0.10] outline-none focus:border-orange-500 cursor-pointer"
                >
                  <option value="es">Español (Spanish)</option>
                  <option value="en">English (Inglés)</option>
                </select>
              </div>

              <SettingSwitchRow
                title={t('settings.rightMonitor')}
                desc={t('settings.rightMonitorDesc')}
                checked={settings.showRightMonitor !== false}
                onChange={(v) => onUpdateSetting('showRightMonitor', v)}
              />

              <SettingSwitchRow
                title={t('settings.liveLogs')}
                desc={t('settings.liveLogsDesc')}
                checked={settings.showLiveLogs !== false}
                onChange={(v) => onUpdateSetting('showLiveLogs', v)}
              />

              <SettingSwitchRow
                title={t('settings.reduceMotion')}
                desc={t('settings.reduceMotionDesc')}
                checked={Boolean(settings.reduceMotion)}
                onChange={(v) => onUpdateSetting('reduceMotion', v)}
              />
            </section>

            {/* About TUPAQ & Releases Card */}
            <section className="dh-surface-card bg-white dark:bg-[#19191b] border border-black/[0.08] dark:border-white/[0.08] rounded-xl p-5 shadow-[0_1px_2px_rgba(0,0,0,0.04)] flex flex-col gap-4">
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="w-10 h-10 rounded-xl bg-orange-500/10 border border-orange-500/25 flex items-center justify-center shrink-0 overflow-hidden p-1">
                    <img src="./tupaq.png" alt="TUPAQ" className="w-full h-full object-contain" />
                  </div>
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-neutral-900 dark:text-[#ededed]">TUPAQ</span>
                      <span className="px-2 py-0.5 rounded-md text-[10.5px] font-mono bg-[#f4f4f5] dark:bg-[#232326] text-neutral-600 dark:text-[#a1a1a6] border border-black/[0.06] dark:border-white/[0.08]">
                        Desktop Hybrid
                      </span>
                    </div>
                    <p className="text-xs text-neutral-500 dark:text-[#a1a1a6] mt-0.5 font-mono">
                      v{version} · Electron 30 + Python USB Engine
                    </p>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={onCheckUpdates}
                  className="h-8 px-3 rounded-lg text-xs font-medium bg-white hover:bg-[#f4f4f5] dark:bg-[#232326] dark:hover:bg-[#2c2c30] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.09] inline-flex items-center gap-1.5 transition-colors cursor-pointer active:scale-[0.98]"
                >
                  <RefreshCw className="w-3.5 h-3.5 text-orange-500" />
                  <span>{t('settings.checkUpdates')}</span>
                </button>
              </div>

              {updates?.update_available && updates?.url && (
                <div className="rounded-lg bg-orange-500/10 border border-orange-500/25 px-3 py-2 flex items-center justify-between gap-2">
                  <span className="text-xs text-orange-800 dark:text-orange-200 font-medium">
                    Nueva versión disponible: {updates.latest}
                  </span>
                  <button
                    type="button"
                    onClick={() => window.electronAPI?.openExternalUrl?.(updates.url)}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-orange-700 dark:text-orange-300 hover:underline cursor-pointer"
                  >
                    <span>GitHub</span>
                    <ExternalLink className="w-3 h-3" />
                  </button>
                </div>
              )}

              <SettingSwitchRow
                title={t('settings.autoUpdates')}
                desc={t('settings.autoUpdatesDesc')}
                checked={settings.autoCheckUpdates !== false}
                onChange={(v) => onUpdateSetting('autoCheckUpdates', v)}
              />

              <div className="pt-2 border-t border-black/[0.06] dark:border-white/[0.06] flex justify-end">
                <button
                  type="button"
                  onClick={onResetDefaults}
                  className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg text-xs text-neutral-600 dark:text-[#a1a1a6] hover:text-neutral-900 dark:hover:text-[#ededed] hover:bg-black/[0.04] dark:hover:bg-white/[0.05] transition-colors cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>{t('settings.resetDefaults')}</span>
                </button>
              </div>
            </section>
          </div>

          {/* RIGHT COLUMN: Paths & Export + Metadata/FFmpeg + USB Sync */}
          <div className="lg:col-span-6 flex flex-col gap-5 min-w-0">
            {/* Paths & Export Card */}
            <section className="dh-surface-card bg-white dark:bg-[#19191b] border border-black/[0.08] dark:border-white/[0.08] rounded-xl p-5 shadow-[0_1px_2px_rgba(0,0,0,0.04)] flex flex-col gap-4">
              <span className="text-xs font-medium text-neutral-500 dark:text-[#85858b]">
                {t('settings.libraryCard')}
              </span>

              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <span className="text-sm font-medium text-neutral-900 dark:text-[#ededed] block leading-tight">
                      {t('settings.defaultFolder')}
                    </span>
                    <span className="text-xs text-neutral-500 dark:text-[#a1a1a6]">
                      {t('settings.defaultFolderDesc')}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={onPickLibraryFolder}
                    className="h-8 px-3 rounded-lg text-xs font-medium bg-white hover:bg-[#f4f4f5] dark:bg-[#232326] dark:hover:bg-[#2c2c30] text-neutral-800 dark:text-[#ededed] border border-black/[0.09] dark:border-white/[0.10] inline-flex items-center gap-1.5 cursor-pointer shrink-0 active:scale-[0.98]"
                  >
                    <FolderOpen className="w-3.5 h-3.5 text-orange-500" />
                    <span>{t('settings.change')}</span>
                  </button>
                </div>
                <div className="px-3 py-2 rounded-lg bg-[#fafafa] dark:bg-[#0f0f10] border border-black/[0.07] dark:border-white/[0.07] font-mono text-[11.5px] text-neutral-600 dark:text-[#a1a1a6] truncate select-text">
                  {settings.libraryPath || '~/Music'}
                </div>
              </div>

              <div className="flex items-center justify-between gap-3">
                <div className="flex flex-col min-w-0">
                  <span className="text-sm font-medium text-neutral-900 dark:text-[#ededed] leading-tight">
                    {t('settings.exportOrg')}
                  </span>
                  <span className="text-xs text-neutral-500 dark:text-[#a1a1a6] mt-0.5">{t('settings.exportOrgDesc')}</span>
                </div>
                <select
                  value={settings.exportStructure || 'flat'}
                  onChange={(e) => onUpdateSetting('exportStructure', e.target.value)}
                  className="h-8 px-3 rounded-lg text-xs font-medium bg-[#fafafa] dark:bg-[#111113] text-neutral-900 dark:text-[#ededed] border border-black/[0.09] dark:border-white/[0.10] outline-none focus:border-orange-500 cursor-pointer"
                >
                  <option value="flat">{t('settings.orgFlat')}</option>
                  <option value="artist_album">{t('settings.orgArtist')}</option>
                </select>
              </div>

              <SettingSwitchRow
                title={t('settings.incremental')}
                desc={t('settings.incrementalDesc')}
                checked={Boolean(settings.exportIncremental)}
                onChange={(v) => onUpdateSetting('exportIncremental', v)}
              />

              <SettingSwitchRow
                title={t('settings.embedArt')}
                desc={t('settings.embedArtDesc')}
                checked={Boolean(settings.embedArtwork)}
                onChange={(v) => onUpdateSetting('embedArtwork', v)}
              />
            </section>

            {/* Metadata & FFmpeg Transcoding Card */}
            <section className="dh-surface-card bg-white dark:bg-[#19191b] border border-black/[0.08] dark:border-white/[0.08] rounded-xl p-5 shadow-[0_1px_2px_rgba(0,0,0,0.04)] flex flex-col gap-4">
              <span className="text-xs font-medium text-neutral-500 dark:text-[#85858b]">
                {t('settings.audioCard')}
              </span>

              <SettingSwitchRow
                title={t('settings.importArt')}
                desc={t('settings.importArtDesc')}
                checked={settings.importArtwork !== false}
                onChange={(v) => onUpdateSetting('importArtwork', v)}
              />

              <SettingSwitchRow
                title={t('settings.importLyrics')}
                desc={t('settings.importLyricsDesc')}
                checked={settings.importLyrics !== false}
                onChange={(v) => onUpdateSetting('importLyrics', v)}
              />

              <SettingSwitchRow
                title={t('settings.convertFlac')}
                desc={t('settings.convertFlacDesc')}
                checked={Boolean(settings.convertAudio)}
                onChange={(v) => onUpdateSetting('convertAudio', v)}
              />

              <div className="flex items-center justify-between gap-3">
                <span className="text-sm font-medium text-neutral-900 dark:text-[#ededed]">
                  {t('settings.convertCodec')}
                </span>
                <select
                  value={settings.convertCodec || 'alac'}
                  onChange={(e) => onUpdateSetting('convertCodec', e.target.value)}
                  className="h-8 px-3 rounded-lg text-xs font-medium bg-[#fafafa] dark:bg-[#111113] text-neutral-900 dark:text-[#ededed] border border-black/[0.09] dark:border-white/[0.10] outline-none focus:border-orange-500 cursor-pointer"
                >
                  <option value="alac">ALAC · Lossless (M4A)</option>
                  <option value="aac">AAC · 256 kbps (M4A)</option>
                </select>
              </div>

              <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-[#fafafa] dark:bg-[#0f0f10] border border-black/[0.07] dark:border-white/[0.07]">
                <span className="font-mono text-[11px] text-neutral-600 dark:text-[#a1a1a6] truncate">
                  {settings.ffmpegPath || ffmpegDetected || 'FFmpeg auto-detect'}
                </span>
                <button
                  type="button"
                  onClick={onPickFfmpeg}
                  className="text-xs font-medium text-orange-600 dark:text-orange-400 hover:underline cursor-pointer shrink-0"
                >
                  {t('settings.change')}
                </button>
              </div>
            </section>

            {/* USB Detection & Sync Card */}
            <section className="dh-surface-card bg-white dark:bg-[#19191b] border border-black/[0.08] dark:border-white/[0.08] rounded-xl p-5 shadow-[0_1px_2px_rgba(0,0,0,0.04)] flex flex-col gap-4">
              <span className="text-xs font-medium text-neutral-500 dark:text-[#85858b]">{t('settings.syncCard')}</span>

              <SettingSwitchRow
                title={t('settings.autoRead')}
                desc={t('settings.autoReadDesc')}
                checked={settings.autoRead !== false}
                onChange={(v) => onUpdateSetting('autoRead', v)}
              />

              <SettingSwitchRow
                title={t('settings.autoImport')}
                desc={t('settings.autoImportDesc')}
                checked={Boolean(settings.autoImport)}
                onChange={(v) => onUpdateSetting('autoImport', v)}
              />

              <SettingSwitchRow
                title={t('settings.refreshAfter')}
                desc={t('settings.refreshAfterDesc')}
                checked={settings.refreshAfterTransfer !== false}
                onChange={(v) => onUpdateSetting('refreshAfterTransfer', v)}
              />
            </section>
          </div>
        </div>
      </div>
    </div>
  );
}
