import React, { useMemo, useState } from 'react';
import {
  Search,
  RefreshCw,
  Plus,
  Download,
  Smartphone,
  Info,
  Trash2,
  Music2,
  Play,
  Square,
  Disc3,
  User,
} from 'lucide-react';
import { CleanCheckbox, FormatBadge, GlassModal, SegmentedTabs } from './Primitives';
import { artworkUrl } from '../utils/bridgeClient';
import { cn, formatBytes, formatDuration } from '../utils/format';

export function LibraryPage({
  tracks = [],
  playlists = [],
  duplicateIds = [],
  device,
  apps = [],
  player,
  artworkRev = 0,
  bridgeCfg,
  onRefresh,
  onGoImport,
  onExportPc,
  onExportApp,
  onDeleteTracks,
  onInspectTrack,
  onTogglePreview,
  t,
}) {
  const [viewMode, setViewMode] = useState('songs'); // 'songs' | 'albums' | 'artists'
  const [query, setQuery] = useState('');
  const [formatFilter, setFormatFilter] = useState('ALL');
  const [playlistFilter, setPlaylistFilter] = useState('ALL');
  const [selectedIds, setSelectedIds] = useState(() => new Set());
  const [appModalOpen, setAppModalOpen] = useState(false);
  const [targetBundle, setTargetBundle] = useState('');
  const [targetSubfolder, setTargetSubfolder] = useState('');
  const [targetPolicy, setTargetPolicy] = useState('skip');

  const dupSet = useMemo(() => new Set(duplicateIds), [duplicateIds]);

  const formats = useMemo(() => {
    const s = new Set();
    for (const tr of tracks) {
      if (tr.format_label) s.add(tr.format_label);
    }
    return Array.from(s).sort();
  }, [tracks]);

  const filteredTracks = useMemo(() => {
    const q = query.trim().toLowerCase();
    let plIds = null;
    if (playlistFilter === 'DUPLICATES') {
      plIds = dupSet;
    } else if (playlistFilter !== 'ALL') {
      const pl = playlists.find((p) => String(p.id) === playlistFilter);
      if (pl) plIds = new Set((pl.track_ids || []).map(String));
    }

    return tracks.filter((tr) => {
      if (plIds && !plIds.has(String(tr.id))) return false;
      if (formatFilter !== 'ALL' && tr.format_label !== formatFilter) return false;
      if (!q) return true;
      return (
        tr.title.toLowerCase().includes(q) ||
        tr.artist.toLowerCase().includes(q) ||
        tr.album.toLowerCase().includes(q)
      );
    });
  }, [tracks, query, formatFilter, playlistFilter, playlists, dupSet]);

  const groupedCollections = useMemo(() => {
    if (viewMode === 'songs') return [];
    const map = new Map();
    for (const tr of filteredTracks) {
      const key = viewMode === 'albums' ? `${tr.album}__${tr.artist}` : tr.artist;
      if (!map.has(key)) {
        map.set(key, {
          key,
          title: viewMode === 'albums' ? tr.album : tr.artist,
          subtitle: viewMode === 'albums' ? tr.artist : '',
          tracks: [],
          sampleTrack: tr,
        });
      }
      map.get(key).tracks.push(tr);
    }
    return Array.from(map.values());
  }, [filteredTracks, viewMode]);

  const visibleIds = useMemo(() => filteredTracks.map((tr) => String(tr.id)), [filteredTracks]);
  const selectedVisibleCount = useMemo(
    () => visibleIds.filter((id) => selectedIds.has(id)).length,
    [visibleIds, selectedIds]
  );
  const allVisibleSelected = visibleIds.length > 0 && selectedVisibleCount === visibleIds.length;
  const someVisibleSelected = selectedVisibleCount > 0 && !allVisibleSelected;

  const activeSelection = useMemo(
    () => tracks.filter((tr) => selectedIds.has(String(tr.id))),
    [tracks, selectedIds]
  );

  const selectedBytes = useMemo(
    () => activeSelection.reduce((acc, tr) => acc + (Number(tr.size) || 0), 0),
    [activeSelection]
  );

  const totalBytes = useMemo(
    () => tracks.reduce((acc, tr) => acc + (Number(tr.size) || 0), 0),
    [tracks]
  );

  const toggleTrack = (id) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleAllVisible = () => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (allVisibleSelected) {
        for (const id of visibleIds) next.delete(id);
      } else {
        for (const id of visibleIds) next.add(id);
      }
      return next;
    });
  };

  return (
    <div className="flex-1 flex flex-col min-h-0 overflow-hidden px-5 pt-5 pb-3 select-none">
      {/* Header Row */}
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4 shrink-0">
        <div className="min-w-0">
          <div className="flex items-center gap-2.5 flex-wrap">
            <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-[#ededed] leading-tight">
              {t('library.title')}
            </h1>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-md text-xs font-mono bg-white dark:bg-[#19191b] text-neutral-600 dark:text-[#a1a1a6] border border-black/[0.08] dark:border-white/[0.08]">
              <span className={cn('w-1.5 h-1.5 rounded-full', device?.connected ? 'bg-emerald-500' : 'bg-neutral-400')} />
              <span>{device?.connected ? device?.name || 'iPhone' : t('monitor.disconnected')}</span>
              <span className="opacity-60">·</span>
              <span>{tracks.length} tracks</span>
            </span>
          </div>
          <p className="text-xs text-neutral-500 dark:text-[#a1a1a6] mt-1">{t('library.subtitle')}</p>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            onClick={onRefresh}
            disabled={device?.libraryLoading}
            className="h-8 px-3 rounded-lg text-xs font-medium bg-white hover:bg-[#f4f4f5] dark:bg-[#19191b] dark:hover:bg-[#232325] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 transition-colors cursor-pointer active:scale-[0.98] disabled:opacity-50"
          >
            <RefreshCw className={cn('w-3.5 h-3.5', device?.libraryLoading && 'animate-spin text-emerald-500')} />
            <span>{t('library.refresh')}</span>
          </button>

          <button
            type="button"
            disabled={activeSelection.length === 0}
            onClick={() => onExportPc(Array.from(selectedIds))}
            className="h-8 px-3 rounded-lg text-xs font-medium bg-white hover:bg-[#f4f4f5] dark:bg-[#19191b] dark:hover:bg-[#232325] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 transition-colors cursor-pointer active:scale-[0.98] disabled:opacity-45 disabled:cursor-not-allowed"
          >
            <Download className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
            <span>{t('library.exportPc')}</span>
          </button>

          <button
            type="button"
            disabled={activeSelection.length === 0}
            onClick={() => {
              setTargetBundle(apps[0]?.bundle_id || '');
              setAppModalOpen(true);
            }}
            className="h-8 px-3 rounded-lg text-xs font-medium bg-white hover:bg-[#f4f4f5] dark:bg-[#19191b] dark:hover:bg-[#232325] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 transition-colors cursor-pointer active:scale-[0.98] disabled:opacity-45 disabled:cursor-not-allowed"
          >
            <Smartphone className="w-3.5 h-3.5 text-sky-500" />
            <span>{t('library.sendToApp')}</span>
          </button>

          <button
            type="button"
            disabled={activeSelection.length !== 1}
            onClick={() => activeSelection[0] && onInspectTrack('library', activeSelection[0].id)}
            className="h-8 px-3 rounded-lg text-xs font-medium bg-white hover:bg-[#f4f4f5] dark:bg-[#19191b] dark:hover:bg-[#232325] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 transition-colors cursor-pointer active:scale-[0.98] disabled:opacity-45 disabled:cursor-not-allowed"
          >
            <Info className="w-3.5 h-3.5" />
            <span>{t('library.details')}</span>
          </button>

          <button
            type="button"
            onClick={onGoImport}
            className="h-8 px-3.5 rounded-lg text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 dark:bg-emerald-500 dark:hover:bg-emerald-400 text-white dark:text-[#06150e] inline-flex items-center gap-1.5 shadow-[0_1px_2px_rgba(16,185,129,0.25)] transition-colors cursor-pointer active:scale-[0.98]"
          >
            <Plus className="w-3.5 h-3.5 stroke-[2.2]" />
            <span>{t('library.addSongs')}</span>
          </button>
        </div>
      </div>

      {/* Filter & View Bar */}
      <div className="flex flex-wrap items-center gap-2.5 mb-3 shrink-0">
        <SegmentedTabs
          layoutId="library-view-tabs"
          value={viewMode}
          onChange={setViewMode}
          options={[
            { value: 'songs', label: t('library.songs') },
            { value: 'albums', label: t('library.albums') },
            { value: 'artists', label: t('library.artists') },
          ]}
        />

        <div className="relative flex-1 min-w-[210px]">
          <Search className="w-3.5 h-3.5 text-neutral-400 dark:text-[#73737a] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t('library.searchPlaceholder')}
            className="w-full h-8 pl-8 pr-3 rounded-lg text-xs bg-white dark:bg-[#19191b] text-neutral-900 dark:text-[#ededed] placeholder:text-neutral-400 dark:placeholder:text-[#73737a] border border-black/[0.08] dark:border-white/[0.08] outline-none focus:border-emerald-500 transition-colors"
          />
        </div>

        <select
          value={formatFilter}
          onChange={(e) => setFormatFilter(e.target.value)}
          className="h-8 px-2.5 rounded-lg text-xs bg-white dark:bg-[#19191b] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] outline-none focus:border-emerald-500 cursor-pointer"
        >
          <option value="ALL">{t('library.allFormats')}</option>
          {formats.map((f) => (
            <option key={f} value={f}>
              {f}
            </option>
          ))}
        </select>

        <select
          value={playlistFilter}
          onChange={(e) => setPlaylistFilter(e.target.value)}
          className="h-8 px-2.5 rounded-lg text-xs bg-white dark:bg-[#19191b] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] outline-none focus:border-emerald-500 cursor-pointer"
        >
          <option value="ALL">{t('library.allPlaylists')}</option>
          {dupSet.size > 0 && (
            <option value="DUPLICATES">
              {t('library.duplicatesFilter')} ({dupSet.size})
            </option>
          )}
          {playlists.map((pl) => (
            <option key={pl.id} value={String(pl.id)}>
              ♫ {pl.name} ({pl.track_ids?.length || 0})
            </option>
          ))}
        </select>
      </div>

      {/* Main Content Surface: DriverHub Card-Row Explorer */}
      <div className="flex-1 min-h-0 dh-surface-card bg-white/60 dark:bg-[#141416]/70 border border-black/[0.08] dark:border-white/[0.08] rounded-2xl p-2.5 flex flex-col overflow-hidden">
        {filteredTracks.length === 0 ? (
          <div className="flex-1 flex flex-col items-center justify-center text-center p-8">
            <div className="w-12 h-12 rounded-2xl bg-emerald-500/10 border border-emerald-500/25 flex items-center justify-center text-emerald-600 dark:text-emerald-400 mb-3">
              <Music2 className="w-6 h-6" />
            </div>
            <h3 className="text-sm font-semibold text-neutral-900 dark:text-[#ededed]">{t('library.emptyTitle')}</h3>
            <p className="text-xs text-neutral-500 dark:text-[#a1a1a6] mt-1 max-w-sm">{t('library.emptyDesc')}</p>
          </div>
        ) : viewMode === 'songs' ? (
          <div className="flex-1 overflow-y-auto pr-1 flex flex-col gap-1.5">
            {filteredTracks.map((tr) => {
              const id = String(tr.id);
              const checked = selectedIds.has(id);
              const isPlaying = player?.playing && player?.trackId === id;
              const isDup = dupSet.has(id);
              const imgSrc = tr.artwork_ready ? artworkUrl(bridgeCfg, 'library', id, artworkRev) : '';

              return (
                <div
                  key={id}
                  onClick={() => toggleTrack(id)}
                  onDoubleClick={() => onInspectTrack('library', id)}
                  className={cn(
                    'group flex items-center justify-between gap-3 px-3 py-2 rounded-xl border transition-colors cursor-pointer',
                    checked
                      ? 'bg-emerald-500/[0.08] dark:bg-emerald-500/[0.11] border-emerald-600/35 dark:border-emerald-500/35'
                      : 'bg-white dark:bg-[#19191b] border-black/[0.07] dark:border-white/[0.07] hover:border-black/[0.14] dark:hover:border-white/[0.14]'
                  )}
                >
                  <div className="flex items-center gap-3 min-w-0 flex-1">
                    <CleanCheckbox checked={checked} onChange={() => toggleTrack(id)} />

                    {/* Squircle Artwork / Coloured Badge */}
                    <div className="relative w-9 h-9 rounded-lg overflow-hidden bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center shrink-0">
                      {imgSrc ? (
                        <img src={imgSrc} alt="" className="w-full h-full object-cover" loading="lazy" />
                      ) : (
                        <Music2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                      )}
                      {tr.usb_exists && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onTogglePreview('library', id);
                          }}
                          title="Preview audio"
                          className={cn(
                            'absolute inset-0 bg-black/55 flex items-center justify-center text-white transition-opacity cursor-pointer',
                            isPlaying ? 'opacity-100' : 'opacity-0 group-hover:opacity-100'
                          )}
                        >
                          {isPlaying ? <Square className="w-3.5 h-3.5 fill-current" /> : <Play className="w-3.5 h-3.5 fill-current" />}
                        </button>
                      )}
                    </div>

                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="text-[13px] font-medium text-neutral-900 dark:text-[#ededed] truncate">
                          {tr.title}
                        </span>
                        {isDup && (
                          <span className="px-1.5 py-0.2 rounded text-[10px] font-medium bg-amber-500/12 text-amber-700 dark:text-amber-300 border border-amber-500/25 shrink-0">
                            Dup
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-neutral-500 dark:text-[#a1a1a6] truncate">
                        {tr.artist} <span className="opacity-50">·</span> {tr.album}
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-3 shrink-0">
                    <FormatBadge label={tr.format_label} />
                    <span className="w-12 text-right font-mono text-xs tabular-nums text-neutral-500 dark:text-[#a1a1a6]">
                      {formatDuration(tr.duration)}
                    </span>
                    <span className="w-16 text-right font-mono text-xs tabular-nums text-neutral-500 dark:text-[#85858b] hidden sm:inline-block">
                      {formatBytes(tr.size)}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="flex-1 overflow-y-auto p-1 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3 items-start">
            {groupedCollections.map((col) => {
              const sample = col.sampleTrack;
              const imgSrc = sample?.artwork_ready ? artworkUrl(bridgeCfg, 'library', sample.id, artworkRev) : '';
              const colIds = col.tracks.map((x) => String(x.id));
              const allInCol = colIds.every((id) => selectedIds.has(id));

              return (
                <button
                  key={col.key}
                  type="button"
                  onClick={() => {
                    setSelectedIds((prev) => {
                      const next = new Set(prev);
                      if (allInCol) colIds.forEach((id) => next.delete(id));
                      else colIds.forEach((id) => next.add(id));
                      return next;
                    });
                  }}
                  className={cn(
                    'text-left rounded-xl p-3 border transition-all cursor-pointer flex flex-col gap-2.5',
                    allInCol
                      ? 'bg-emerald-500/10 border-emerald-500/40'
                      : 'bg-white dark:bg-[#19191b] border-black/[0.07] dark:border-white/[0.08] hover:border-emerald-500/35'
                  )}
                >
                  <div className="w-full aspect-square rounded-lg overflow-hidden bg-emerald-500/10 border border-black/[0.05] dark:border-white/[0.06] flex items-center justify-center">
                    {imgSrc ? (
                      <img src={imgSrc} alt="" className="w-full h-full object-cover" loading="lazy" />
                    ) : viewMode === 'albums' ? (
                      <Disc3 className="w-9 h-9 text-emerald-600 dark:text-emerald-400 opacity-75" />
                    ) : (
                      <User className="w-9 h-9 text-emerald-600 dark:text-emerald-400 opacity-75" />
                    )}
                  </div>
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-neutral-900 dark:text-[#ededed] truncate">{col.title}</div>
                    <div className="text-[11px] text-neutral-500 dark:text-[#a1a1a6] truncate">
                      {col.subtitle ? `${col.subtitle} · ` : ''}
                      {col.tracks.length} tracks
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        )}

        {/* Footer Bar inside Library Card */}
        <div className="mt-2 pt-2 border-t border-black/[0.06] dark:border-white/[0.07] px-2 flex flex-wrap items-center justify-between gap-2 shrink-0">
          <div className="text-xs text-neutral-500 dark:text-[#a1a1a6] font-mono tabular-nums">
            {filteredTracks.length} / {tracks.length} · {activeSelection.length} sel ({formatBytes(selectedBytes)}) · Total {formatBytes(totalBytes)}
          </div>

          <div className="flex items-center gap-3">
            {activeSelection.length > 0 && (
              <button
                type="button"
                onClick={() => onDeleteTracks(Array.from(selectedIds))}
                className="h-7 px-2.5 rounded-lg text-xs font-medium bg-rose-500/10 hover:bg-rose-500/20 text-rose-600 dark:text-rose-400 border border-rose-500/25 inline-flex items-center gap-1.5 transition-colors cursor-pointer"
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>{t('library.delete')} ({activeSelection.length})</span>
              </button>
            )}
            <CleanCheckbox
              checked={allVisibleSelected}
              indeterminate={someVisibleSelected}
              onChange={toggleAllVisible}
              label={t('library.selectAll')}
            />
          </div>
        </div>
      </div>

      {/* Send to iOS App Modal */}
      <GlassModal
        isOpen={appModalOpen}
        onClose={() => setAppModalOpen(false)}
        title={t('library.sendToApp')}
        subtitle={`${activeSelection.length} tracks (${formatBytes(selectedBytes)}) → iOS File Sharing /Documents`}
        footer={
          <>
            <button
              type="button"
              onClick={() => setAppModalOpen(false)}
              className="h-8 px-3 rounded-lg text-xs bg-white dark:bg-[#232326] text-neutral-700 dark:text-[#d4d4d8] border border-black/[0.08] dark:border-white/[0.08] cursor-pointer"
            >
              Cancelar
            </button>
            <button
              type="button"
              disabled={!targetBundle}
              onClick={() => {
                onExportApp({
                  trackIds: Array.from(selectedIds),
                  bundleId: targetBundle,
                  subfolder: targetSubfolder,
                  conflictPolicy: targetPolicy,
                });
                setAppModalOpen(false);
              }}
              className="h-8 px-3.5 rounded-lg text-xs font-semibold bg-emerald-600 dark:bg-emerald-500 text-white dark:text-[#06150e] cursor-pointer disabled:opacity-45"
            >
              Copiar al iPhone
            </button>
          </>
        }
      >
        <div className="flex flex-col gap-3.5 text-xs">
          <div className="flex flex-col gap-1">
            <label className="font-medium text-neutral-700 dark:text-[#d4d4d8]">App iOS de destino</label>
            <select
              value={targetBundle}
              onChange={(e) => setTargetBundle(e.target.value)}
              className="h-9 px-3 rounded-lg bg-[#fafafa] dark:bg-[#111113] text-neutral-900 dark:text-[#ededed] border border-black/[0.09] dark:border-white/[0.10]"
            >
              {apps.length === 0 && <option value="">Abre Archivos de apps para listar apps compatibles</option>}
              {apps.map((a) => (
                <option key={a.bundle_id} value={a.bundle_id}>
                  {a.name} ({a.bundle_id})
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1">
            <label className="font-medium text-neutral-700 dark:text-[#d4d4d8]">Subcarpeta en Documentos (opcional)</label>
            <input
              value={targetSubfolder}
              onChange={(e) => setTargetSubfolder(e.target.value)}
              placeholder="Ej.: Música Lossless"
              className="h-9 px-3 rounded-lg bg-[#fafafa] dark:bg-[#111113] text-neutral-900 dark:text-[#ededed] border border-black/[0.09] dark:border-white/[0.10] outline-none focus:border-emerald-500"
            />
          </div>

          <div className="flex flex-col gap-1">
            <label className="font-medium text-neutral-700 dark:text-[#d4d4d8]">Si el archivo ya existe</label>
            <select
              value={targetPolicy}
              onChange={(e) => setTargetPolicy(e.target.value)}
              className="h-9 px-3 rounded-lg bg-[#fafafa] dark:bg-[#111113] text-neutral-900 dark:text-[#ededed] border border-black/[0.09] dark:border-white/[0.10]"
            >
              <option value="skip">Omitir</option>
              <option value="rename">Renombrar</option>
              <option value="replace">Reemplazar</option>
            </select>
          </div>
        </div>
      </GlassModal>
    </div>
  );
}
