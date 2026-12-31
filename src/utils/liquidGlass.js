import { useSyncExternalStore } from 'react';
import { flushSync } from 'react-dom';

export const GLASS_MODES = ['clear', 'frosted', 'off'];

export const GLASS_PRESET_FROST = {
  clear: 6,
  frosted: 20,
  off: 0,
};

export const GLASS_SCENES = [
  {
    id: 'tupaq',
    label: 'TUPAQ',
    swatch: '#f97316',
    dotClass: 'bg-orange-500 shadow-[0_0_8px_rgba(249,115,22,0.85)]',
    ambientA: 'rgba(249, 115, 22, 0.14)',
    ambientB: 'rgba(220, 38, 38, 0.09)',
    clearAmbientA: 'rgba(249, 115, 22, 0.28)',
    clearAmbientB: 'rgba(234, 88, 12, 0.22)',
    clearAmbientC: 'rgba(251, 146, 60, 0.18)',
    previewBg:
      'repeating-linear-gradient(120deg, rgba(255,255,255,0.14) 0px, rgba(255,255,255,0.14) 2px, transparent 2px, transparent 18px), radial-gradient(circle at 18% 35%, rgba(249, 115, 22, 0.90), transparent 52%), radial-gradient(circle at 55% 65%, rgba(220, 38, 38, 0.65), transparent 50%), radial-gradient(circle at 86% 30%, rgba(251, 191, 36, 0.72), transparent 48%), linear-gradient(125deg, #7c2d12 0%, #1c1917 55%, #431407 100%)',
  },
  {
    id: 'emerald',
    label: 'Emerald',
    swatch: '#10b981',
    dotClass: 'bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.85)]',
    ambientA: 'rgba(16, 185, 129, 0.14)',
    ambientB: 'rgba(14, 165, 233, 0.095)',
    clearAmbientA: 'rgba(16, 185, 129, 0.28)',
    clearAmbientB: 'rgba(14, 165, 233, 0.22)',
    clearAmbientC: 'rgba(52, 211, 153, 0.18)',
    previewBg:
      'repeating-linear-gradient(120deg, rgba(255,255,255,0.14) 0px, rgba(255,255,255,0.14) 2px, transparent 2px, transparent 18px), radial-gradient(circle at 18% 35%, rgba(16, 185, 129, 0.85), transparent 52%), radial-gradient(circle at 55% 65%, rgba(14, 165, 233, 0.65), transparent 50%), radial-gradient(circle at 86% 30%, rgba(52, 211, 153, 0.72), transparent 48%), linear-gradient(125deg, #065f46 0%, #0f172a 55%, #064e3b 100%)',
  },
  {
    id: 'ocean',
    label: 'Ocean',
    swatch: '#0ea5e9',
    dotClass: 'bg-sky-400 shadow-[0_0_8px_rgba(56,189,248,0.85)]',
    ambientA: 'rgba(14, 165, 233, 0.15)',
    ambientB: 'rgba(99, 102, 241, 0.11)',
    clearAmbientA: 'rgba(14, 165, 233, 0.30)',
    clearAmbientB: 'rgba(99, 102, 241, 0.24)',
    clearAmbientC: 'rgba(34, 211, 238, 0.18)',
    previewBg:
      'repeating-linear-gradient(135deg, rgba(255,255,255,0.16) 0px, rgba(255,255,255,0.16) 2px, transparent 2px, transparent 16px), radial-gradient(circle at 20% 30%, rgba(56, 189, 248, 0.88), transparent 50%), radial-gradient(circle at 60% 70%, rgba(99, 102, 241, 0.78), transparent 52%), radial-gradient(circle at 88% 25%, rgba(34, 211, 238, 0.75), transparent 46%), linear-gradient(125deg, #0c4a6e 0%, #1e1b4b 55%, #0369a1 100%)',
  },
  {
    id: 'graphite',
    label: 'Graphite',
    swatch: '#f97316',
    dotClass: 'bg-neutral-200 shadow-[0_0_8px_rgba(255,255,255,0.8)]',
    ambientA: 'rgba(148, 163, 184, 0.14)',
    ambientB: 'rgba(100, 116, 139, 0.09)',
    clearAmbientA: 'rgba(148, 163, 184, 0.26)',
    clearAmbientB: 'rgba(100, 116, 139, 0.20)',
    clearAmbientC: 'rgba(226, 232, 240, 0.15)',
    previewBg:
      'repeating-linear-gradient(130deg, rgba(255,255,255,0.22) 0px, rgba(255,255,255,0.22) 2px, transparent 2px, transparent 15px), radial-gradient(circle at 22% 35%, rgba(226, 232, 240, 0.65), transparent 52%), radial-gradient(circle at 60% 65%, rgba(148, 163, 184, 0.55), transparent 52%), linear-gradient(125deg, #18181b 0%, #3f3f46 55%, #09090b 100%)',
  },
];

export function clampFrost(value, fallback = 20) {
  const num = Number(value);
  if (!Number.isFinite(num)) return fallback;
  return Math.max(0, Math.min(28, Math.round(num)));
}

export function normalizeGlassMode(mode) {
  return GLASS_MODES.includes(mode) ? mode : 'frosted';
}

export function normalizeGlassScene(sceneId) {
  return GLASS_SCENES.some((s) => s.id === sceneId) ? sceneId : 'tupaq';
}

export function getGlassSceneMeta(sceneId) {
  const id = normalizeGlassScene(sceneId);
  return GLASS_SCENES.find((s) => s.id === id) || GLASS_SCENES[0];
}

let currentSnapshot = {
  glassMode: 'frosted',
  glassFrost: 20,
  glassScene: 'tupaq',
  sceneMeta: GLASS_SCENES[0],
};

const listeners = new Set();

function emitChange() {
  for (const fn of listeners) {
    try {
      fn();
    } catch {}
  }
}

export function useLiquidGlass() {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => currentSnapshot,
    () => currentSnapshot
  );
}

export function applyThemeDom(theme = 'dark', systemDarkOverride = null) {
  if (typeof document === 'undefined') return true;
  const prefersDark =
    typeof systemDarkOverride === 'boolean'
      ? systemDarkOverride
      : (window.matchMedia?.('(prefers-color-scheme: dark)')?.matches ?? true);
  const isDark = theme === 'dark' || (theme === 'system' && prefersDark);
  document.documentElement.classList.toggle('dark', isDark);
  document.documentElement.style.colorScheme = isDark ? 'dark' : 'light';
  const pending = window.electronAPI?.setWindowTheme?.(theme);
  if (pending && typeof pending.then === 'function') {
    pending
      .then((res) => {
        if (res && typeof res.dark === 'boolean') {
          document.documentElement.classList.toggle('dark', res.dark);
          document.documentElement.style.colorScheme = res.dark ? 'dark' : 'light';
        }
      })
      .catch(() => {});
  }
  return isDark;
}

export function runSmoothViewTransition(fn) {
  if (typeof fn !== 'function') return;
  const reduced =
    document.documentElement.dataset.reduceMotion === 'true' ||
    window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
  if (reduced || typeof document.startViewTransition !== 'function') {
    fn();
    return;
  }
  const root = document.documentElement;
  root.classList.add('theme-view-transitioning');
  try {
    const tr = document.startViewTransition(() => {
      flushSync(() => fn());
    });
    tr.finished?.finally(() => root.classList.remove('theme-view-transitioning'));
  } catch {
    root.classList.remove('theme-view-transitioning');
    fn();
  }
}

export function applyLiquidGlass({ glassMode = 'frosted', glassFrost = null, glassScene = null, reduceTransparency = false } = {}) {
  const mode = reduceTransparency ? 'off' : normalizeGlassMode(glassMode);
  const frost =
    mode === 'off'
      ? 0
      : clampFrost(
          glassFrost === null || glassFrost === undefined ? GLASS_PRESET_FROST[mode] : glassFrost,
          GLASS_PRESET_FROST[mode]
        );
  const scene = getGlassSceneMeta(glassScene ?? currentSnapshot.glassScene ?? 'emerald');

  if (typeof document !== 'undefined') {
    const root = document.documentElement;
    root.dataset.glassMode = mode;
    root.dataset.glassScene = scene.id;
    root.style.setProperty('--dh-glass-blur', `${frost}px`);
    root.style.setProperty('--dh-ambient-a', mode === 'clear' ? scene.clearAmbientA : scene.ambientA);
    root.style.setProperty('--dh-ambient-b', mode === 'clear' ? scene.clearAmbientB : scene.ambientB);
    root.style.setProperty('--dh-ambient-c', scene.clearAmbientC);
    root.style.setProperty('--dh-scene-accent', scene.swatch);
  }

  currentSnapshot = {
    glassMode: mode,
    glassFrost: frost,
    glassScene: scene.id,
    sceneMeta: scene,
  };
  emitChange();
  return currentSnapshot;
}
