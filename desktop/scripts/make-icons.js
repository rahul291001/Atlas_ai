// Renders the ATLAS logo to PNG icons using Electron's own renderer (no extra deps).
// Run: npx electron scripts/make-icons.js
const { app, BrowserWindow } = require('electron')
const fs = require('node:fs')
const path = require('node:path')

const SVG = (size) => `
<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#22d3ee"/><stop offset="1" stop-color="#8b5cf6"/></linearGradient>
    <radialGradient id="bg" cx="50%" cy="35%" r="75%"><stop offset="0" stop-color="#121a3d"/><stop offset="1" stop-color="#03040b"/></radialGradient>
  </defs>
  <rect width="64" height="64" rx="15" fill="url(#bg)"/>
  <rect x="0.75" y="0.75" width="62.5" height="62.5" rx="14.5" fill="none" stroke="rgba(148,163,255,0.25)" stroke-width="1"/>
  <circle cx="32" cy="32" r="22" fill="none" stroke="url(#g)" stroke-width="3" stroke-dasharray="96 42" stroke-linecap="round" transform="rotate(-40 32 32)"/>
  <path d="M32 15 L45 47 H39.5 L32 28.5 L24.5 47 H19 Z" fill="url(#g)"/>
</svg>`

async function render(size, file) {
  const w = new BrowserWindow({ width: size, height: size, show: false, transparent: true, frame: false,
    webPreferences: { offscreen: true } })
  const html = `<html><body style="margin:0;background:transparent">${SVG(size)}</body></html>`
  await w.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(html))
  await new Promise((r) => setTimeout(r, 300))
  const img = await w.webContents.capturePage({ x: 0, y: 0, width: size, height: size })
  fs.writeFileSync(file, img.resize({ width: size, height: size }).toPNG())
  w.destroy()
}

app.whenReady().then(async () => {
  const out = path.join(__dirname, '..', 'assets')
  fs.mkdirSync(out, { recursive: true })
  await render(512, path.join(out, 'icon.png'))
  const { nativeImage } = require('electron')
  const big = nativeImage.createFromPath(path.join(out, 'icon.png'))
  fs.writeFileSync(path.join(out, 'tray.png'), big.resize({ width: 32, height: 32, quality: 'best' }).toPNG())
  fs.writeFileSync(path.join(out, 'icon-256.png'), big.resize({ width: 256, height: 256, quality: 'best' }).toPNG())
  console.log('icons written to', out)
  app.quit()
})
