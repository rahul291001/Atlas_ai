// Minimal, read-only bridge: lets the UI know it is running inside the desktop
// shell (to draw its own title bar). No Node or filesystem access is exposed.
const { contextBridge } = require('electron')

contextBridge.exposeInMainWorld('atlasDesktop', {
  isDesktop: true,
  platform: process.platform,
})
