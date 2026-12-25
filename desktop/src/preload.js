'use strict';

const { contextBridge, ipcRenderer } = require('electron');

// The same preload file serves three windows. Each window gets only the API it needs.
const roleArg = process.argv.find((arg) => arg.startsWith('--ff-role='));
const pagePath = (typeof location !== 'undefined' && location.pathname) || '';
const role = roleArg
  ? roleArg.split('=')[1]
  : (pagePath.endsWith('/bar.html') ? 'bar' : pagePath.endsWith('/caption.html') ? 'caption' : 'hub');

const stateListeners = new Set();
const overlayListeners = new Set();
const loginListeners = new Set();

function fanout(set, value) {
  for (const fn of set) {
    try {
      fn(value);
    } catch (err) {
      console.error(err);
    }
  }
}

ipcRenderer.on('overlay:update', (_event, snapshot) => fanout(overlayListeners, snapshot));

const overlayApi = {
  onOverlay: (cb) => {
    overlayListeners.add(cb);
    return () => overlayListeners.delete(cb);
  },
  overlayReady: () => ipcRenderer.send('overlay:ready'),
};

if (role === 'bar') {
  overlayApi.barClick = () => ipcRenderer.send('bar:click');
  overlayApi.barHover = (hovered) => ipcRenderer.send('bar:hover', Boolean(hovered));
  overlayApi.openHub = () => ipcRenderer.send('bar:open-hub');
}

if (role !== 'hub') {
  contextBridge.exposeInMainWorld('freeflow', overlayApi);
} else {
  ipcRenderer.on('state:update', (_event, snapshot) => fanout(stateListeners, snapshot));
  ipcRenderer.on('login:changed', (_event, snapshot) => fanout(loginListeners, snapshot));

  contextBridge.exposeInMainWorld('freeflow', {
    getState: () => ipcRenderer.invoke('app:get-state'),
    onState: (cb) => {
      stateListeners.add(cb);
      return () => stateListeners.delete(cb);
    },
    action: (name, args) => ipcRenderer.invoke('action', Object.assign({ name }, args || {})),
    updateConfig: (config) => ipcRenderer.invoke('config:update', config),
    listDevices: () => ipcRenderer.invoke('devices:list'),
    copyText: (text) => ipcRenderer.invoke('clipboard:write', text),
    clearHistory: () => ipcRenderer.invoke('history:clear'),
    confirm: (message, detail, confirmLabel) => ipcRenderer.invoke('dialog:confirm', { message, detail, confirmLabel }),
    openDataFolder: () => ipcRenderer.invoke('action', { name: 'open-data' }),
    getStartAtLogin: () => ipcRenderer.invoke('login:get'),
    setStartAtLogin: (enabled) => ipcRenderer.invoke('login:set', Boolean(enabled)),
    onStartAtLoginChanged: (cb) => {
      loginListeners.add(cb);
      return () => loginListeners.delete(cb);
    },
  });
}
