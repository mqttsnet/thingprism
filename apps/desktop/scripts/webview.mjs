#!/usr/bin/env node
// WebView test: drive a built desktop app through WebDriver and check what the shell does for the
// page that a browser would do by itself (`main_window` in src-tauri/src/main.rs):
//
//   - a target="_blank" link of the web UI, and window.open() from a click, hand the address to the
//     system's opener, and neither opens a window inside the app nor does nothing (in 0.0.7 and
//     0.0.8 these clicks did nothing);
//   - a mailto: link goes to the system's opener and the page stays where it is;
//   - a target="_blank" link to the app's own server opens in the app window;
//   - downloads land in the Downloads folder, a second one with the same name gets " (1)", and the
//     page is told where each one went.
//
//   node apps/desktop/scripts/webview.mjs <app-binary> [--native-driver <path>]
//
// Linux needs tauri-driver on PATH (cargo install tauri-driver --locked), WebKitWebDriver (package
// webkit2gtk-driver), a display (xvfb-run) and a session bus (dbus-run-session). Windows needs
// msedgedriver of the installed WebView2 runtime's version, which is downloaded unless
// --native-driver names one, and rustc for webview-opener.rs; CI does not run it there yet (see
// apps/desktop/README.md). macOS has no WebDriver for its web view (WKWebView), so the test cannot
// run there.
//
// The app itself is not changed for the test. What it hands to the system's opener is caught in its
// environment: a stand-in comes first on the app's PATH and writes each address to a file instead of
// opening it. On Linux that is `xdg-open`, the first launcher the `open` crate tries; on Windows
// `powershell.exe` (webview-opener.rs), which the `open` crate runs with the address in
// OPEN_RS_TARGET. On Linux the Downloads folder is a temporary one (XDG user-dirs); on Windows it is
// the user's, and the test removes its files afterwards.
import { execFileSync, spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  readlinkSync,
  realpathSync,
  rmSync,
  writeFileSync,
} from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { delimiter, join } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'

const [binary, ...options] = process.argv.slice(2)
if (!binary) {
  console.error('usage: webview.mjs <app-binary> [--native-driver <path>]')
  process.exit(2)
}
const windows = process.platform === 'win32'
if (!windows && process.platform !== 'linux') {
  console.error('WebDriver for the desktop web view exists on Linux and Windows only')
  process.exit(2)
}
// The app as WebDriver starts it, and as its process shows up.
const app = realpathSync(binary)
const nativeDriverOption = options.includes('--native-driver') ? options[options.indexOf('--native-driver') + 1] : null

const port = Number(process.env.THINGPRISM_DESKTOP_PORT ?? 18770)
const base = `http://127.0.0.1:${port}`
const driverPort = Number(process.env.TAURI_DRIVER_PORT ?? 4444)
const driver = `http://127.0.0.1:${driverPort}`
const work = mkdtempSync(join(tmpdir(), 'thingprism-webview-'))
const record = join(work, 'opened.txt')
writeFileSync(record, '')
// Names nobody else uses, also in a Downloads folder that is not ours. No dot: the base name is
// what the shell numbers.
const marker = `thingprism-webview-${randomBytes(4).toString('hex')}`

// The external link in the footer of the setup page, which a new installation opens first.
const FOOTER_LINK = '[data-testid="auth-footer"] a[target="_blank"]'
const WEB_ADDRESS = `https://example.com/${marker}/window-open`
const MAIL_ADDRESS = `mailto:${marker}@example.com`
const OWN_PAGE = `${base}/api/health?from=${marker}`
const ELEMENT = 'element-6066-11e4-a52e-4f735466cecf'

// --- The app's environment --------------------------------------------------------------------

const shims = join(work, 'bin')
mkdirSync(shims)
const pathKey = Object.keys(process.env).find((key) => key.toUpperCase() === 'PATH') ?? 'PATH'
const env = {
  ...process.env,
  [pathKey]: `${shims}${delimiter}${process.env[pathKey] ?? ''}`,
  // The setup page, whose links are clicked: the desktop app itself does not show it.
  THINGPRISM_DEPLOYMENT: 'source',
  THINGPRISM_DESKTOP_PORT: String(port),
  THINGPRISM_DATA_DIR: join(work, 'data'),
}
let downloads
if (windows) {
  execFileSync(
    'rustc',
    ['--edition', '2021', '-O', '-o', join(shims, 'powershell.exe'), fileURLToPath(new URL('webview-opener.rs', import.meta.url))],
    { env: { ...process.env, THINGPRISM_WEBVIEW_OPENED: record }, stdio: 'inherit' },
  )
  downloads = join(homedir(), 'Downloads')
  mkdirSync(downloads, { recursive: true })
} else {
  writeFileSync(join(shims, 'xdg-open'), `#!/bin/sh\nprintf '%s\\n' "$1" >> '${record}'\n`)
  chmodSync(join(shims, 'xdg-open'), 0o755)
  downloads = join(work, 'Downloads')
  mkdirSync(downloads)
  mkdirSync(join(work, 'config'))
  writeFileSync(join(work, 'config', 'user-dirs.dirs'), `XDG_DOWNLOAD_DIR="${downloads}"\n`)
  // Its own settings, web view data and logs too, so that nothing of an earlier run is reused.
  Object.assign(env, {
    XDG_CONFIG_HOME: join(work, 'config'),
    XDG_DATA_HOME: join(work, 'share'),
    XDG_CACHE_HOME: join(work, 'cache'),
  })
}

// --- Helpers ----------------------------------------------------------------------------------

async function waitFor(what, check, seconds) {
  const deadline = Date.now() + seconds * 1000
  while (Date.now() < deadline) {
    const value = await check()
    if (value) return value
    await sleep(250)
  }
  throw new Error(`timed out waiting for ${what}`)
}

/** One W3C WebDriver command, through tauri-driver. */
async function command(method, path, body, seconds = 60) {
  const response = await fetch(driver + path, {
    method,
    headers: body ? { 'content-type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(seconds * 1000),
  })
  const json = await response.json().catch(() => null)
  if (!response.ok) {
    const error = json?.value ?? {}
    throw new Error(`WebDriver ${method} ${path}: ${error.error ?? response.status} ${error.message ?? ''}`.trim())
  }
  return json?.value
}

let session = null
const inSession = (path) => `/session/${session}${path}`
const run = (script, ...args) => command('POST', inSession('/execute/sync'), { script, args })
const currentUrl = () => command('GET', inSession('/url'))
const windowCount = async () => (await command('GET', inSession('/window/handles'))).length

async function find(css) {
  const element = await command('POST', inSession('/element'), { using: 'css selector', value: css })
  return element[ELEMENT]
}

const click = (element) => command('POST', inSession(`/element/${element}/click`), {})

const opened = () => readFileSync(record, 'utf8').split('\n').filter(Boolean)

/** Clicks `element` and expects the system's opener to get `address`, once, and nothing else to change. */
async function expectOpened(what, element, address) {
  const page = new URL(await currentUrl())
  const before = opened().length
  await click(element)
  await waitFor(`${what} to reach the system's opener`, () => opened().length > before, 15)
  // A second hand-over of the same click (the page's own handler and the shell's) would show up now.
  await sleep(1500)
  const added = opened().slice(before)
  if (added.length !== 1 || added[0] !== address) {
    throw new Error(`${what}: expected the system's opener to get ${address} once, it got ${JSON.stringify(added)}`)
  }
  const windowsOpen = await windowCount()
  if (windowsOpen !== 1) throw new Error(`${what}: the app opened a window of its own (${windowsOpen} windows)`)
  const now = new URL(await currentUrl())
  if (now.origin !== page.origin || now.pathname !== page.pathname) {
    throw new Error(`${what}: the app window left ${page.href} for ${now.href}`)
  }
  console.log(`ok: ${what} -> system opener (${address})`)
}

/** Clicks `element` and expects the `index`th download to be saved as `name`, the page told so. */
async function expectDownload(what, element, index, name, content) {
  await click(element)
  const detail = await waitFor(`${what} to finish`, () => run('return window.__webviewTest.downloads[arguments[0]] ?? null', index), 30)
  const expected = join(downloads, name)
  const same = (a, b) => (windows ? a?.toLowerCase() === b.toLowerCase() : a === b)
  if (detail.ok !== true || detail.name !== name || !same(detail.path, expected)) {
    throw new Error(`${what}: the page was told ${JSON.stringify(detail)}, expected ok, ${name}, ${expected}`)
  }
  if (!existsSync(expected)) throw new Error(`${what}: ${expected} does not exist`)
  const saved = readFileSync(expected, 'utf8')
  if (!content(saved)) throw new Error(`${what}: ${expected} holds ${JSON.stringify(saved.slice(0, 200))}`)
  // The web UI shows where it went (apps/web/src/app/downloads/DownloadNotice.vue).
  await waitFor(`the page to say where ${name} went`, () => run('return document.body.innerText.includes(arguments[0])', name), 10)
  console.log(`ok: ${what} -> ${detail.path}, and the page says so`)
}

/** What the test may leave running: the app, and the server it started on `port`. */
function leftovers() {
  const server = `--port ${port} --exit-on-stdin-close`
  if (windows) {
    const script = `Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -eq $env:WEBVIEW_TEST_APP -or ($_.Name -like 'thingprism-server*' -and $_.CommandLine -and $_.CommandLine.Contains($env:WEBVIEW_TEST_SERVER)) } | ForEach-Object { "$($_.ProcessId) $($_.Name)" }`
    const out = execFileSync('powershell', ['-NoProfile', '-Command', script], {
      encoding: 'utf8',
      env: { ...process.env, WEBVIEW_TEST_APP: app, WEBVIEW_TEST_SERVER: server },
    })
    return out
      .split(/\r?\n/)
      .filter((line) => /^\d+ /.test(line))
      .map((line) => ({ pid: Number(line.split(' ')[0]), name: line.slice(line.indexOf(' ') + 1).trim() }))
  }
  const found = []
  for (const pid of readdirSync('/proc').filter((name) => /^\d+$/.test(name))) {
    try {
      const command = readFileSync(`/proc/${pid}/cmdline`, 'utf8').replaceAll('\0', ' ').trim()
      if (readlinkSync(`/proc/${pid}/exe`) === app || (command.includes('thingprism-server') && command.includes(server))) {
        found.push({ pid: Number(pid), name: command })
      }
    } catch {
      // Gone, or not ours to read.
    }
  }
  return found
}

async function healthy() {
  try {
    return (await fetch(`${base}/api/health`, { signal: AbortSignal.timeout(2000) })).ok
  } catch {
    return false
  }
}

// --- The test ---------------------------------------------------------------------------------

let output = ''
let failed = false
const exited = new Set()

/** Starts a program whose output goes to `output`, shown when the test fails. */
function start(name, program, args, childEnv) {
  const child = spawn(program, args, { env: childEnv, stdio: ['ignore', 'pipe', 'pipe'] })
  child.stdout.on('data', (chunk) => (output += chunk))
  child.stderr.on('data', (chunk) => (output += chunk))
  child.on('error', (error) => {
    output += `cannot start ${name}: ${error.message}\n`
    exited.add(name)
  })
  child.on('exit', () => exited.add(name))
  return child
}

async function answers(url) {
  try {
    return (await fetch(url, { signal: AbortSignal.timeout(2000) })).ok
  } catch {
    return false
  }
}

// On Linux tauri-driver starts the app through WebKitWebDriver. On Windows the test starts the app
// itself with the web view's remote debugging on, and msedgedriver attaches to it (the "attach"
// way of learn.microsoft.com/microsoft-edge/webview2/how-to/webdriver): msedgedriver starting the
// app itself, through tauri-driver, failed on the hosted runner with "DevToolsActivePort file
// doesn't exist". The web view also gets a data folder of its own, so that nothing of an earlier
// run of the app (the smoke test) is reused.
const devtools = driverPort + 2
let appProcess = null
let webDriver = null
try {
  if (windows) {
    const nativeDriver = nativeDriverOption ?? (await edgeDriver())
    appProcess = start('the app', app, [], {
      ...env,
      WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: `--remote-debugging-port=${devtools}`,
      WEBVIEW2_USER_DATA_FOLDER: join(work, 'webview2'),
    })
    try {
      await waitFor(
        `the web view to take a debugger on port ${devtools}`,
        async () => {
          if (exited.has('the app')) throw new Error('the app exited')
          return answers(`http://127.0.0.1:${devtools}/json/version`)
        },
        120,
      )
    } catch (error) {
      output += `web view processes:\n${webViewProcesses()}\n`
      throw error
    }
    webDriver = start('msedgedriver', nativeDriver, [`--port=${driverPort}`], process.env)
  } else {
    const args = ['--port', String(driverPort), '--native-port', String(driverPort + 1)]
    if (nativeDriverOption) args.push('--native-driver', nativeDriverOption)
    webDriver = start('tauri-driver', 'tauri-driver', args, env)
  }
  await waitFor(
    'the WebDriver server',
    async () => {
      if (exited.size > 0) throw new Error(`${[...exited].join(', ')} exited`)
      return answers(`${driver}/status`)
    },
    30,
  )
  const capabilities = windows
    ? { browserName: 'webview2', 'ms:edgeOptions': { debuggerAddress: `127.0.0.1:${devtools}` } }
    : { 'tauri:options': { application: app } }
  const created = await command('POST', '/session', { capabilities: { alwaysMatch: capabilities } }, 120)
  session = created.sessionId
  console.log(`WebDriver session with ${created.capabilities?.browserName ?? 'the web view'} ${created.capabilities?.browserVersion ?? ''}`)

  // The shell shows its splash until the server answers, then opens setup (first run).
  await waitFor(
    'the web UI',
    async () => {
      try {
        if (!(await currentUrl()).startsWith(`${base}/`)) return false
        return await run('return document.readyState === "complete" && !!document.querySelector(arguments[0])', FOOTER_LINK)
      } catch {
        return false // navigating
      }
    },
    150,
  )
  console.log(`web UI opened: ${await currentUrl()}`)

  // 1. A real link of the web UI that opens a new tab in a browser.
  const footer = await find(FOOTER_LINK)
  const footerHref = await command('GET', inSession(`/element/${footer}/property/href`))
  await expectOpened('the setup page\'s target="_blank" link', footer, footerHref)

  // What the other checks click on, added to this page: the web UI makes the same calls.
  await run(
    `const [webAddress, mailAddress, ownPage, marker] = arguments
    const box = document.createElement('div')
    box.id = 'webview-test'
    box.style.cssText = 'position:fixed;top:0;left:0;z-index:2147483647;display:flex;flex-direction:column;gap:8px;padding:8px;background:#fff;font:16px sans-serif'
    const add = (tag, id, props) => box.appendChild(Object.assign(document.createElement(tag), { id, textContent: id }, props))
    add('button', 'window-open').addEventListener('click', () => window.open(webAddress))
    add('a', 'mailto', { href: mailAddress })
    add('a', 'own-page', { href: ownPage, target: '_blank' })
    // Like download() in apps/web/src/shared/lib/download.ts (exports, the diagnostics bundle).
    add('a', 'download-url', { href: '/api/health', download: marker + '.json' })
    // Like saveFile() there (recovery codes).
    add('button', 'download-blob').addEventListener('click', () => {
      const url = URL.createObjectURL(new Blob(['ThingPrism ' + marker + '\\n'], { type: 'text/plain' }))
      const link = Object.assign(document.createElement('a'), { href: url, download: marker + '.txt' })
      document.body.append(link)
      link.click()
      link.remove()
    })
    document.body.append(box)
    window.__webviewTest = { downloads: [] }
    window.addEventListener('thingprism:download', (event) => window.__webviewTest.downloads.push(event.detail))`,
    WEB_ADDRESS,
    MAIL_ADDRESS,
    OWN_PAGE,
    marker,
  )

  // 2. window.open() from a click.
  await expectOpened('window.open()', await find('#window-open'), WEB_ADDRESS)
  // 3. A mailto: link.
  await expectOpened('a mailto: link', await find('#mailto'), MAIL_ADDRESS)

  // 4. Downloads: a file from the server twice (the second is numbered), and one made in the page.
  const health = (text) => JSON.parse(text).status === 'ok'
  await expectDownload('a download', await find('#download-url'), 0, `${marker}.json`, health)
  await expectDownload('the same download again', await find('#download-url'), 1, `${marker} (1).json`, health)
  await expectDownload('a file made in the page', await find('#download-blob'), 2, `${marker}.txt`, (text) => text === `ThingPrism ${marker}\n`)

  // 5. A target="_blank" link to the app's own server: it stays in the app window. Last, as it
  // leaves the page.
  const before = opened().length
  await click(await find('#own-page'))
  await waitFor(`the app window to open ${OWN_PAGE}`, async () => (await currentUrl()) === OWN_PAGE, 15)
  if (opened().length !== before) throw new Error(`the app's own page was also handed to the system's opener: ${opened().slice(before)}`)
  const windowsOpen = await windowCount()
  if (windowsOpen !== 1) throw new Error(`the app's own page opened in a window of its own (${windowsOpen} windows)`)
  if (!(await run('return document.body.innerText.includes(\'"status"\')'))) throw new Error(`${OWN_PAGE} did not load`)
  console.log(`ok: a target="_blank" link to the app's own server -> the app window (${OWN_PAGE})`)
} catch (error) {
  failed = true
  console.error(output)
  const log = windows
    ? join(process.env.LOCALAPPDATA ?? '', 'com.mqttsnet.thingprism', 'logs', 'server.log')
    : join(work, 'share', 'com.mqttsnet.thingprism', 'logs', 'server.log')
  if (existsSync(log)) console.error(`--- ${log}\n${readFileSync(log, 'utf8').split('\n').slice(-60).join('\n')}`)
  console.error(`opened: ${JSON.stringify(opened())}`)
  console.error(error)
} finally {
  await stop()
}
if (failed) process.exit(1)
console.log('the shell handled new windows, mail links and downloads as a browser would')
// Do not wait for whatever still holds tauri-driver's output.
process.exit(0)

// --- Clean-up ---------------------------------------------------------------------------------

/**
 * Ends the session and the app (on Linux ending the session closes it; on Windows the test started
 * it), then makes sure that nothing of the test keeps running.
 */
async function stop() {
  if (session) {
    try {
      await command('DELETE', inSession(''), undefined, 30)
    } catch (error) {
      console.error(`cannot end the WebDriver session: ${error.message}`)
    }
  }
  if (windows) {
    for (const child of [webDriver, appProcess]) {
      if (!child?.pid) continue
      try {
        execFileSync('taskkill', ['/F', '/PID', String(child.pid)], { stdio: 'ignore' })
      } catch {
        // It exited already.
      }
    }
  } else {
    webDriver?.kill('SIGTERM')
  }
  // Closing the app closes the server's stdin, and the server stops by itself within its 15 seconds
  // of grace (smoke.mjs checks this).
  const deadline = Date.now() + 45_000
  while (Date.now() < deadline && ((await healthy()) || leftovers().length > 0)) await sleep(500)
  for (const { pid, name } of leftovers()) {
    console.log(`::warning::stopping ${name} (${pid}), left running by the test`)
    try {
      process.kill(pid, 'SIGKILL')
    } catch {
      // It exited meanwhile.
    }
  }
  if (windows) {
    for (const name of readdirSync(downloads).filter((name) => name.startsWith(marker))) {
      rmSync(join(downloads, name), { force: true })
    }
  }
  if (failed) {
    console.error(`kept ${work}`)
    return
  }
  try {
    // The web view's own processes can hold its data folder for a moment after the app is gone.
    rmSync(work, { recursive: true, force: true, maxRetries: 10, retryDelay: 500 })
  } catch (error) {
    console.log(`::warning::cannot remove ${work}: ${error.message}`)
  }
}

/** The command lines of the WebView2 processes, to see what the app's web view was started with. */
function webViewProcesses() {
  try {
    const script = `Get-CimInstance Win32_Process -Filter "Name = 'msedgewebview2.exe'" | Where-Object { $_.CommandLine -notmatch '--type=' } | ForEach-Object { $_.CommandLine }`
    return execFileSync('powershell', ['-NoProfile', '-Command', script], { encoding: 'utf8' }).trim() || '(none)'
  } catch (error) {
    return `cannot list them: ${error.message}`
  }
}

/** msedgedriver of the WebView2 runtime's version (the web view of Windows apps), in `work`. */
async function edgeDriver() {
  const version = webView2Version()
  const preinstalled = process.env.EDGEWEBDRIVER ? join(process.env.EDGEWEBDRIVER, 'msedgedriver.exe') : null
  const versionOf = (exe) => {
    try {
      return /(\d+\.\d+\.\d+\.\d+)/.exec(execFileSync(exe, ['--version'], { encoding: 'utf8' }))?.[1]
    } catch {
      return undefined
    }
  }
  if (preinstalled && existsSync(preinstalled) && versionOf(preinstalled) === version) return preinstalled
  const dir = join(work, 'msedgedriver')
  mkdirSync(dir)
  for (const host of ['https://msedgedriver.microsoft.com', 'https://msedgedriver.azureedge.net']) {
    try {
      const response = await fetch(`${host}/${version}/edgedriver_win64.zip`, { signal: AbortSignal.timeout(120_000) })
      if (!response.ok) {
        console.log(`${host}: HTTP ${response.status} for msedgedriver ${version}`)
        continue
      }
      const zip = join(dir, 'edgedriver_win64.zip')
      writeFileSync(zip, Buffer.from(await response.arrayBuffer()))
      // Windows' own tar reads zip files.
      execFileSync(join(process.env.SystemRoot ?? 'C:\\Windows', 'System32', 'tar.exe'), ['-xf', zip, '-C', dir])
      const exe = join(dir, 'msedgedriver.exe')
      if (existsSync(exe)) {
        console.log(`msedgedriver ${version} from ${host}`)
        return exe
      }
    } catch (error) {
      console.log(`${host}: ${error.message}`)
    }
  }
  // The runner's, if it is for the same major version.
  if (preinstalled && existsSync(preinstalled) && versionOf(preinstalled)?.split('.')[0] === version.split('.')[0]) {
    console.log(`::warning::using ${preinstalled} (${versionOf(preinstalled)}) for WebView2 ${version}`)
    return preinstalled
  }
  throw new Error(`cannot get msedgedriver ${version}; pass --native-driver <msedgedriver.exe>`)
}

function webView2Version() {
  const client = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
  for (const key of [
    `HKLM\\SOFTWARE\\WOW6432Node\\Microsoft\\EdgeUpdate\\Clients\\${client}`,
    `HKCU\\Software\\Microsoft\\EdgeUpdate\\Clients\\${client}`,
  ]) {
    try {
      const out = execFileSync('reg', ['query', key, '/v', 'pv'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] })
      const version = /\bpv\s+REG_SZ\s+(\d+\.\d+\.\d+\.\d+)/.exec(out)?.[1]
      if (version && version !== '0.0.0.0') return version
    } catch {
      // Not installed this way.
    }
  }
  const dir = join(process.env['ProgramFiles(x86)'] ?? 'C:\\Program Files (x86)', 'Microsoft', 'EdgeWebView', 'Application')
  const versions = existsSync(dir) ? readdirSync(dir).filter((name) => /^\d+\.\d+\.\d+\.\d+$/.test(name)) : []
  const newest = versions.sort((a, b) => a.localeCompare(b, 'en', { numeric: true })).at(-1)
  if (!newest) throw new Error('the WebView2 runtime is not installed')
  return newest
}
