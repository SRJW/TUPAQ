/**
 * HTTP + Server-Sent Events client talking to TUPAQ's local Python USB/AFC bridge.
 */

let bridgeConfig = null;

export async function resolveBridgeConfig() {
  if (bridgeConfig) return bridgeConfig;

  if (typeof window !== 'undefined') {
    if (window.__TUPAQ_BOOTSTRAP__?.port) {
      bridgeConfig = {
        baseUrl: `http://127.0.0.1:${window.__TUPAQ_BOOTSTRAP__.port}`,
        token: window.__TUPAQ_BOOTSTRAP__.token || '',
      };
      return bridgeConfig;
    }

    const params = new URLSearchParams(window.location.search);
    const qPort = Number(params.get('port'));
    const qToken = params.get('token') || '';
    if (qPort > 0) {
      bridgeConfig = { baseUrl: `http://127.0.0.1:${qPort}`, token: qToken };
      return bridgeConfig;
    }

    if (window.electronAPI?.getBridgeInfo) {
      const info = await window.electronAPI.getBridgeInfo();
      if (info?.port) {
        bridgeConfig = { baseUrl: `http://127.0.0.1:${info.port}`, token: info.token || '' };
        return bridgeConfig;
      }
    }
  }

  bridgeConfig = { baseUrl: '', token: '' };
  return bridgeConfig;
}

export async function apiGet(path) {
  const { baseUrl, token } = await resolveBridgeConfig();
  const res = await fetch(`${baseUrl}${path}`, {
    headers: token ? { 'X-Tupaq-Token': token } : {},
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `HTTP ${res.status}`);
  }
  return data;
}

export async function apiPost(path, body = {}) {
  const { baseUrl, token } = await resolveBridgeConfig();
  const res = await fetch(`${baseUrl}${path}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { 'X-Tupaq-Token': token } : {}),
    },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `HTTP ${res.status}`);
  }
  return data;
}

export function artworkUrl(cfg, source, trackId, rev = 0) {
  if (!cfg?.baseUrl) return '';
  const tok = encodeURIComponent(cfg.token || '');
  return `${cfg.baseUrl}/api/artwork/${encodeURIComponent(source)}/${encodeURIComponent(trackId)}?token=${tok}&v=${rev}`;
}

export function appThumbUrl(cfg, bundleId, relative) {
  if (!cfg?.baseUrl) return '';
  const tok = encodeURIComponent(cfg.token || '');
  return `${cfg.baseUrl}/api/app-thumb?bundle=${encodeURIComponent(bundleId)}&path=${encodeURIComponent(relative)}&token=${tok}`;
}

export function connectEventStream(cfg, handlers = {}) {
  if (!cfg?.baseUrl) return () => {};
  const url = `${cfg.baseUrl}/api/events?token=${encodeURIComponent(cfg.token || '')}`;
  const es = new EventSource(url);

  es.addEventListener('state', (e) => {
    try {
      handlers.onState?.(JSON.parse(e.data));
    } catch {}
  });
  es.addEventListener('log', (e) => {
    try {
      handlers.onLog?.(JSON.parse(e.data));
    } catch {}
  });
  es.addEventListener('transfer_progress', (e) => {
    try {
      handlers.onTransferProgress?.(JSON.parse(e.data));
    } catch {}
  });
  es.addEventListener('app_progress', (e) => {
    try {
      handlers.onAppProgress?.(JSON.parse(e.data));
    } catch {}
  });
  es.addEventListener('toast', (e) => {
    try {
      handlers.onToast?.(JSON.parse(e.data));
    } catch {}
  });
  es.addEventListener('artwork', (e) => {
    try {
      handlers.onArtwork?.(JSON.parse(e.data));
    } catch {}
  });
  es.addEventListener('settings', (e) => {
    try {
      handlers.onSettings?.(JSON.parse(e.data));
    } catch {}
  });

  return () => {
    try {
      es.close();
    } catch {}
  };
}
