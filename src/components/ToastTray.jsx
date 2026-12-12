import React, { useEffect, useRef } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { CheckCircle2, AlertTriangle, Info } from 'lucide-react';
import { cn, DROPLET_SPRING, GLASS_EXIT } from '../utils/format';

function ToastCard({ toast, onDismiss }) {
  const timerRef = useRef(null);

  useEffect(() => {
    timerRef.current = setTimeout(() => onDismiss(toast.id), toast.duration ?? 3800);
    return () => clearTimeout(timerRef.current);
  }, [toast.id, toast.duration, onDismiss]);

  const isError = toast.type === 'error';
  const isWarning = toast.type === 'warning';

  return (
    <motion.div
      layout="position"
      initial={{ opacity: 0, y: 18, scale: 0.94 }}
      animate={{ opacity: 1, y: 0, scale: 1, transition: DROPLET_SPRING }}
      exit={{ opacity: 0, y: 10, scale: 0.94, transition: GLASS_EXIT }}
      role="status"
      className="pointer-events-auto w-full rounded-xl dh-glass-popover border px-3 py-2.5 select-none"
    >
      <div className="flex items-start justify-between gap-2.5">
        <div className="flex items-start gap-2 min-w-0 flex-1">
          <span
            className={cn(
              'w-5 h-5 rounded-md flex items-center justify-center shrink-0 mt-0.5 border',
              isError
                ? 'bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20'
                : isWarning
                  ? 'bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20'
                  : 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20'
            )}
          >
            {isError || isWarning ? (
              <AlertTriangle className="w-3 h-3 stroke-[1.8]" />
            ) : toast.type === 'success' ? (
              <CheckCircle2 className="w-3 h-3 stroke-[1.8]" />
            ) : (
              <Info className="w-3 h-3 stroke-[1.8]" />
            )}
          </span>
          <p className="text-xs font-normal text-neutral-800 dark:text-[#ededed] leading-snug break-words flex-1">
            {toast.body}
          </p>
        </div>
        <button
          type="button"
          onClick={() => onDismiss(toast.id)}
          className="w-5 h-5 rounded-md flex items-center justify-center text-neutral-400 hover:text-neutral-700 dark:hover:text-[#ededed] hover:bg-black/[0.04] dark:hover:bg-white/[0.06] transition-colors cursor-pointer shrink-0 text-sm leading-none"
        >
          ×
        </button>
      </div>
    </motion.div>
  );
}

export function ToastTray({ toasts = [], onDismiss }) {
  return (
    <div className="fixed bottom-5 right-5 z-50 w-[276px] flex flex-col gap-2 pointer-events-none">
      <AnimatePresence mode="popLayout" initial={false}>
        {toasts.map((t) => (
          <ToastCard key={t.id} toast={t} onDismiss={onDismiss} />
        ))}
      </AnimatePresence>
    </div>
  );
}
