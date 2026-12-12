import React, { useMemo, useState } from 'react';
import {
  Folder,
  FolderPlus,
  FilePlus2,
  FolderUp,
  ArrowUp,
  Tag,
  Download,
  Music2,
  Trash2,
  RefreshCw,
  Search,
  FileText,
  Film,
  Image as ImageIcon,
  ChevronRight,
} from 'lucide-react';
import { CleanCheckbox, FormatBadge, GlassModal } from './Primitives';
import { appThumbUrl } from '../utils/bridgeClient';
import { cn, formatBytes } from '../utils/format';

const AUDIO_EXTS = new Set(['.m4a', '.mp3', '.wav', '.aif', '.aiff', '.flac', '.ogg', '.opus', '.aac', '.alac']);
const VIDEO_EXTS = new Set(['.mp4', '.mkv', '.mov', '.avi', '.webm', '.m4v']);
const IMAGE_EXTS = new Set(['.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.heic', '.tiff']);

function classifyEntry(e) {
  if (e.kind === 'dir') return 'folder';
  const ext = (e.ext || '').toLowerCase();
  if (AUDIO_EXTS.has(ext)) return 'audio';
  if (VIDEO_EXTS.has(ext)) return 'video';
  if (IMAGE_EXTS.has(ext)) return 'image';
  return 'doc';
}

function entryTypeLabel(e) {
  if (e.kind === 'dir') return 'Carpeta';
  const ext = (e.ext || '').replace('.', '').toUpperCase();
  if (e.codec) return `${ext || 'M4A'} · ${e.codec}`;
  return ext ? `Archivo ${ext}` : 'Archivo';
}

export function AppFilesPage({
  appsState,
  device,
  bridgeCfg,
  onListApps,
  onNavigateFolder,
  onCreateFolder,
  onRenameEntry,
  onUploadLocal,
  onExportEntries,
  onStageToMusic,
  onDeleteEntries,
  t,
}) {
  const apps = appsState?.apps || [];
  const currentBundle = appsState?.currentBundle || '';
  const currentPath = appsState?.currentPath || '';
  const breadcrumbs = appsState?.breadcrumbs || [{ label: 'Documentos', path: '' }];
  const entries = appsState?.entries || [];

  const [query, setQuery] = useState('');
  const [typeFilter, setTypeFilter] = useState('all');
  const [conflictPolicy, setConflictPolicy] = useState('skip');
  const [selectedRels, setSelectedRels] = useState(() => new Set());
  const [dragging, setDragging] = useState(false);

  const [promptMode, setPromptMode] = useState(''); // 'mkdir' | 'rename'
  const [promptValue, setPromptValue] = useState('');
  const [renameTarget, setRenameTarget] = useState('');

  const filteredEntries = useMemo(() => {
    const q = query.trim().toLowerCase();
    return entries.filter((e) => {
      const cat = classifyEntry(e);
      if (typeFilter === 'audio' && cat !== 'audio') return false;
      if (typeFilter === 'video' && cat !== 'video') return false;
      if (typeFilter === 'image' && cat !== 'image') return false;
      if (typeFilter === 'doc' && cat !== 'doc') return false;
      if (typeFilter === 'folder' && cat !== 'folder') return false;
      if (q && !e.name.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [entries, query, typeFilter]);

  const visibleRels = useMemo(() => filteredEntries.map((e) => e.relative), [filteredEntries]);
  const selectedVisible = useMemo(() => visibleRels.filter((r) => selectedRels.has(r)), [visibleRels, selectedRels]);
  const allSelected = visibleRels.length > 0 && selectedVisible.length === visibleRels.length;
  const someSelected = selectedVisible.length > 0 && !allSelected;

  const selectedAudioRels = useMemo(
    () =>
      entries
        .filter((e) => selectedRels.has(e.relative) && classifyEntry(e) === 'audio')
        .map((e) => e.relative),
    [entries, selectedRels]
  );

  const toggleItem = (rel) => {
    setSelectedRels((prev) => {
      const next = new Set(prev);
      if (next.has(rel)) next.delete(rel);
      else next.add(rel);
      return next;
    });
  };

  const toggleAll = () => {
    setSelectedRels((prev) => {
      const next = new Set(prev);
      if (allSelected) visibleRels.forEach((r) => next.delete(r));
      else visibleRels.forEach((r) => next.add(r));
      return next;
    });
  };

  const goParent = () => {
    if (!currentPath) return;
    const parts = currentPath.split('/').filter(Boolean);
    parts.pop();
    setSelectedRels(new Set());
    onNavigateFolder(currentBundle, parts.join('/'));
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    if (!currentBundle) return;
    const files = Array.from(e.dataTransfer?.files || []);
    const paths = files
      .map((f) => window.electronAPI?.getDroppedFilePath?.(f) || f.path || '')
      .filter(Boolean);
    if (paths.length) onUploadLocal(currentBundle, currentPath, paths, conflictPolicy);
  };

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
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4 shrink-0">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-[#ededed] leading-tight">
            {t('apps.title')}
          </h1>
          <p className="text-xs text-neutral-500 dark:text-[#a1a1a6] mt-1">{t('apps.subtitle')}</p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={selectedAudioRels.length === 0 || appsState?.busy}
            onClick={() => onStageToMusic(currentBundle, currentPath, selectedAudioRels)}
            className="h-8 px-3 rounded-lg text-xs font-medium bg-white hover:bg-[#f4f4f5] dark:bg-[#19191b] dark:hover:bg-[#232325] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-45"
          >
            <Music2 className="w-3.5 h-3.5 text-emerald-500" />
            <span>{t('apps.sendToMusic')}</span>
          </button>

          <button
            type="button"
            disabled={!device?.connected || appsState?.busy}
            onClick={onListApps}
            className="h-8 px-3 rounded-lg text-xs font-medium bg-white hover:bg-[#f4f4f5] dark:bg-[#19191b] dark:hover:bg-[#232325] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-45"
          >
            <RefreshCw className={cn('w-3.5 h-3.5', appsState?.busy && 'animate-spin text-emerald-500')} />
            <span>{t('library.refresh')}</span>
          </button>
        </div>
      </div>

      {/* App Selector + Action Strip Card */}
      <div className="dh-surface-card bg-white dark:bg-[#19191b] border border-black/[0.08] dark:border-white/[0.08] rounded-2xl p-3.5 mb-3 flex flex-col gap-2.5 shrink-0">
        <div className="flex items-center gap-2.5">
          <span className="text-xs font-medium text-neutral-500 dark:text-[#a1a1a6] shrink-0">
            {t('apps.appLabel')}
          </span>
          <select
            value={currentBundle}
            onChange={(e) => {
              setSelectedRels(new Set());
              onNavigateFolder(e.target.value, '');
            }}
            className="flex-1 h-8 px-3 rounded-lg text-xs font-medium bg-[#fafafa] dark:bg-[#111113] text-neutral-900 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.09] outline-none focus:border-emerald-500 cursor-pointer"
          >
            {apps.length === 0 && <option value="">Pulsa Actualizar para detectar apps con File Sharing</option>}
            {apps.map((a) => (
              <option key={a.bundle_id} value={a.bundle_id}>
                {a.name} ({a.bundle_id})
              </option>
            ))}
          </select>

          <button
            type="button"
            disabled={!currentPath}
            onClick={goParent}
            className="h-8 px-3 rounded-lg text-xs font-medium bg-[#fafafa] hover:bg-[#f0f0f2] dark:bg-[#232326] dark:hover:bg-[#2b2b2f] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-40"
          >
            <ArrowUp className="w-3.5 h-3.5" />
            <span>{t('apps.upLevel')}</span>
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              disabled={!currentBundle || appsState?.busy}
              onClick={async () => {
                const files = await window.electronAPI?.pickAnyFiles?.();
                if (files?.length) onUploadLocal(currentBundle, currentPath, files, conflictPolicy);
              }}
              className="h-8 px-3 rounded-lg text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 dark:bg-emerald-500 dark:hover:bg-emerald-400 text-white dark:text-[#06150e] inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-45"
            >
              <FilePlus2 className="w-3.5 h-3.5" />
              <span>{t('apps.addFiles')}</span>
            </button>

            <button
              type="button"
              disabled={!currentBundle || appsState?.busy}
              onClick={async () => {
                const dir = await window.electronAPI?.pickFolder?.(t('apps.addFolder'));
                if (dir) onUploadLocal(currentBundle, currentPath, [dir], conflictPolicy);
              }}
              className="h-8 px-3 rounded-lg text-xs font-medium bg-[#fafafa] hover:bg-[#f0f0f2] dark:bg-[#232326] dark:hover:bg-[#2b2b2f] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-45"
            >
              <FolderUp className="w-3.5 h-3.5 text-emerald-500" />
              <span>{t('apps.addFolder')}</span>
            </button>

            <button
              type="button"
              disabled={!currentBundle || appsState?.busy}
              onClick={() => {
                setPromptMode('mkdir');
                setPromptValue('');
              }}
              className="h-8 px-3 rounded-lg text-xs font-medium bg-[#fafafa] hover:bg-[#f0f0f2] dark:bg-[#232326] dark:hover:bg-[#2b2b2f] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-45"
            >
              <FolderPlus className="w-3.5 h-3.5" />
              <span>{t('apps.newFolder')}</span>
            </button>

            <button
              type="button"
              disabled={selectedRels.size !== 1 || appsState?.busy}
              onClick={() => {
                const targetRel = Array.from(selectedRels)[0];
                const entry = entries.find((x) => x.relative === targetRel);
                if (entry) {
                  setRenameTarget(entry.relative);
                  setPromptValue(entry.name);
                  setPromptMode('rename');
                }
              }}
              className="h-8 px-3 rounded-lg text-xs font-medium bg-[#fafafa] hover:bg-[#f0f0f2] dark:bg-[#232326] dark:hover:bg-[#2b2b2f] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-45"
            >
              <Tag className="w-3.5 h-3.5" />
              <span>{t('apps.rename')}</span>
            </button>

            <button
              type="button"
              disabled={selectedRels.size === 0 || appsState?.busy}
              onClick={() => onExportEntries(currentBundle, currentPath, Array.from(selectedRels), conflictPolicy)}
              className="h-8 px-3 rounded-lg text-xs font-medium bg-[#fafafa] hover:bg-[#f0f0f2] dark:bg-[#232326] dark:hover:bg-[#2b2b2f] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-45"
            >
              <Download className="w-3.5 h-3.5 text-emerald-500" />
              <span>{t('apps.export')}</span>
            </button>
          </div>

          <button
            type="button"
            disabled={selectedRels.size === 0 || appsState?.busy}
            onClick={() => {
              onDeleteEntries(currentBundle, currentPath, Array.from(selectedRels));
              setSelectedRels(new Set());
            }}
            className="h-8 px-3 rounded-lg text-xs font-medium bg-rose-500/10 hover:bg-rose-500/20 text-rose-600 dark:text-rose-400 border border-rose-500/25 inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-40"
          >
            <Trash2 className="w-3.5 h-3.5" />
            <span>{t('apps.delete')}</span>
          </button>
        </div>

        {/* Search + Type Filter + Conflict Policy */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="w-3.5 h-3.5 text-neutral-400 dark:text-[#73737a] absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t('apps.searchPlaceholder')}
              className="w-full h-8 pl-8 pr-3 rounded-lg text-xs bg-[#fafafa] dark:bg-[#111113] text-neutral-900 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.09] outline-none focus:border-emerald-500"
            />
          </div>

          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="h-8 px-2.5 rounded-lg text-xs bg-[#fafafa] dark:bg-[#111113] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.09] cursor-pointer"
          >
            <option value="all">{t('apps.allTypes')}</option>
            <option value="audio">{t('apps.typeAudio')}</option>
            <option value="video">{t('apps.typeVideo')}</option>
            <option value="image">{t('apps.typeImages')}</option>
            <option value="doc">{t('apps.typeDocs')}</option>
            <option value="folder">{t('apps.typeFolders')}</option>
          </select>

          <select
            value={conflictPolicy}
            onChange={(e) => setConflictPolicy(e.target.value)}
            className="h-8 px-2.5 rounded-lg text-xs bg-[#fafafa] dark:bg-[#111113] text-neutral-800 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.09] cursor-pointer"
          >
            <option value="skip">{t('apps.conflictSkip')}</option>
            <option value="rename">{t('apps.conflictRename')}</option>
            <option value="replace">{t('apps.conflictReplace')}</option>
          </select>
        </div>
      </div>

      {/* File Explorer Card */}
      <div
        className={cn(
          'flex-1 min-h-0 dh-surface-card rounded-2xl p-3 border flex flex-col overflow-hidden transition-colors',
          dragging
            ? 'bg-emerald-500/10 border-emerald-500'
            : 'bg-white/65 dark:bg-[#141416]/75 border-black/[0.08] dark:border-white/[0.08]'
        )}
      >
        {/* Breadcrumbs Bar */}
        <div className="flex items-center justify-between pb-2 mb-2 border-b border-black/[0.06] dark:border-white/[0.07] px-1 shrink-0">
          <div className="flex items-center gap-1 flex-wrap text-xs">
            {breadcrumbs.map((crumb, idx) => (
              <React.Fragment key={crumb.path || 'root'}>
                {idx > 0 && <ChevronRight className="w-3.5 h-3.5 text-neutral-400" />}
                <button
                  type="button"
                  onClick={() => {
                    setSelectedRels(new Set());
                    onNavigateFolder(currentBundle, crumb.path);
                  }}
                  className={cn(
                    'px-1.5 py-0.5 rounded-md transition-colors cursor-pointer',
                    idx === breadcrumbs.length - 1
                      ? 'font-semibold text-neutral-900 dark:text-[#ededed]'
                      : 'text-neutral-500 hover:text-neutral-900 dark:text-[#a1a1a6] dark:hover:text-[#ededed]'
                  )}
                >
                  {crumb.label}
                </button>
              </React.Fragment>
            ))}
          </div>
          <span className="text-xs font-mono text-neutral-500 dark:text-[#a1a1a6]">
            {filteredEntries.length} items
          </span>
        </div>

        {/* Card Rows with Thumbnails & Colored Squircle Badges */}
        <div className="flex-1 overflow-y-auto pr-1 flex flex-col gap-1.5">
          {filteredEntries.map((entry) => {
            const rel = entry.relative;
            const checked = selectedRels.has(rel);
            const cat = classifyEntry(entry);
            const thumbSrc = entry.has_thumbnail ? appThumbUrl(bridgeCfg, currentBundle, rel) : '';

            const badgeStyle =
              cat === 'folder'
                ? 'bg-emerald-500/12 border-emerald-500/25 text-emerald-600 dark:text-emerald-400'
                : cat === 'audio'
                  ? 'bg-teal-500/12 border-teal-500/25 text-teal-600 dark:text-teal-400'
                  : cat === 'video'
                    ? 'bg-sky-500/12 border-sky-500/25 text-sky-600 dark:text-sky-400'
                    : cat === 'image'
                      ? 'bg-amber-500/12 border-amber-500/25 text-amber-600 dark:text-amber-400'
                      : 'bg-neutral-500/10 border-neutral-500/20 text-neutral-600 dark:text-[#a1a1a6]';

            return (
              <div
                key={rel}
                onClick={() => toggleItem(rel)}
                onDoubleClick={() => {
                  if (entry.kind === 'dir') {
                    setSelectedRels(new Set());
                    onNavigateFolder(currentBundle, entry.relative);
                  }
                }}
                className={cn(
                  'flex items-center justify-between gap-3 px-3 py-2 rounded-xl border transition-colors cursor-pointer',
                  checked
                    ? 'bg-emerald-500/[0.08] dark:bg-emerald-500/[0.11] border-emerald-600/35 dark:border-emerald-500/35'
                    : 'bg-white dark:bg-[#19191b] border-black/[0.07] dark:border-white/[0.07] hover:border-black/[0.14] dark:hover:border-white/[0.14]'
                )}
              >
                <div className="flex items-center gap-3 min-w-0 flex-1">
                  <CleanCheckbox checked={checked} onChange={() => toggleItem(rel)} />

                  <div className={cn('w-9 h-9 rounded-lg overflow-hidden border flex items-center justify-center shrink-0', badgeStyle)}>
                    {thumbSrc ? (
                      <img src={thumbSrc} alt="" className="w-full h-full object-cover" loading="lazy" />
                    ) : cat === 'folder' ? (
                      <Folder className="w-4 h-4" />
                    ) : cat === 'audio' ? (
                      <Music2 className="w-4 h-4" />
                    ) : cat === 'video' ? (
                      <Film className="w-4 h-4" />
                    ) : cat === 'image' ? (
                      <ImageIcon className="w-4 h-4" />
                    ) : (
                      <FileText className="w-4 h-4" />
                    )}
                  </div>

                  <div className="min-w-0 flex-1">
                    <div className="text-[13px] font-medium text-neutral-900 dark:text-[#ededed] truncate">
                      {entry.name}
                    </div>
                    <div className="text-[11px] text-neutral-500 dark:text-[#a1a1a6]">
                      {entry.modified || '—'}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-3 shrink-0">
                  <FormatBadge label={entryTypeLabel(entry)} />
                  <span className="w-20 text-right font-mono text-xs tabular-nums text-neutral-500 dark:text-[#a1a1a6]">
                    {entry.kind === 'dir' ? '—' : formatBytes(entry.size)}
                  </span>
                </div>
              </div>
            );
          })}
        </div>

        {/* Single Clean Footer */}
        <div className="mt-2 pt-2 border-t border-black/[0.06] dark:border-white/[0.07] px-2 flex flex-wrap items-center justify-between gap-2 shrink-0">
          <span className="text-[11.5px] text-neutral-500 dark:text-[#85858b]">{t('apps.note')}</span>
          <CleanCheckbox
            checked={allSelected}
            indeterminate={someSelected}
            onChange={toggleAll}
            label={t('library.selectAll')}
          />
        </div>
      </div>

      {/* New Folder / Rename Modal */}
      <GlassModal
        isOpen={Boolean(promptMode)}
        onClose={() => setPromptMode('')}
        title={promptMode === 'mkdir' ? t('apps.newFolder') : t('apps.rename')}
        width={420}
        footer={
          <>
            <button
              type="button"
              onClick={() => setPromptMode('')}
              className="h-8 px-3 rounded-lg text-xs bg-white dark:bg-[#232326] text-neutral-700 dark:text-[#d4d4d8] border border-black/[0.08] dark:border-white/[0.08] cursor-pointer"
            >
              Cancelar
            </button>
            <button
              type="button"
              disabled={!promptValue.trim()}
              onClick={() => {
                if (promptMode === 'mkdir') {
                  onCreateFolder(currentBundle, currentPath, promptValue.trim());
                } else if (promptMode === 'rename') {
                  onRenameEntry(currentBundle, renameTarget, promptValue.trim());
                }
                setPromptMode('');
              }}
              className="h-8 px-3.5 rounded-lg text-xs font-semibold bg-emerald-600 dark:bg-emerald-500 text-white dark:text-[#06150e] cursor-pointer disabled:opacity-45"
            >
              Confirmar
            </button>
          </>
        }
      >
        <input
          autoFocus
          value={promptValue}
          onChange={(e) => setPromptValue(e.target.value)}
          placeholder="Nombre…"
          className="w-full h-9 px-3 rounded-lg text-xs bg-[#fafafa] dark:bg-[#111113] text-neutral-900 dark:text-[#ededed] border border-black/[0.09] dark:border-white/[0.10] outline-none focus:border-emerald-500"
        />
      </GlassModal>
    </div>
  );
}
