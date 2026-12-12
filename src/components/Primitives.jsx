import React, { useEffect } from 'react';
import { createPortal } from 'react-dom';
import { motion, AnimatePresence } from 'motion/react';
import { Check, X } from 'lucide-react';
import { cn, DROPLET_SPRING, GLASS_EXIT } from '../utils/format';

/**
 * DriverHub-identical Graphite/Emerald switch toggle (`40x22px` pill with `16px` thumb).
 */
export function CleanSwitch({ checked, onChange, disabled = false, id, ariaLabel }) {
  return (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={Boolean(checked)}
      aria-label={ariaLabel}
      disabled={disabled}
      onClick={() => !disabled && onChange?.(!checked)}
      className={cn(
        'clean-switch',
        checked && 'is-checked',
        disabled && 'opacity-50 cursor-not-allowed'
      )}
    >
      <span className="clean-switch-thumb" />
    </button>
  );
}

/**
 * DriverHub-style Segmented Control with spring-morphed active pill (`Light / Dark / System`, `Clear / Frosted / Off`, `Songs / Albums / Artists`).
 */
export function SegmentedTabs({ options = [], value, onChange, layoutId, size = 'sm', className = '' }) {
  return (
    <div
      role="tablist"
      className={cn(
        'inline-flex items-center p-0.5 rounded-lg bg-[#f4f4f5] dark:bg-[#0f0f10] border border-black/[0.07] dark:border-white/[0.08] select-none',
        className
      )}
    >
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange?.(opt.value)}
            className={cn(
              'relative inline-flex items-center justify-center gap-1.5 rounded-[6px] font-medium transition-colors cursor-pointer',
              size === 'sm' ? 'h-7 px-2.5 text-xs' : 'h-8 px-3 text-xs',
              active
                ? 'text-neutral-900 dark:text-[#ededed]'
                : 'text-neutral-500 dark:text-[#85858b] hover:text-neutral-800 dark:hover:text-[#d4d4d8]'
            )}
          >
            {active && (
              <motion.span
                layoutId={layoutId}
                transition={DROPLET_SPRING}
                className="absolute inset-0 rounded-[6px] bg-white dark:bg-[#232326] border border-black/[0.07] dark:border-white/[0.09] shadow-[0_1px_2px_rgba(0,0,0,0.08)]"
              />
            )}
            <span className="relative z-10 inline-flex items-center gap-1.5">
              {opt.icon}
              <span>{opt.label}</span>
            </span>
          </button>
        );
      })}
    </div>
  );
}

/**
 * Crisp custom checkbox matching DriverHub's emerald selection checkboxes.
 */
export function CleanCheckbox({ checked, indeterminate = false, onChange, label, className = '' }) {
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={indeterminate ? 'mixed' : Boolean(checked)}
      onClick={(e) => {
        e.stopPropagation();
        onChange?.(!checked);
      }}
      className={cn('inline-flex items-center gap-2 text-xs text-neutral-700 dark:text-[#d4d4d8] cursor-pointer group', className)}
    >
      <span
        className={cn(
          'w-4 h-4 rounded-[5px] flex items-center justify-center border transition-all shrink-0',
          checked || indeterminate
            ? 'bg-emerald-600 dark:bg-emerald-500 border-emerald-600 dark:border-emerald-500 text-white dark:text-[#08150f]'
            : 'bg-white dark:bg-[#141416] border-neutral-300 dark:border-white/[0.18] group-hover:border-emerald-500/70'
        )}
      >
        {indeterminate ? (
          <span className="w-2 h-0.5 bg-current rounded-full" />
        ) : checked ? (
          <Check className="w-3 h-3 stroke-[2.75]" />
        ) : null}
      </span>
      {label && <span className="select-none">{label}</span>}
    </button>
  );
}

/**
 * Audio/File format pill badge with semantic emerald/sky/neutral coloring.
 */
export function FormatBadge({ label }) {
  const upper = String(label || 'AUDIO').toUpperCase();
  const isLossless = /ALAC|FLAC|WAV|AIFF/.test(upper);
  const isAac = /AAC|M4A/.test(upper) && !isLossless;
  return (
    <span
      className={cn(
        'inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium border tabular-nums shrink-0',
        isLossless
          ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25'
          : isAac
            ? 'bg-sky-500/10 text-sky-700 dark:text-sky-300 border-sky-500/25'
            : 'bg-[#f4f4f5] dark:bg-[#232326] text-neutral-600 dark:text-[#a1a1a6] border-black/[0.06] dark:border-white/[0.07]'
      )}
    >
      {label}
    </span>
  );
}

/**
 * Elevated Liquid Glass Modal Dialog with spring entrance.
 */
export function GlassModal({ isOpen, onClose, title, subtitle, width = 520, footer, children }) {
  useEffect(() => {
    if (!isOpen) return undefined;
    const onKey = (e) => {
      if (e.key === 'Escape') onClose?.();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isOpen, onClose]);

  if (typeof document === 'undefined') return null;

  return createPortal(
    <AnimatePresence>
      {isOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 no-drag-region">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0, transition: GLASS_EXIT }}
            onClick={onClose}
            className="fixed inset-0 bg-black/45 backdrop-blur-[3px]"
          />
          <motion.div
            initial={{ opacity: 0, y: 12, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1, transition: DROPLET_SPRING }}
            exit={{ opacity: 0, y: 8, scale: 0.97, transition: GLASS_EXIT }}
            style={{ maxWidth: width }}
            className="relative z-10 w-full rounded-2xl bg-white dark:bg-[#19191b] border border-black/[0.09] dark:border-white/[0.11] shadow-[0_24px_60px_rgba(0,0,0,0.5)] overflow-hidden flex flex-col max-h-[84vh]"
          >
            <div className="px-5 pt-4 pb-3 border-b border-black/[0.07] dark:border-white/[0.08] flex items-start justify-between gap-3">
              <div className="min-w-0">
                <h3 className="text-[15px] font-semibold text-neutral-900 dark:text-[#ededed] tracking-tight">
                  {title}
                </h3>
                {subtitle && (
                  <p className="text-xs text-neutral-500 dark:text-[#a1a1a6] mt-0.5 leading-snug">
                    {subtitle}
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={onClose}
                className="w-7 h-7 rounded-lg flex items-center justify-center text-neutral-500 hover:text-neutral-900 dark:hover:text-[#ededed] hover:bg-black/[0.05] dark:hover:bg-white/[0.08] transition-colors cursor-pointer shrink-0"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-5 overflow-y-auto flex-1">{children}</div>
            {footer && (
              <div className="px-5 py-3 bg-[#fafafa] dark:bg-[#131315] border-t border-black/[0.07] dark:border-white/[0.08] flex items-center justify-end gap-2">
                {footer}
              </div>
            )}
          </motion.div>
        </div>
      )}
    </AnimatePresence>,
    document.body
  );
}
