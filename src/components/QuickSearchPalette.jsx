import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AnimatePresence, motion } from 'motion/react';
import {
  Search,
  Music2,
  FolderOpen,
  Settings,
  Activity,
  Upload,
  RefreshCw,
  Sun,
  Moon,
  ArrowRight,
} from 'lucide-react';
import { cn, DROPLET_SPRING, GLASS_EXIT } from '../utils/format';

export function QuickSearchPalette({
  isOpen,
  onClose,
  tracks = [],
  appEntries = [],
  onNavigate,
  onSelectTrack,
  onSelectAppEntry,
  onAction,
  t,
}) {
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef(null);

  useEffect(() => {
    if (isOpen) {
      setQuery('');
      setActiveIndex(0);
      setTimeout(() => inputRef.current?.focus(), 20);
    }
  }, [isOpen]);

  const items = useMemo(() => {
    const q = query.trim().toLowerCase();
    const commands = [
      { id: 'nav-lib', kind: 'nav', label: t('nav.library'), hint: 'Page', icon: Music2, run: () => onNavigate('library') },
      { id: 'nav-imp', kind: 'nav', label: t('nav.import'), hint: 'Page', icon: Upload, run: () => onNavigate('import') },
      { id: 'nav-apps', kind: 'nav', label: t('nav.apps'), hint: 'Page', icon: FolderOpen, run: () => onNavigate('apps') },
      { id: 'nav-diag', kind: 'nav', label: t('nav.diagnostics'), hint: 'Page', icon: Activity, run: () => onNavigate('diagnostics') },
      { id: 'nav-set', kind: 'nav', label: t('nav.settings'), hint: 'Page', icon: Settings, run: () => onNavigate('settings') },
      { id: 'act-refresh', kind: 'action', label: `${t('library.refresh')} iPhone USB`, hint: 'Action', icon: RefreshCw, run: () => onAction('refresh') },
      { id: 'act-dark', kind: 'action', label: 'Theme → Dark Liquid Glass', hint: 'Theme', icon: Moon, run: () => onAction('theme-dark') },
      { id: 'act-light', kind: 'action', label: 'Theme → Light Liquid Glass', hint: 'Theme', icon: Sun, run: () => onAction('theme-light') },
    ];

    const trackItems = tracks.slice(0, 120).map((tr) => ({
      id: `tr-${tr.id}`,
      kind: 'track',
      label: `${tr.title} — ${tr.artist}`,
      hint: tr.format_label || 'Music',
      icon: Music2,
      run: () => onSelectTrack?.(tr),
    }));

    const fileItems = appEntries.slice(0, 80).map((e) => ({
      id: `app-${e.relative}`,
      kind: 'app',
      label: e.name,
      hint: e.kind === 'dir' ? 'Folder' : 'App File',
      icon: FolderOpen,
      run: () => onSelectAppEntry?.(e),
    }));

    const all = [...commands, ...trackItems, ...fileItems];
    if (!q) return all.slice(0, 14);
    return all.filter((it) => it.label.toLowerCase().includes(q) || it.hint.toLowerCase().includes(q)).slice(0, 18);
  }, [query, tracks, appEntries, onNavigate, onSelectTrack, onSelectAppEntry, onAction, t]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  const handleKeyDown = (e) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      onClose?.();
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex((i) => (items.length ? (i + 1) % items.length : 0));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((i) => (items.length ? (i - 1 + items.length) % items.length : 0));
    } else if (e.key === 'Enter' && items[activeIndex]) {
      e.preventDefault();
      items[activeIndex].run();
      onClose?.();
    }
  };

  if (typeof document === 'undefined') return null;

  return createPortal(
    <AnimatePresence>
      {isOpen && (
        <div className="fixed inset-0 z-50 flex items-start justify-center pt-[13vh] px-4 no-drag-region">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0, transition: GLASS_EXIT }}
            onClick={onClose}
            className="fixed inset-0 bg-black/45 backdrop-blur-[3px]"
          />
          <motion.div
            initial={{ opacity: 0, y: -10, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1, transition: DROPLET_SPRING }}
            exit={{ opacity: 0, y: -6, scale: 0.98, transition: GLASS_EXIT }}
            onKeyDown={handleKeyDown}
            className="relative z-10 w-full max-w-[540px] rounded-2xl bg-white dark:bg-[#19191b] border border-black/[0.09] dark:border-white/[0.12] shadow-[0_24px_60px_rgba(0,0,0,0.55)] overflow-hidden"
          >
            <div className="flex items-center gap-2.5 px-4 h-12 border-b border-black/[0.07] dark:border-white/[0.08]">
              <Search className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
              <input
                ref={inputRef}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={t('palette.placeholder')}
                className="flex-1 bg-transparent text-sm text-neutral-900 dark:text-[#ededed] placeholder:text-neutral-400 dark:placeholder:text-[#73737a] outline-none"
              />
              <kbd className="px-1.5 py-0.5 rounded text-[10.5px] font-mono bg-[#f4f4f5] dark:bg-[#232326] text-neutral-500 dark:text-[#85858b] border border-black/[0.06] dark:border-white/[0.07]">
                ESC
              </kbd>
            </div>

            <div className="max-h-[340px] overflow-y-auto p-1.5 flex flex-col gap-0.5">
              {items.length === 0 ? (
                <div className="py-8 text-center text-xs text-neutral-500 dark:text-[#85858b]">
                  {t('palette.empty')}
                </div>
              ) : (
                items.map((item, idx) => {
                  const Icon = item.icon;
                  const active = idx === activeIndex;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onMouseEnter={() => setActiveIndex(idx)}
                      onClick={() => {
                        item.run();
                        onClose?.();
                      }}
                      className={cn(
                        'w-full flex items-center justify-between gap-3 px-3 py-2 rounded-xl text-left text-xs transition-colors cursor-pointer',
                        active
                          ? 'bg-emerald-500/12 text-emerald-900 dark:text-emerald-200 border border-emerald-500/25'
                          : 'text-neutral-700 dark:text-[#d4d4d8] border border-transparent hover:bg-black/[0.03] dark:hover:bg-white/[0.04]'
                      )}
                    >
                      <span className="flex items-center gap-2.5 min-w-0">
                        <span className="w-6 h-6 rounded-lg bg-[#f4f4f5] dark:bg-[#232326] border border-black/[0.06] dark:border-white/[0.07] flex items-center justify-center shrink-0">
                          <Icon className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                        </span>
                        <span className="truncate font-medium">{item.label}</span>
                      </span>
                      <span className="inline-flex items-center gap-1.5 text-[11px] font-mono text-neutral-400 dark:text-[#85858b] shrink-0">
                        <span>{item.hint}</span>
                        {active && <ArrowRight className="w-3 h-3 text-emerald-500" />}
                      </span>
                    </button>
                  );
                })
              )}
            </div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>,
    document.body
  );
}
