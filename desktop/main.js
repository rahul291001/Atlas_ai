// ATLAS desktop shell.
// Owns the local backend process, shows the UI in a native frameless window,
// keeps automations running from the system tray, and surfaces ATLAS
// notifications as native Windows notifications.
const { app, BrowserWindow, Tray, Menu, Notification, shell, nativeImage, ipcMain, dialog, globalShortcut, session } = require('electron')
const { spawn } = require('node:child_process')
const fs = require('node:fs')
const net = require('node:net')
const path = require('node:path')
const http = require('node:http')

const APP_ID = 'com.atlas.personal'
const PREFERRED_PORT = 8000
const ICON = path.join(__dirname, 'assets', 'icon.png')
const TRAY_ICON = path.join(__dirname, 'assets', 'tray.png')

let backend = null
let port = PREFERRED_PORT
let ownsBackend = false
let win = null
let splash = null
let tray = null
let quitting = false
let lastNotificationId = 0
let logStream = null
const SPOKEN_KINDS = new Set(['checkin', 'email', 'reminder', 'overdue', 'budget', 'automation_error'])
const stateFile = () => path.join(app.getPath('userData'), 'atlas-shell.json')
function shellState() { try { return JSON.parse(fs.readFileSync(stateFile(), 'utf8')) } catch { return {} } }
function saveShellState(patch) { fs.writeFileSync(stateFile(), JSON.stringify({ ...shellState(), ...patch })) }
function send(cmd, payload) { if (win && !win.isDestroyed()) win.webContents.send('atlas:command', cmd, payload) }
async function voicePrefs() { try { return (await api('GET', '/api/voice/status')).prefs || {} } catch { return {} } }

async function maybeMorningBriefing() {
  const now = new Date()
  const today = now.toLocaleDateString('en-CA')  // local YYYY-MM-DD
  if (now.getHours() < 5 || now.getHours() >= 12 || shellState().lastBriefing === today) return
  const prefs = await voicePrefs()
  if (prefs.morning_briefing === false) return
  saveShellState({ lastBriefing: today })
  showWindow('/mission?autoplay=1')
}

// ------------------------------------------------------------------ config

function projectRoot() {
  // Packaged: resources/atlas-config.json records where the ATLAS project lives.
  const cfg = path.join(process.resourcesPath || '', 'atlas-config.json')
  if (app.isPackaged && fs.existsSync(cfg)) {
    try { return JSON.parse(fs.readFileSync(cfg, 'utf8')).projectRoot } catch { /* fall through */ }
  }
  return path.resolve(__dirname, '..')
}

const ROOT = projectRoot()
const PYTHON = path.join(ROOT, 'backend', '.venv', 'Scripts', 'python.exe')

// ------------------------------------------------------------------ helpers

function health(p, timeout = 1500) {
  return new Promise((resolve) => {
    const req = http.get({ host: '127.0.0.1', port: p, path: '/api/health', timeout }, (res) => {
      let body = ''
      res.on('data', (c) => (body += c))
      res.on('end', () => { try { resolve(JSON.parse(body).ok === true) } catch { resolve(false) } })
    })
    req.on('error', () => resolve(false))
    req.on('timeout', () => { req.destroy(); resolve(false) })
  })
}

function portFree(p) {
  return new Promise((resolve) => {
    const s = net.createServer()
    s.once('error', () => resolve(false))
    s.once('listening', () => s.close(() => resolve(true)))
    s.listen(p, '127.0.0.1')
  })
}

function api(method, p, body) {
  return new Promise((resolve, reject) => {
    const data = body ? JSON.stringify(body) : null
    const req = http.request({
      host: '127.0.0.1', port, path: p, method,
      headers: { 'x-atlas-client': 'atlas-web', ...(data ? { 'content-type': 'application/json' } : {}) },
    }, (res) => {
      let out = ''
      res.on('data', (c) => (out += c))
      res.on('end', () => { try { resolve(JSON.parse(out || '{}')) } catch (e) { reject(e) } })
    })
    req.on('error', reject)
    if (data) req.write(data)
    req.end()
  })
}

function setSplash(text) {
  if (splash && !splash.isDestroyed()) splash.webContents.executeJavaScript(`window.setStatus && window.setStatus(${JSON.stringify(text)})`).catch(() => {})
}

// ------------------------------------------------------------------ backend

async function ensureOllama() {
  // The local AI usually starts at Windows login; if it isn't running, start it.
  const up = await new Promise((resolve) => {
    const req = http.get({ host: '127.0.0.1', port: 11434, path: '/api/version', timeout: 1500 }, (res) => { res.resume(); resolve(res.statusCode === 200) })
    req.on('error', () => resolve(false))
    req.on('timeout', () => { req.destroy(); resolve(false) })
  })
  if (up) return
  const exe = path.join(process.env.LOCALAPPDATA || '', 'Programs', 'Ollama', 'ollama app.exe')
  if (fs.existsSync(exe)) spawn(exe, [], { detached: true, stdio: 'ignore', windowsHide: true }).unref()
}

async function startBackend() {
  await ensureOllama()
  // Reuse an ATLAS that is already running (e.g. started from the .bat).
  if (await health(PREFERRED_PORT)) { port = PREFERRED_PORT; return }
  if (!fs.existsSync(PYTHON)) throw new Error(`Python environment not found at ${PYTHON}. Run "Start ATLAS.bat" once to set it up.`)
  port = PREFERRED_PORT
  while (!(await portFree(port)) && port < PREFERRED_PORT + 20) port++

  const logDir = path.join(ROOT, 'data')
  fs.mkdirSync(logDir, { recursive: true })
  logStream = fs.createWriteStream(path.join(logDir, 'desktop-backend.log'), { flags: 'a' })
  backend = spawn(PYTHON, ['-m', 'atlas', 'serve'], {
    cwd: path.join(ROOT, 'backend'),
    env: { ...process.env, ATLAS_PORT: String(port), ATLAS_DESKTOP_NOTIFICATIONS: 'false', PYTHONIOENCODING: 'utf-8' },
    windowsHide: true,
  })
  ownsBackend = true
  backend.stdout.pipe(logStream)
  backend.stderr.pipe(logStream)
  backend.on('exit', (code) => {
    backend = null
    if (!quitting) {
      dialog.showErrorBox('ATLAS stopped', `The ATLAS engine exited unexpectedly (code ${code}). See data/desktop-backend.log.`)
      app.quit()
    }
  })
  const started = Date.now()
  while (Date.now() - started < 60000) {
    if (await health(port)) return
    await new Promise((r) => setTimeout(r, 400))
  }
  throw new Error('The ATLAS engine did not start within 60 seconds. See data/desktop-backend.log.')
}

function stopBackend() {
  if (backend && ownsBackend) {
    try { spawn('taskkill', ['/pid', String(backend.pid), '/t', '/f'], { windowsHide: true }) } catch { /* already gone */ }
  }
}

// ------------------------------------------------------------------ windows

function createSplash() {
  splash = new BrowserWindow({
    width: 420, height: 420, frame: false, transparent: true, resizable: false, alwaysOnTop: true,
    skipTaskbar: true, show: false, icon: ICON, webPreferences: { contextIsolation: true },
  })
  splash.loadFile(path.join(__dirname, 'splash.html'))
  splash.once('ready-to-show', () => splash.show())
}

function createWindow() {
  win = new BrowserWindow({
    width: 1480, height: 940, minWidth: 1100, minHeight: 700, show: false,
    backgroundColor: '#03040b', icon: ICON, title: 'ATLAS',
    titleBarStyle: 'hidden',
    titleBarOverlay: { color: '#00000000', symbolColor: '#8d97c2', height: 64 },
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: true, spellcheck: true },
  })
  win.loadURL(`http://127.0.0.1:${port}/`)

  // Anything that isn't ATLAS itself opens in the user's browser (job ads, Google sign-in...).
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/.test(url)) shell.openExternal(url)
    return { action: 'deny' }
  })
  win.webContents.on('will-navigate', (e, url) => {
    if (!url.startsWith(`http://127.0.0.1:${port}`)) { e.preventDefault(); shell.openExternal(url) }
  })

  win.once('ready-to-show', () => {
    if (splash && !splash.isDestroyed()) splash.close()
    if (!process.argv.includes('--hidden')) { win.show(); win.focus() }
  })
  win.on('close', (e) => {
    if (!quitting) {
      e.preventDefault()
      win.hide()
      if (!app.__trayHintShown) {
        app.__trayHintShown = true
        notify('ATLAS is still running', 'Automations keep working in the background. Use the tray icon to open or quit.')
      }
    }
  })
}

function showWindow(route) {
  if (!win) return
  if (route) win.webContents.executeJavaScript(`window.history.pushState({}, '', ${JSON.stringify(route)}); window.dispatchEvent(new PopStateEvent('popstate'))`).catch(() => {})
  if (win.isMinimized()) win.restore()
  win.show()
  win.focus()
}

// ------------------------------------------------------------------ tray & notifications

function notify(title, body, link) {
  if (!Notification.isSupported()) return
  const n = new Notification({ title, body, icon: ICON, silent: false })
  n.on('click', () => showWindow(link))
  n.show()
}

async function pollNotifications() {
  try {
    const r = await api('GET', '/api/notifications?unread_only=true')
    const fresh = (r.items || []).filter((n) => n.id > lastNotificationId).sort((a, b) => a.id - b.id)
    if (lastNotificationId === 0) {
      // first poll: don't replay old notifications, just remember where we are
      lastNotificationId = Math.max(0, ...(r.items || []).map((n) => n.id))
    } else {
      for (const n of fresh.slice(-3)) notify(n.title, n.body || '', n.link)
      const spoken = fresh.filter((n) => SPOKEN_KINDS.has(n.kind))
      if (spoken.length) {
        const prefs = await voicePrefs()
        if (prefs.speak_alerts !== false) send('speak', spoken.slice(-2).map((n) => `${n.title}. ${n.body || ''}`).join(' '))
      }
      if (fresh.length) lastNotificationId = fresh[fresh.length - 1].id
    }
    if (tray) tray.setToolTip(r.unread ? `ATLAS — ${r.unread} unread` : 'ATLAS')
  } catch { /* backend busy or restarting */ }
}

function buildTray() {
  tray = new Tray(nativeImage.createFromPath(TRAY_ICON))
  tray.setToolTip('ATLAS')
  const startAtLogin = () => app.getLoginItemSettings().openAtLogin
  const menu = () => Menu.buildFromTemplate([
    { label: 'Open ATLAS', click: () => showWindow() },
    { label: 'Talk to ATLAS   (Ctrl+Shift+Space)', click: () => { showWindow(); setTimeout(() => send('voice'), 300) } },
    { label: 'Mission briefing', click: () => showWindow('/mission?autoplay=1') },
    { label: 'Ask ATLAS…', click: () => showWindow('/assistant') },
    { type: 'separator' },
    { label: 'Overview', click: () => showWindow('/') },
    { label: 'Email', click: () => showWindow('/email') },
    { label: 'Career', click: () => showWindow('/career') },
    { label: 'Finance', click: () => showWindow('/finance') },
    { label: 'Tasks & Calendar', click: () => showWindow('/tasks') },
    { type: 'separator' },
    {
      label: 'Send me my briefing now', click: async () => {
        try { await api('POST', '/api/automation/jobs/morning_briefing/run'); await pollNotifications() } catch { /* ignore */ }
      },
    },
    { label: 'Start with Windows', type: 'checkbox', checked: startAtLogin(),
      click: (item) => { app.setLoginItemSettings({ openAtLogin: item.checked, args: ['--hidden'] }); tray.setContextMenu(menu()) } },
    { type: 'separator' },
    { label: 'Update ATLAS (rebuild & reinstall)', click: () => runUpdate() },
    { label: 'Quit ATLAS', click: () => { quitting = true; app.quit() } },
  ])
  tray.setContextMenu(menu())
  tray.on('click', () => showWindow())
}

function runUpdate() {
  const script = path.join(ROOT, 'update-atlas.ps1')
  if (!fs.existsSync(script)) { dialog.showErrorBox('Update', 'update-atlas.ps1 not found in the ATLAS folder.'); return }
  const ok = dialog.showMessageBoxSync({ type: 'question', buttons: ['Update now', 'Cancel'], defaultId: 0, title: 'Update ATLAS',
    message: 'Rebuild ATLAS from its source folder, run the tests and reinstall? ATLAS will restart.' }) === 0
  if (!ok) return
  spawn('powershell', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', script], { cwd: ROOT, detached: true, stdio: 'ignore' }).unref()
  quitting = true
  app.quit()
}

// ------------------------------------------------------------------ lifecycle

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.setAppUserModelId(APP_ID)
  app.on('second-instance', () => showWindow())

  ipcMain.handle('atlas:version', () => app.getVersion())

  app.whenReady().then(async () => {
    createSplash()
    try {
      setSplash('Starting engine…')
      await startBackend()
      setSplash('Loading interface…')
      const own = `http://127.0.0.1:${port}`
      session.defaultSession.setPermissionRequestHandler((wc, permission, cb) => cb(permission === 'media' && wc.getURL().startsWith(own)))
      session.defaultSession.setPermissionCheckHandler((wc, permission) => permission === 'media' && !!wc && wc.getURL().startsWith(own))
      createWindow()
      buildTray()
      globalShortcut.register('CommandOrControl+Shift+Space', () => { showWindow(); setTimeout(() => send('voice'), 250) })
      win.webContents.once('did-finish-load', () => setTimeout(maybeMorningBriefing, 1500))
      setInterval(maybeMorningBriefing, 15 * 60 * 1000)
      await pollNotifications()
      setInterval(pollNotifications, 20000)
    } catch (err) {
      if (splash && !splash.isDestroyed()) splash.close()
      dialog.showErrorBox('ATLAS could not start', String(err.message || err))
      quitting = true
      app.quit()
    }
  })

  app.on('before-quit', () => { quitting = true; globalShortcut.unregisterAll(); stopBackend() })
  app.on('window-all-closed', (e) => { if (!quitting) e.preventDefault() })
}
