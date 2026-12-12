import React, { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { Check, Copy, Trash2, Terminal } from 'lucide-react';
import { cn, DROPLET_SPRING } from '../utils/format';

export function LiveLogsConsole({ logs = [], onClear, t }) {
  const [copied, setCopied] = useState(false);
  const scrollRef = useRef(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [logs.length]);

  const handleCopy = async () => {
    const text = logs
      .map((l) => `${l.time || '--:--:--'} [${(l.type || 'info').toUpperCase()}] ${l.text}`)
      .join('\n');
    if (window.electronAPI?.writeClipboard) {
      await window.electronAPI.writeClipboard(text);
    } else {
      await navigator.clipboard?.writeText(text);
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="dh-surface-card bg-white dark:bg-[#19191b] border border-black/[0.08] dark:border-white/[0.08] rounded-xl p-3.5 h-[148px] shadow-[0_1px_2px_rgba(0,0,0,0.04)] shrink-0 flex flex-col transition-colors">
      <div className="flex items-center justify-between mb-2 shrink-0">
        <div className="flex items-center gap-2">
          <Terminal className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
          <h4 className="font-medium text-neutral-900 dark:text-[#ededed] text-xs">{t('logs.title')}</h4>
          <span className="px-1.5 py-0.2 rounded text-[10px] font-mono tabular-nums bg-[#f4f4f5] dark:bg-[#232326] text-neutral-500 dark:text-[#85858b]">
            {logs.length}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          {onClear && (
            <button
              type="button"
              onClick={onClear}
              className="inline-flex items-center gap-1 h-7 px-2.5 rounded-lg text-[11px] bg-white hover:bg-[#f4f4f5] dark:bg-[#19191b] dark:hover:bg-[#232325] text-neutral-600 dark:text-[#a1a1a6] border border-black/[0.08] dark:border-white/[0.08] transition-colors cursor-pointer active:scale-[0.98]"
            >
              <Trash2 className="w-3 h-3" />
              <span>{t('logs.clear')}</span>
            </button>
          )}
          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1.5 h-7 px-3 rounded-lg text-xs bg-white hover:bg-[#f4f4f5] dark:bg-[#19191b] dark:hover:bg-[#232325] text-neutral-700 dark:text-[#ededed] border border-black/[0.08] dark:border-white/[0.08] shadow-[0_1px_2px_rgba(0,0,0,0.03)] transition-colors cursor-pointer active:scale-[0.98]"
          >
            {copied ? (
              <>
                <Check className="w-3 h-3 text-emerald-600 dark:text-emerald-400" />
                <span className="text-emerald-700 dark:text-emerald-400 font-medium">{t('logs.copied')}</span>
              </>
            ) : (
              <>
                <Copy className="w-3 h-3 text-neutral-500 dark:text-[#85858b]" />
                <span>{t('logs.copy')}</span>
              </>
            )}
          </button>
        </div>
      </div>

      <div
        ref={scrollRef}
        className="flex-1 overflow-y-auto flex flex-col gap-1 bg-[#fafafa] dark:bg-[#111113] border border-black/[0.06] dark:border-white/[0.06] rounded-lg px-3 py-2 font-mono text-[11px] text-neutral-700 dark:text-[#d4d4d8] custom-scrollbar-slim select-text"
      >
        <AnimatePresence initial={false}>
          {logs.map((log, index) => {
            const statusColor =
              log.type === 'success'
                ? 'text-emerald-700 dark:text-emerald-400'
                : log.type === 'pending'
                  ? 'text-sky-700 dark:text-sky-400'
                  : log.type === 'warning'
                    ? 'text-amber-700 dark:text-amber-300'
                    : log.type === 'error'
                      ? 'text-rose-700 dark:text-rose-400'
                      : 'text-neutral-500 dark:text-[#85858b]';

            const dotColor =
              log.type === 'success'
                ? 'bg-emerald-500'
                : log.type === 'pending'
                  ? 'bg-sky-500'
                  : log.type === 'warning'
                    ? 'bg-amber-500'
                    : log.type === 'error'
                      ? 'bg-rose-500'
                      : 'bg-neutral-400 dark:bg-[#85858b]';

            const statusLabel =
              log.type === 'success'
                ? 'Ok'
                : log.type === 'pending'
                  ? 'Sync'
                  : log.type === 'warning'
                    ? 'Warn'
                    : log.type === 'error'
                      ? 'Err'
                      : 'Info';

            return (
              <motion.div
                key={log.id ?? index}
                initial={{ opacity: 0, y: 5 }}
                animate={{ opacity: 1, y: 0, transition: DROPLET_SPRING }}
                className="flex items-start gap-3 leading-[1.45]"
              >
                <span className="w-[54px] text-[10.5px] font-mono tabular-nums text-neutral-400 dark:text-[#63636a] shrink-0 select-none">
                  {log.time || '--:--:--'}
                </span>
                <span className={cn('w-[48px] inline-flex items-center gap-1.5 text-[10.5px] font-mono shrink-0 select-none', statusColor)}>
                  <span className={cn('w-1.5 h-1.5 rounded-full shrink-0', dotColor)} />
                  <span>{statusLabel}</span>
                </span>
                <span className="flex-1 min-w-0 break-words font-mono text-[11px]">{log.text}</span>
              </motion.div>
            );
          })}
        </AnimatePresence>
      </div>
    </div>
  );
}
