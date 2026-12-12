import React, { useMemo, useState } from 'react';
import {
  Upload,
  FileAudio,
  FolderOpen,
  Tag,
  Trash2,
  X,
  FileSpreadsheet,
  History,
  CheckCircle2,
  Loader2,
  Play,
  Square,
  Music2,
  Image as ImageIcon,
} from 'lucide-react';
import { FormatBadge, GlassModal } from './Primitives';
import { artworkUrl } from '../utils/bridgeClient';
import { cn, formatBytes, formatDuration } from '../utils/format';

export function ImportPage({
  queue,
  transfer,
  device,
  history = [],
  player,
  artworkRev = 0,
  bridgeCfg,
  onPickFiles,
  onPickFolder,
  onDropPaths,
  onEditTrack,
  onRemoveTracks,
  onExportCsv,
  onStartImport,
  onTogglePreview,
  t,
}) {
  const tracks = queue?.tracks || [];
  const [selectedId, setSelectedId] = useState('');
  const [dragging, setDragging] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [editDraft, setEditDraft] = useState({
    id: '',
    title: '',
    artist: '',
    album: '',
    album_artist: '',
    genre: '',
    year: '',
    track_number: '',
    custom_artwork_path: '',
  });

  const totalBytes = useMemo(
    () => tracks.reduce((acc, tr) => acc + (Number(tr.size) || 0), 0),
    [tracks]
  );

  const openEditor = (tr) => {
    setEditDraft({
      id: tr.id,
      title: tr.title || '',
      artist: tr.artist || '',
      album: tr.album || '',
      album_artist: tr.album_artist || tr.artist || '',
      genre: tr.genre || '',
      year: tr.year || '',
      track_number: tr.track_number || '',
      custom_artwork_path: '',
    });
    setEditOpen(true);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    const files = Array.from(e.dataTransfer?.files || []);
    const paths = files
      .map((f) => window.electronAPI?.getDroppedFilePath?.(f) || f.path || '')
      .filter(Boolean);
    if (paths.length) onDropPaths(paths);
  };

  const activePhase = transfer?.active && transfer?.mode === 'import' ? transfer.phase : -1;

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      className="flex-1 flex flex-col min-h-0 overflow-hidden px-5 pt-5 pb-3 select-none"
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-3 mb-4 shrink-0">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-[#ededed] leading-tight">
            {t('import.title')}
          </h1>
          <p className="text-xs text-neutral-500 dark:text-[#a1a1a6] mt-1">{t('import.subtitle')}</p>
        </div>

        <button
          type="button"
          onClick={() => setHistoryOpen(true)}
          className="h-8 px-3 rounded-lg text-xs font-medium bg-white hover:bg-[#f4f4f5] dark:bg-[#19191b] dark:hover:bg-[#232325] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 transition-colors cursor-pointer active:scale-[0.98]"
        >
          <History className="w-3.5 h-3.5 text-emerald-500" />
          <span>{t('import.history')}</span>
        </button>
      </div>

      {/* Top Row: Drag & Drop Stage + Supported Formats Card */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 mb-4 shrink-0">
        <div
          className={cn(
            'lg:col-span-8 dh-surface-card rounded-2xl p-5 border border-dashed flex flex-col items-center justify-center text-center transition-colors',
            dragging
              ? 'bg-emerald-500/10 border-emerald-500'
              : 'bg-white dark:bg-[#19191b] border-black/[0.14] dark:border-white/[0.14]'
          )}
        >
          <div className="w-10 h-10 rounded-xl bg-emerald-500/12 border border-emerald-500/25 flex items-center justify-center text-emerald-600 dark:text-emerald-400 mb-2.5">
            <Upload className="w-5 h-5" />
          </div>
          <h3 className="text-sm font-semibold text-neutral-900 dark:text-[#ededed]">{t('import.dropTitle')}</h3>
          <p className="text-xs text-neutral-500 dark:text-[#a1a1a6] mt-1 max-w-md">{t('import.dropDesc')}</p>
          <div className="flex items-center gap-2.5 mt-3.5">
            <button
              type="button"
              onClick={onPickFiles}
              className="h-8 px-3.5 rounded-lg text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 dark:bg-emerald-500 dark:hover:bg-emerald-400 text-white dark:text-[#06150e] inline-flex items-center gap-1.5 transition-colors cursor-pointer active:scale-[0.98]"
            >
              <FileAudio className="w-3.5 h-3.5" />
              <span>{t('import.pickFiles')}</span>
            </button>
            <button
              type="button"
              onClick={onPickFolder}
              className="h-8 px-3.5 rounded-lg text-xs font-medium bg-white hover:bg-[#f4f4f5] dark:bg-[#232326] dark:hover:bg-[#2b2b30] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.09] inline-flex items-center gap-1.5 transition-colors cursor-pointer active:scale-[0.98]"
            >
              <FolderOpen className="w-3.5 h-3.5 text-emerald-500" />
              <span>{t('import.pickFolder')}</span>
            </button>
          </div>
        </div>

        <div className="lg:col-span-4 dh-surface-card bg-white dark:bg-[#19191b] border border-black/[0.08] dark:border-white/[0.08] rounded-2xl p-4 flex flex-col justify-between">
          <div>
            <span className="text-xs font-semibold text-neutral-900 dark:text-[#ededed] block mb-2.5">
              {t('import.formatsTitle')}
            </span>
            <div className="grid grid-cols-3 gap-1.5">
              {['M4A', 'ALAC', 'AAC', 'MP3', 'WAV', 'AIFF'].map((code) => (
                <span
                  key={code}
                  className="py-1 rounded-lg text-center font-mono text-[11px] font-semibold bg-[#f4f4f5] dark:bg-[#111113] text-neutral-700 dark:text-emerald-300 border border-black/[0.06] dark:border-white/[0.07]"
                >
                  {code}
                </span>
              ))}
            </div>
          </div>
          <p className="text-[11px] text-neutral-500 dark:text-[#a1a1a6] leading-snug mt-3">
            {t('import.formatsNote')}
          </p>
        </div>
      </div>

      {/* Bottom Row: Import Queue Card + Sync Action Card */}
      <div className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 gap-4 overflow-hidden">
        <div className="lg:col-span-8 min-h-0 dh-surface-card bg-white/65 dark:bg-[#141416]/75 border border-black/[0.08] dark:border-white/[0.08] rounded-2xl p-3 flex flex-col overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 mb-2 border-b border-black/[0.06] dark:border-white/[0.07] shrink-0">
            <div className="flex items-center gap-2">
              <h3 className="text-xs font-semibold text-neutral-900 dark:text-[#ededed]">{t('import.queueTitle')}</h3>
              <span className="px-2 py-0.5 rounded-md text-[11px] font-mono bg-[#f4f4f5] dark:bg-[#232326] text-neutral-600 dark:text-[#a1a1a6]">
                {tracks.length}
              </span>
              {queue?.preparing && (
                <span className="inline-flex items-center gap-1 text-[11px] text-emerald-600 dark:text-emerald-400">
                  <Loader2 className="w-3 h-3 animate-spin" />
                  <span>
                    {queue.progress?.done || 0}/{queue.progress?.total || 0}
                  </span>
                </span>
              )}
            </div>

            <div className="flex items-center gap-1.5 flex-wrap">
              <button
                type="button"
                disabled={!selectedId}
                onClick={() => {
                  const tr = tracks.find((x) => x.id === selectedId);
                  if (tr) openEditor(tr);
                }}
                className="h-7 px-2.5 rounded-lg text-xs bg-white dark:bg-[#19191b] text-neutral-700 dark:text-[#d4d4d8] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1 cursor-pointer disabled:opacity-45"
              >
                <Tag className="w-3 h-3 text-emerald-500" />
                <span>Editar</span>
              </button>
              <button
                type="button"
                disabled={tracks.length === 0}
                onClick={() => onRemoveTracks(null, true)}
                className="h-7 px-2.5 rounded-lg text-xs bg-white dark:bg-[#19191b] text-neutral-700 dark:text-[#d4d4d8] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1 cursor-pointer disabled:opacity-45"
              >
                <X className="w-3 h-3" />
                <span>{t('import.removeDups')}</span>
              </button>
              <button
                type="button"
                disabled={tracks.length === 0}
                onClick={() => onRemoveTracks(null, false)}
                className="h-7 px-2.5 rounded-lg text-xs bg-white dark:bg-[#19191b] text-neutral-700 dark:text-[#d4d4d8] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1 cursor-pointer disabled:opacity-45"
              >
                <Trash2 className="w-3 h-3 text-rose-500" />
                <span>{t('import.clearQueue')}</span>
              </button>
              <button
                type="button"
                disabled={tracks.length === 0}
                onClick={onExportCsv}
                className="h-7 px-2.5 rounded-lg text-xs bg-white dark:bg-[#19191b] text-neutral-700 dark:text-[#d4d4d8] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1 cursor-pointer disabled:opacity-45"
              >
                <FileSpreadsheet className="w-3 h-3" />
                <span>{t('import.exportCsv')}</span>
              </button>
            </div>
          </div>

          <div className="flex-1 overflow-y-auto pr-1 flex flex-col gap-1.5">
            {tracks.length === 0 ? (
              <div className="flex-1 flex items-center justify-center text-xs text-neutral-500 dark:text-[#85858b]">
                La cola de importación está vacía.
              </div>
            ) : (
              tracks.map((tr) => {
                const selected = selectedId === tr.id;
                const isPlaying = player?.playing && player?.trackId === tr.id;
                const imgSrc = tr.has_artwork ? artworkUrl(bridgeCfg, 'queue', tr.id, artworkRev) : '';

                return (
                  <div
                    key={tr.id}
                    onClick={() => setSelectedId(tr.id)}
                    onDoubleClick={() => openEditor(tr)}
                    className={cn(
                      'group flex items-center justify-between gap-3 px-3 py-2 rounded-xl border transition-colors cursor-pointer',
                      selected
                        ? 'bg-emerald-500/[0.09] border-emerald-500/40'
                        : 'bg-white dark:bg-[#19191b] border-black/[0.07] dark:border-white/[0.07] hover:border-black/[0.14] dark:hover:border-white/[0.14]'
                    )}
                  >
                    <div className="flex items-center gap-3 min-w-0 flex-1">
                      <div className="relative w-9 h-9 rounded-lg overflow-hidden bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center shrink-0">
                        {imgSrc ? (
                          <img src={imgSrc} alt="" className="w-full h-full object-cover" />
                        ) : (
                          <Music2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                        )}
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onTogglePreview('queue', tr.id);
                          }}
                          className={cn(
                            'absolute inset-0 bg-black/55 flex items-center justify-center text-white transition-opacity cursor-pointer',
                            isPlaying ? 'opacity-100' : 'opacity-0 group-hover:opacity-100'
                          )}
                        >
                          {isPlaying ? <Square className="w-3.5 h-3.5 fill-current" /> : <Play className="w-3.5 h-3.5 fill-current" />}
                        </button>
                      </div>

                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <span className="text-[13px] font-medium text-neutral-900 dark:text-[#ededed] truncate">
                            {tr.title}
                          </span>
                          {tr.in_phone && (
                            <span className="px-1.5 py-0.2 rounded text-[10px] font-medium bg-amber-500/12 text-amber-700 dark:text-amber-300 border border-amber-500/25 shrink-0">
                              En iPhone
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-neutral-500 dark:text-[#a1a1a6] truncate">
                          {tr.artist || 'Sin artista'} · {tr.album || 'Sin álbum'}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-2.5 shrink-0">
                      <FormatBadge label={tr.format_label} />
                      <span className="font-mono text-xs tabular-nums text-neutral-500 dark:text-[#a1a1a6] w-11 text-right">
                        {formatDuration(tr.duration)}
                      </span>
                      <span className="font-mono text-xs tabular-nums text-neutral-500 dark:text-[#85858b] w-16 text-right hidden sm:inline-block">
                        {formatBytes(tr.size)}
                      </span>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onRemoveTracks([tr.id], false);
                        }}
                        className="w-6 h-6 rounded-md flex items-center justify-center text-neutral-400 hover:text-rose-500 hover:bg-rose-500/10 transition-colors cursor-pointer"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* Right Sync Pipeline Card */}
        <div className="lg:col-span-4 dh-surface-card bg-white dark:bg-[#19191b] border border-black/[0.08] dark:border-white/[0.08] rounded-2xl p-4 flex flex-col justify-between">
          <div className="flex flex-col gap-3">
            <div>
              <h3 className="text-sm font-semibold text-neutral-900 dark:text-[#ededed]">{t('import.syncTitle')}</h3>
              <p className="text-xs font-mono text-neutral-500 dark:text-[#a1a1a6] mt-0.5">
                {tracks.length} tracks · {formatBytes(totalBytes)}
              </p>
            </div>

            <button
              type="button"
              disabled={!device?.connected || tracks.length === 0 || transfer?.active}
              onClick={onStartImport}
              className="w-full h-9 px-4 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 dark:bg-emerald-500 dark:hover:bg-emerald-400 text-white dark:text-[#06150e] inline-flex items-center justify-center gap-2 shadow-[0_2px_8px_rgba(16,185,129,0.28)] transition-colors cursor-pointer active:scale-[0.98] disabled:opacity-45 disabled:cursor-not-allowed"
            >
              {transfer?.active && transfer?.mode === 'import' ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Upload className="w-4 h-4" />
              )}
              <span>{t('import.sendCta')}</span>
            </button>

            <div className="mt-1 flex flex-col gap-2 pt-2 border-t border-black/[0.06] dark:border-white/[0.07]">
              {[
                [0, t('import.stagePrep')],
                [1, t('import.stageTransfer')],
                [2, t('import.stageVerify')],
              ].map(([idx, label]) => {
                const done = activePhase > idx || (tracks.length > 0 && idx === 0 && activePhase < 0);
                const current = activePhase === idx;
                return (
                  <div key={idx} className="flex items-center gap-2.5 text-xs">
                    <span
                      className={cn(
                        'w-2 h-2 rounded-full shrink-0',
                        current
                          ? 'bg-emerald-400 animate-pulse'
                          : done
                            ? 'bg-emerald-500'
                            : 'bg-neutral-300 dark:bg-[#3f3f46]'
                      )}
                    />
                    <span
                      className={cn(
                        current || done
                          ? 'text-neutral-900 dark:text-[#ededed] font-medium'
                          : 'text-neutral-500 dark:text-[#85858b]'
                      )}
                    >
                      {label}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="text-[11px] text-neutral-500 dark:text-[#85858b] leading-relaxed pt-3 border-t border-black/[0.06] dark:border-white/[0.07]">
            {device?.connected
              ? `Destino: ${device.name} (${formatBytes(device.details?.free_bytes)} libres)`
              : t('monitor.connectHint')}
          </div>
        </div>
      </div>

      {/* Metadata Editor Modal */}
      <GlassModal
        isOpen={editOpen}
        onClose={() => setEditOpen(false)}
        title="Editar metadatos antes de importar"
        subtitle="No modifica tu archivo original en disco; se aplica al registrar en el iPhone."
        footer={
          <>
            <button
              type="button"
              onClick={() => setEditOpen(false)}
              className="h-8 px-3 rounded-lg text-xs bg-white dark:bg-[#232326] text-neutral-700 dark:text-[#d4d4d8] border border-black/[0.08] dark:border-white/[0.08] cursor-pointer"
            >
              Cancelar
            </button>
            <button
              type="button"
              onClick={() => {
                onEditTrack(editDraft.id, editDraft);
                setEditOpen(false);
              }}
              className="h-8 px-3.5 rounded-lg text-xs font-semibold bg-emerald-600 dark:bg-emerald-500 text-white dark:text-[#06150e] cursor-pointer"
            >
              Guardar cambios
            </button>
          </>
        }
      >
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          {[
            ['title', 'Título'],
            ['artist', 'Artista'],
            ['album', 'Álbum'],
            ['album_artist', 'Artista del álbum'],
            ['genre', 'Género'],
            ['year', 'Año'],
            ['track_number', 'Número de pista'],
          ].map(([key, label]) => (
            <div key={key} className={cn('flex flex-col gap-1', key === 'title' && 'sm:col-span-2')}>
              <label className="font-medium text-neutral-700 dark:text-[#d4d4d8]">{label}</label>
              <input
                value={editDraft[key] ?? ''}
                onChange={(e) => setEditDraft((p) => ({ ...p, [key]: e.target.value }))}
                className="h-8 px-3 rounded-lg bg-[#fafafa] dark:bg-[#111113] text-neutral-900 dark:text-[#ededed] border border-black/[0.09] dark:border-white/[0.10] outline-none focus:border-emerald-500"
              />
            </div>
          ))}
          <div className="flex flex-col justify-end">
            <button
              type="button"
              onClick={async () => {
                const img = await window.electronAPI?.pickImage?.();
                if (img) setEditDraft((p) => ({ ...p, custom_artwork_path: img }));
              }}
              className="h-8 px-3 rounded-lg text-xs font-medium bg-white dark:bg-[#232326] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.09] inline-flex items-center justify-center gap-1.5 cursor-pointer"
            >
              <ImageIcon className="w-3.5 h-3.5 text-emerald-500" />
              <span>{editDraft.custom_artwork_path ? 'Portada personalizada lista' : 'Elegir portada…'}</span>
            </button>
          </div>
        </div>
      </GlassModal>

      {/* Transfer History Modal */}
      <GlassModal
        isOpen={historyOpen}
        onClose={() => setHistoryOpen(false)}
        title="Historial de transferencias USB"
        subtitle="Operaciones recientes verificadas por TUPAQ"
      >
        <div className="flex flex-col gap-2 text-xs">
          {history.length === 0 ? (
            <p className="text-neutral-500 dark:text-[#85858b] py-6 text-center">Aún no hay operaciones registradas.</p>
          ) : (
            history.map((h, i) => (
              <div
                key={i}
                className="p-3 rounded-xl bg-[#fafafa] dark:bg-[#131315] border border-black/[0.06] dark:border-white/[0.07] flex items-center justify-between gap-3"
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />
                  <div className="min-w-0">
                    <span className="font-semibold text-neutral-900 dark:text-[#ededed] uppercase">{h.mode}</span>
                    <p className="text-[11px] text-neutral-500 dark:text-[#a1a1a6] truncate">
                      {h.requested} solicitados · {h.timestamp || ''}
                    </p>
                  </div>
                </div>
              </div>
            ))
          )}
        </div>
      </GlassModal>
    </div>
  );
}
