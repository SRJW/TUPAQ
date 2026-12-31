/**
 * TUPAQ Electron 30 Main Process
 * - Launches & supervises the embedded Python USB/AFC bridge (frozen PyInstaller engine or local python3)
 * - Creates a custom frameless Liquid Glass window identical across Windows 11 and macOS
 * - Provides native OS file/folder pickers, clipboard, shell helpers, and headless smoke/preview hooks
 */

const { app, BrowserWindow, ipcMain, dialog, shell, clipboard, nativeTheme } = require('electron');
const { spawn } = require('node:child_process');
const crypto = require('node:crypto');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');

const isDev = process.env.TUPAQ_DEV === '1';
const isSynthetic = process.env.TUPAQ_SYNTHETIC === '1' || process.argv.includes('--synthetic');
const smokeIdx = process.argv.indexOf('--smoke-report');
const smokeReportPath = smokeIdx >= 0 ? process.argv[smokeIdx + 1] : '';
const previewIdx = process.argv.indexOf('--preview-output');
const previewOutputDir = previewIdx >= 0 ? process.argv[previewIdx + 1] : '';

if (smokeReportPath || previewOutputDir) {
  app.commandLine.appendSwitch('no-sandbox');
  app.commandLine.appendSwitch('disable-gpu-sandbox');
}

if (process.platform === 'win32') {
  app.setAppUserModelId('io.importios.desktop');
}

let mainWindow = null;
let pythonProc = null;
let pythonBridgePromise = null;
let bridgeInfo = { port: 0, token: crypto.randomBytes(24).toString('hex'), ready: false };
let isQuitting = false;

function resolveIconPath() {
  const base = app.isPackaged ? path.join(process.resourcesPath, 'app.asar', 'importios', 'assets') : path.join(__dirname, '..', 'importios', 'assets');
  if (process.platform === 'win32') {
    const ico = path.join(base, 'tupaq.ico');
    if (fs.existsSync(ico)) return ico;
  }
  const png = path.join(base, 'tupaq.png');
  return fs.existsSync(png) ? png : undefined;
}

function isExecutableFile(p) {
  try {
    return fs.existsSync(p) && fs.statSync(p).isFile();
  } catch {
    return false;
  }
}

function resolveEngineBinary() {
  const exeName = process.platform === 'win32' ? 'tupaq-engine.exe' : 'tupaq-engine';
  if (app.isPackaged) {
    const candidates = [
      path.join(process.resourcesPath, 'engine', 'tupaq-engine', exeName),
      path.join(process.resourcesPath, 'engine', exeName),
    ];
    for (const c of candidates) {
      if (isExecutableFile(c)) return { command: c, args: [] };
    }
  }
  const localBuiltDir = path.join(__dirname, '..', 'dist-engine', 'tupaq-engine', exeName);
  const localBuilt = path.join(__dirname, '..', 'dist-engine', exeName);
  if (process.env.TUPAQ_USE_FROZEN_ENGINE === '1') {
    if (isExecutableFile(localBuiltDir)) return { command: localBuiltDir, args: [] };
    if (isExecutableFile(localBuilt)) return { command: localBuilt, args: [] };
  }
  const py = process.env.TUPAQ_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
  return {
    command: py,
    args: ['-m', 'importios.bridge_server'],
    cwd: path.join(__dirname, '..'),
  };
}

function startPythonBridge() {
  return new Promise((resolve, reject) => {
    const engine = resolveEngineBinary();
    const extraArgs = ['--port', '0', '--token', bridgeInfo.token];
    if (isSynthetic || smokeReportPath || previewOutputDir) {
      extraArgs.push('--synthetic', '--no-poll');
    }

    const env = { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONUNBUFFERED: '1' };
    if (engine.cwd) {
      env.PYTHONPATH = engine.cwd + (env.PYTHONPATH ? path.delimiter + env.PYTHONPATH : '');
    }

    pythonProc = spawn(engine.command, [...engine.args, ...extraArgs], {
      cwd: engine.cwd || process.cwd(),
      env,
      stdio: ['ignore', 'pipe', 'pipe'],
      windowsHide: true,
    });

    let settled = false;
    let stdoutBuf = '';
    let stderrBuf = '';

    const timer = setTimeout(() => {
      if (!settled) {
        settled = true;
        reject(new Error(`Timed out waiting for TUPAQ Python engine. Stderr: ${stderrBuf.slice(-600)}`));
      }
    }, 90000);

    pythonProc.stdout.on('data', (chunk) => {
      stdoutBuf += chunk.toString('utf8');
      const lines = stdoutBuf.split(/\r?\n/);
      stdoutBuf = lines.pop() || '';
      for (const line of lines) {
        const idx = line.indexOf('TUPAQ_BRIDGE_READY ');
        if (idx >= 0 && !settled) {
          try {
            const parsed = JSON.parse(line.slice(idx + 'TUPAQ_BRIDGE_READY '.length));
            bridgeInfo = { port: parsed.port, token: parsed.token, ready: true, version: parsed.version };
            settled = true;
            clearTimeout(timer);
            resolve(bridgeInfo);
          } catch (err) {
            // continue reading
          }
        }
      }
    });

    pythonProc.stderr.on('data', (chunk) => {
      stderrBuf += chunk.toString('utf8');
    });

    pythonProc.on('error', (err) => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        reject(err);
      }
    });

    pythonProc.on('exit', (code) => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        reject(new Error(`Python engine exited prematurely (code ${code}): ${stderrBuf.slice(-600)}`));
      }
    });
  });
}

function stopPythonBridge() {
  if (!pythonProc) return;
  const proc = pythonProc;
  pythonProc = null;
  if (bridgeInfo.port) {
    try {
      const req = http.request({
        hostname: '127.0.0.1',
        port: bridgeInfo.port,
        path: '/api/shutdown',
        method: 'POST',
        headers: { 'X-Tupaq-Token': bridgeInfo.token },
        timeout: 1200,
      });
      req.on('error', () => {});
      req.end();
    } catch {}
  }
  setTimeout(() => {
    try {
      if (!proc.killed) proc.kill();
    } catch {}
  }, 600);
}

function createWindow() {
  nativeTheme.themeSource = 'system';
  const isHeadlessJob = Boolean(smokeReportPath || previewOutputDir);

  mainWindow = new BrowserWindow({
    title: 'TUPAQ',
    width: previewOutputDir ? 1360 : 1280,
    height: previewOutputDir ? 840 : 800,
    minWidth: 980,
    minHeight: 640,
    show: !isHeadlessJob,
    frame: false,
    autoHideMenuBar: true,
    backgroundColor: nativeTheme.shouldUseDarkColors ? '#141415' : '#fafafa',
    ...(resolveIconPath() ? { icon: resolveIconPath() } : {}),
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: false,
      backgroundThrottling: !isHeadlessJob,
    },
  });

  mainWindow.on('maximize', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send('window:maximized-changed', true);
    }
  });

  mainWindow.on('unmaximize', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send('window:maximized-changed', false);
    }
  });

  mainWindow.on('page-title-updated', (e) => e.preventDefault());

  const query = bridgeInfo.ready
    ? `?port=${bridgeInfo.port}&token=${encodeURIComponent(bridgeInfo.token)}`
    : '';
  if (isDev) {
    mainWindow.loadURL(`http://127.0.0.1:5173/${query}`);
  } else {
    mainWindow.loadFile(path.join(__dirname, '..', 'web-dist', 'index.html'), {
      ...(query ? { search: query } : {}),
    });
  }

  return mainWindow;
}

async function runHeadlessVerification() {
  if (!mainWindow) return;
  await new Promise((resolve) => {
    if (mainWindow.webContents.isLoading()) {
      mainWindow.webContents.once('did-finish-load', resolve);
    } else {
      resolve();
    }
  });

  // Wait for React state hydration from the Python bridge
  for (let i = 0; i < 80; i += 1) {
    const ready = await mainWindow.webContents.executeJavaScript(
      'Boolean(window.__TUPAQ_UI_READY__ && window.__TUPAQ_TEST_API__?.getSnapshot()?.device?.connected && document.querySelector("[data-tupaq-shell]"))',
      true
    );
    if (ready) break;
    await new Promise((r) => setTimeout(r, 100));
  }

  if (previewOutputDir) {
    fs.mkdirSync(previewOutputDir, { recursive: true });
    // Disable ViewTransitions during deterministic screenshot capture to avoid cross-dissolve ghost frames
    await mainWindow.webContents.executeJavaScript(
      'document.documentElement.dataset.reduceMotion = "true";',
      true
    );
    const tabs = [
      ['biblioteca', 'library'],
      ['importar', 'import'],
      ['apps', 'apps'],
      ['diagnostico', 'diagnostics'],
      ['preferencias', 'settings'],
    ];
    const waitPaint = () =>
      mainWindow.webContents.executeJavaScript(
        'new Promise((res) => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(res, 120))))',
        true
      );

    for (const [modeLabel, themeMode] of [['oscuro', 'dark'], ['claro', 'light']]) {
      await mainWindow.webContents.executeJavaScript(
        `window.__TUPAQ_TEST_API__?.setTheme(${JSON.stringify(themeMode)})`,
        true
      );
      await waitPaint();
      for (const [fileSlug, tabId] of tabs) {
        await mainWindow.webContents.executeJavaScript(
          `window.__TUPAQ_TEST_API__?.setTab(${JSON.stringify(tabId)})`,
          true
        );
        await waitPaint();
        const image = await mainWindow.webContents.capturePage();
        fs.writeFileSync(path.join(previewOutputDir, `${fileSlug}-${modeLabel}.png`), image.toPNG());
      }
    }
    fs.writeFileSync(
      path.join(previewOutputDir, 'render-info.json'),
      JSON.stringify(
        {
          renderer: 'electron-chromium',
          electron: process.versions.electron,
          chrome: process.versions.chrome,
          platform: process.platform,
          data: 'synthetic',
        },
        null,
        2
      )
    );
  }

  if (smokeReportPath) {
    await mainWindow.webContents.executeJavaScript('window.__TUPAQ_TEST_API__?.setLanguage("en")', true);
    await new Promise((r) => setTimeout(r, 250));
    const check = await mainWindow.webContents.executeJavaScript(
      `(() => {
        const api = window.__TUPAQ_TEST_API__;
        if (!api) return { ok: false, reason: 'missing-test-api' };
        const snap = api.getSnapshot();
        if (!snap || !snap.device?.connected) return { ok: false, reason: 'bridge-not-connected' };
        if ((snap.library?.tracks?.length || 0) < 5) return { ok: false, reason: 'tracks-missing' };
        const enOk = document.body.innerText.includes('Library') && document.body.innerText.includes('Settings');
        return { ok: enOk, version: snap.version };
      })()`,
      true
    );
    await mainWindow.webContents.executeJavaScript('window.__TUPAQ_TEST_API__?.setLanguage("es")', true);
    if (!check || !check.ok) {
      throw new Error(`Electron UI smoke verification failed: ${JSON.stringify(check)}`);
    }
    fs.writeFileSync(smokeReportPath, 'native-ui-smoke-passed', 'ascii');
  }
}

// IPC Handlers
ipcMain.handle('bridge:get-info', async () => {
  if (!bridgeInfo.ready && pythonBridgePromise) {
    await pythonBridgePromise;
  }
  return bridgeInfo;
});

ipcMain.handle('window:minimize', () => {
  if (mainWindow && !mainWindow.isDestroyed()) mainWindow.minimize();
});

ipcMain.handle('window:toggle-maximize', () => {
  if (!mainWindow || mainWindow.isDestroyed()) return false;
  if (mainWindow.isMaximized()) {
    mainWindow.unmaximize();
    return false;
  }
  mainWindow.maximize();
  return true;
});

ipcMain.handle('window:is-maximized', () => {
  return Boolean(mainWindow && !mainWindow.isDestroyed() && mainWindow.isMaximized());
});

ipcMain.handle('window:close', () => {
  if (mainWindow && !mainWindow.isDestroyed()) mainWindow.close();
});

nativeTheme.on('updated', () => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    const dark = nativeTheme.shouldUseDarkColors;
    if (nativeTheme.themeSource === 'system') {
      mainWindow.setBackgroundColor(dark ? '#141415' : '#fafafa');
    }
    mainWindow.webContents.send('window:native-theme-updated', {
      themeSource: nativeTheme.themeSource,
      shouldUseDarkColors: dark,
    });
  }
});

ipcMain.handle('window:get-native-theme', () => ({
  themeSource: nativeTheme.themeSource,
  shouldUseDarkColors: nativeTheme.shouldUseDarkColors,
}));

ipcMain.handle('window:set-theme', (_e, theme) => {
  if (theme === 'dark' || theme === 'light' || theme === 'system') {
    nativeTheme.themeSource = theme;
  }
  const dark = theme === 'dark' || (theme === 'system' && nativeTheme.shouldUseDarkColors);
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.setBackgroundColor(dark ? '#141415' : '#fafafa');
  }
  return {
    theme: nativeTheme.themeSource,
    shouldUseDarkColors: nativeTheme.shouldUseDarkColors,
    dark,
  };
});

ipcMain.handle('dialog:pick-audio-files', async () => {
  const res = await dialog.showOpenDialog(mainWindow, {
    title: 'Elegir archivos de música',
    properties: ['openFile', 'multiSelections'],
    filters: [
      {
        name: 'Audio compatible',
        extensions: ['m4a', 'mp3', 'wav', 'aif', 'aiff', 'flac', 'ogg', 'opus', 'wma', 'aac', 'alac'],
      },
      { name: 'Todos los archivos', extensions: ['*'] },
    ],
  });
  return res.canceled ? [] : res.filePaths;
});

ipcMain.handle('dialog:pick-any-files', async () => {
  const res = await dialog.showOpenDialog(mainWindow, {
    title: 'Elegir archivos',
    properties: ['openFile', 'multiSelections'],
  });
  return res.canceled ? [] : res.filePaths;
});

ipcMain.handle('dialog:pick-folder', async (_e, title) => {
  const res = await dialog.showOpenDialog(mainWindow, {
    title: title || 'Elegir carpeta',
    properties: ['openDirectory', 'createDirectory'],
  });
  return res.canceled || !res.filePaths.length ? '' : res.filePaths[0];
});

ipcMain.handle('dialog:pick-image', async () => {
  const res = await dialog.showOpenDialog(mainWindow, {
    title: 'Elegir portada',
    properties: ['openFile'],
    filters: [{ name: 'Imágenes', extensions: ['png', 'jpg', 'jpeg', 'webp'] }],
  });
  return res.canceled || !res.filePaths.length ? '' : res.filePaths[0];
});

ipcMain.handle('dialog:save-csv', async (_e, defaultName) => {
  const res = await dialog.showSaveDialog(mainWindow, {
    title: 'Exportar cola a CSV',
    defaultPath: defaultName || 'cola-tupaq.csv',
    filters: [{ name: 'CSV', extensions: ['csv'] }],
  });
  return res.canceled || !res.filePath ? '' : res.filePath;
});

ipcMain.handle('dialog:pick-executable', async () => {
  const res = await dialog.showOpenDialog(mainWindow, {
    title: 'Seleccionar ejecutable de FFmpeg',
    properties: ['openFile'],
  });
  return res.canceled || !res.filePaths.length ? '' : res.filePaths[0];
});

ipcMain.handle('shell:open-path', async (_e, targetPath) => {
  if (!targetPath) return false;
  await shell.openPath(targetPath);
  return true;
});

ipcMain.handle('shell:open-external', async (_e, url) => {
  if (!url || !/^https?:\/\//i.test(url)) return false;
  await shell.openExternal(url);
  return true;
});

ipcMain.handle('clipboard:write-text', (_e, text) => {
  clipboard.writeText(String(text || ''));
  return true;
});

app.whenReady().then(async () => {
  try {
    pythonBridgePromise = startPythonBridge();
    if (smokeReportPath || previewOutputDir) {
      await pythonBridgePromise;
      createWindow();
      await runHeadlessVerification();
      isQuitting = true;
      stopPythonBridge();
      app.exit(0);
    } else {
      createWindow();
      await pythonBridgePromise;
    }
  } catch (err) {
    console.error('TUPAQ startup failure:', err);
    if (smokeReportPath) {
      try {
        fs.writeFileSync(`${smokeReportPath}.err.txt`, String(err?.stack || err), 'utf8');
      } catch {}
    }
    if (smokeReportPath || previewOutputDir) {
      stopPythonBridge();
      app.exit(1);
      return;
    }
    dialog.showErrorBox('Error al iniciar TUPAQ', String(err?.message || err));
    stopPythonBridge();
    app.quit();
  }
});

app.on('before-quit', () => {
  isQuitting = true;
  stopPythonBridge();
});

app.on('window-all-closed', () => {
  stopPythonBridge();
  if (process.platform !== 'darwin' || isQuitting) {
    app.quit();
  }
});
