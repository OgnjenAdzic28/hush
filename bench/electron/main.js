// An Electron app for the live web tests: a long scrolling list, a text
// field, a button and a key log. It opens without activating, behind the
// window whose id `--under=` gives (so it never shows in front of the
// person using the Mac), and writes every input its page receives to a log,
// with whether the page had focus, was visible and was drawing frames, so a
// test can prove what reached a Chromium window in the background.
const { app, BrowserWindow, ipcMain } = require('electron')
const fs = require('fs')
const logPath = process.argv.find(a => a.startsWith('--log='))?.slice(6) ?? '/tmp/hush-web.log'
fs.writeFileSync(logPath, '')
const under = process.argv.find(a => a.startsWith('--under='))?.slice(8)
const log = line => fs.appendFileSync(logPath, line + '\n')
app.on('did-become-active', () => log('ACTIVATED'))
app.whenReady().then(() => {
  const window = new BrowserWindow({
    width: 700, height: 520, x: 240, y: 160, show: false, title: 'Hush Web',
    webPreferences: { nodeIntegration: true, contextIsolation: false },
  })
  ipcMain.on('log', (_event, line) => log(line))
  window.loadFile('index.html')
  // `--second` opens another window of the same page, for tests of an app
  // with two.
  if (process.argv.includes('--second')) {
    const second = new BrowserWindow({
      width: 500, height: 400, x: 300, y: 220, show: false, title: 'Hush Web 2',
      webPreferences: { nodeIntegration: true, contextIsolation: false },
    })
    second.loadFile('index.html')
    second.once('ready-to-show', () => {
      second.setTitle('Hush Web 2')
      if (under) second.moveAbove(`window:${under}:0`)
      else second.showInactive()
      log('second shown')
    })
    second.on('page-title-updated', event => event.preventDefault())
  }
  window.once('ready-to-show', () => {
    // Ordered just above the window given, which is behind the user's:
    // `showInactive` alone would put it in front of everything.
    if (under) window.moveAbove(`window:${under}:0`)
    else window.showInactive()
    log('shown')
  })
})
app.on('window-all-closed', () => app.quit())
