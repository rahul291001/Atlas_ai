// Minimal bridge: lets the UI know it runs inside the desktop shell and receive
// shell commands (hotkey, spoken alerts, navigation). No Node or filesystem access.
const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('atlasDesktop', {
  isDesktop: true,
  platform: process.platform,
  onCommand: (cb) => {
    const handler = (_event, cmd, payload) => cb(cmd, payload)
    ipcRenderer.on('atlas:command', handler)
    return () => ipcRenderer.removeListener('atlas:command', handler)
  },
})
