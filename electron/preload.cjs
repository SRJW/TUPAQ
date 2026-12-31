const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('electronAPI', {
  getBridgeInfo: () => ipcRenderer.invoke('bridge:get-info'),

  // Frameless window controls
  windowMinimize: () => ipcRenderer.invoke('window:minimize'),
  windowToggleMaximize: () => ipcRenderer.invoke('window:toggle-maximize'),
  windowIsMaximized: () => ipcRenderer.invoke('window:is-maximized'),
  windowClose: () => ipcRenderer.invoke('window:close'),
  setWindowTheme: (theme) => ipcRenderer.invoke('window:set-theme', theme),
  getNativeTheme: () => ipcRenderer.invoke('window:get-native-theme'),
  onNativeThemeUpdated: (cb) => {
    const handler = (_e, val) => cb(val);
    ipcRenderer.on('window:native-theme-updated', handler);
    return () => ipcRenderer.removeListener('window:native-theme-updated', handler);
  },
  onWindowMaximizedChanged: (cb) => {
    const handler = (_e, val) => cb(Boolean(val));
    ipcRenderer.on('window:maximized-changed', handler);
    return () => ipcRenderer.removeListener('window:maximized-changed', handler);
  },

  // Native OS file & folder dialogs
  pickAudioFiles: () => ipcRenderer.invoke('dialog:pick-audio-files'),
  pickAnyFiles: () => ipcRenderer.invoke('dialog:pick-any-files'),
  pickFolder: (title) => ipcRenderer.invoke('dialog:pick-folder', title),
  pickImage: () => ipcRenderer.invoke('dialog:pick-image'),
  saveCsvDialog: (defaultName) => ipcRenderer.invoke('dialog:save-csv', defaultName),
  pickExecutable: () => ipcRenderer.invoke('dialog:pick-executable'),

  // Drag & drop local file path extraction
  getDroppedFilePath: (file) => {
    if (webUtils && typeof webUtils.getPathForFile === 'function') {
      try {
        return webUtils.getPathForFile(file);
      } catch {
        return file?.path || '';
      }
    }
    return file?.path || '';
  },

  // Shell & clipboard
  openPath: (targetPath) => ipcRenderer.invoke('shell:open-path', targetPath),
  openExternalUrl: (url) => ipcRenderer.invoke('shell:open-external', url),
  writeClipboard: (text) => ipcRenderer.invoke('clipboard:write-text', text),
});
