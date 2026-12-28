#!/usr/bin/env node
// Update a running older build to a new one with the in-app updater, and check that the new version
// runs on the same data (apps/desktop/src-tauri/src/update.rs).
//
//   node apps/desktop/scripts/update-smoke.mjs <installed.AppImage> <new.AppImage> <new version>
//
// The installed AppImage must be built to look for updates at http://127.0.0.1:18790/ (desktop.yml
// builds such an older copy, as version 0.0.0). This script serves the new AppImage there with the
// manifest a release publishes for it, latest-linux-x86_64-appimage.json, starts the installed app
// with a temporary data folder, finishes first-run setup, then opens the app again with --update,
// as a user can: the running app downloads the package, checks its signature, stops its server,
// replaces the AppImage and starts the new version. Run it under xvfb-run and dbus-run-session.
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { createReadStream, mkdtempSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { createServer } from 'node:http'
import { tmpdir } from 'node:os'
import { basename, join } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'

const [installed, update, version] = process.argv.slice(2)
if (!installed || !update || !version) {
  console.error('usage: update-smoke.mjs <installed.AppImage> <new.AppImage> <new version>')
  process.exit(2)
}
const UPDATES = 18790
const port = Number(process.env.THINGPRISM_DESKTOP_PORT ?? 18760)
const base = `http://127.0.0.1:${port}`
const dataDir = mkdtempSync(join(tmpdir(), 'thingprism-update-'))
// As "source" the server asks for its setup with the token, which this script does; the desktop app lets its
// owner in by itself (scripts/smoke.mjs looks at that).
const env = { ...process.env, THINGPRISM_DEPLOYMENT: 'source', THINGPRISM_DESKTOP_PORT: String(port), THINGPRISM_DATA_DIR: dataDir }

// --- the release, as the app downloads it ----------------------------------------------------------
const file = basename(update)
const manifest = JSON.stringify({
  version,
  notes: `ThingPrism ${version}`,
  pub_date: new Date().toISOString(),
  platforms: {
    'linux-x86_64-appimage': {
      signature: readFileSync(`${update}.sig`, 'utf8').trim(),
      url: `http://127.0.0.1:${UPDATES}/${encodeURIComponent(file)}`,
    },
  },
})
const requests = []
const server = createServer((request, response) => {
  requests.push(`${request.method} ${request.url}`)
  if (request.url === '/latest-linux-x86_64-appimage.json') {
    response.writeHead(200, { 'Content-Type': 'application/json' }).end(manifest)
  } else if (request.url === `/${encodeURIComponent(file)}`) {
    response.writeHead(200, { 'Content-Type': 'application/octet-stream', 'Content-Length': statSync(update).size })
    createReadStream(update).pipe(response)
  } else {
    response.writeHead(404).end()
  }
})
await new Promise((resolve) => server.listen(UPDATES, '127.0.0.1', resolve))

// --- helpers ---------------------------------------------------------------------------------------
let output = ''
function start(args = []) {
  const child = spawn(installed, args, { env, stdio: ['ignore', 'pipe', 'pipe'] })
  child.stdout.on('data', (chunk) => (output += chunk))
  child.stderr.on('data', (chunk) => (output += chunk))
  return child
}

async function getJson(path) {
  try {
    const response = await fetch(base + path)
    return response.ok ? await response.json() : null
  } catch {
    return null
  }
}

async function waitFor(what, check, seconds) {
  const deadline = Date.now() + seconds * 1000
  while (Date.now() < deadline) {
    const value = await check()
    if (value) return value
    await sleep(500)
  }
  throw new Error(`timed out waiting for ${what}`)
}

const sha256 = (path) => createHash('sha256').update(readFileSync(path)).digest('hex')
const ready = (v) => output.includes(`ThingPrism is ready at ${base}/ (version ${v})`)

/** The app's processes (the AppImage runtime and the shell) or its server's, by program name. */
function processes(which) {
  const marker = `--port ${port} --exit-on-stdin-close`
  return readdirSync('/proc')
    .filter((pid) => /^\d+$/.test(pid) && Number(pid) !== process.pid)
    .filter((pid) => {
      try {
        const argv = readFileSync(`/proc/${pid}/cmdline`, 'utf8').split('\0')
        if (which === 'server') return argv[0].includes('thingprism-server') && argv.join(' ').includes(marker)
        return argv[0] === installed || basename(argv[0]) === 'thingprism-desktop'
      } catch {
        return false
      }
    })
    .map(Number)
}

function kill(pids) {
  for (const pid of pids) {
    try {
      process.kill(pid, 'SIGKILL')
    } catch {
      // Gone meanwhile.
    }
  }
}

// --- the test --------------------------------------------------------------------------------------
const before = sha256(installed)
try {
  const old = start()
  const health = await waitFor('the older build\'s server', () => getJson('/api/health'), 120)
  await waitFor('the older build\'s window', async () => output.includes('ThingPrism is ready'), 60)
  const from = /ThingPrism is ready at \S+ \(version ([^)]+)\)/.exec(output)?.[1]
  console.log(`installed: ThingPrism ${from}, server ${health.version}`)
  if (from === version) throw new Error(`the installed build is already ${version}`)

  // Data to keep: the owner account of first-run setup.
  const token = readFileSync(join(dataDir, 'setup-token'), 'utf8').trim()
  const setup = await fetch(`${base}/api/setup`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ setup_token: token, email: 'owner@example.com', display_name: 'Owner', password: 'update-test-password' }),
  })
  if (!setup.ok) throw new Error(`setup failed: HTTP ${setup.status} ${await setup.text()}`)
  console.log('first-run setup done')

  // A second start hands its arguments to the running app and exits.
  const second = start(['--update'])
  await waitFor('the second start to hand over and exit', async () => second.exitCode !== null, 30)
  await waitFor(`the update to ${version}`, async () => output.includes(`[update] installed ${version}; restarting`), 240)
  await waitFor('the older build to exit', async () => old.exitCode !== null || old.signalCode !== null, 30)
  await waitFor(`ThingPrism ${version} to open`, async () => ready(version) && (await getJson('/api/health')), 120)
  await waitFor('the new version to say where it came from', async () => output.includes(`[update] updated from ${from} to ${version}`), 30)

  const order = ['[update] installing', 'server exited', '[update] the server stopped; installing', `[update] installed ${version}`]
  const at = order.map((line) => output.indexOf(line))
  if (at.some((i) => i < 0) || at.some((i, n) => n > 0 && i < at[n - 1])) {
    throw new Error(`expected, in this order: ${order.join(' → ')}`)
  }
  console.log('the server stopped before the AppImage was replaced')

  const after = sha256(installed)
  if (after !== sha256(update)) throw new Error(`the installed AppImage (${after}) is not the new one`)
  if (after === before) throw new Error('the installed AppImage did not change')
  console.log(`the installed AppImage is now the new one (${after.slice(0, 12)}…)`)

  if (!requests.includes('GET /latest-linux-x86_64-appimage.json') || !requests.includes(`GET /${encodeURIComponent(file)}`)) {
    throw new Error(`the app did not ask for its manifest and package: ${requests.join(', ')}`)
  }
  const kept = await getJson('/api/setup')
  if (kept?.required !== false) throw new Error(`the new version lost the data: setup is ${JSON.stringify(kept)}`)
  console.log(`ThingPrism ${version} runs on the same data folder: setup stays done`)
} catch (error) {
  console.error(output)
  console.error(`update server requests: ${requests.join(', ') || 'none'}`)
  kill([...processes('app'), ...processes('server')])
  server.close()
  throw error
}

// As in smoke.mjs: once the app is gone, its server must stop by itself.
kill(processes('app'))
try {
  await waitFor('the server to stop with the app', async () => processes('server').length === 0, 30)
} finally {
  kill(processes('server'))
  server.close()
}
console.log('update test passed')
