#!/usr/bin/env node
// Smoke-test a built desktop app: start it, wait for the bundled server and the web UI, check the
// first-run state, then kill the app without letting it clean up and make sure its server process
// exits too: one left behind would keep the database open.
//
//   node apps/desktop/scripts/smoke.mjs <app-binary> [--screenshot file.png]
//
// Linux needs a display (xvfb-run) and a session bus (dbus-run-session). --screenshot uses
// ImageMagick's `import` and is meant for Xvfb.
import { execFileSync, spawn } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, readdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'

const [binary, ...options] = process.argv.slice(2)
if (!binary) {
  console.error('usage: smoke.mjs <app-binary> [--screenshot file.png]')
  process.exit(2)
}
const screenshot = options.includes('--screenshot') ? options[options.indexOf('--screenshot') + 1] : null
const port = Number(process.env.THINGPRISM_DESKTOP_PORT ?? 18760)
const base = `http://127.0.0.1:${port}`
const dataDir = mkdtempSync(join(tmpdir(), 'thingprism-desktop-'))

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

let output = ''
let exited = false
// As "source" the server asks for its setup with the token, which gives this script a session to look around
// with. The desktop app itself lets its owner in without one: that is looked at last.
const app = spawn(binary, [], {
  env: { ...process.env, THINGPRISM_DEPLOYMENT: 'source', THINGPRISM_DESKTOP_PORT: String(port), THINGPRISM_DATA_DIR: dataDir },
  stdio: ['ignore', 'pipe', 'pipe'],
})
app.stdout.on('data', (chunk) => (output += chunk))
app.stderr.on('data', (chunk) => (output += chunk))
app.on('exit', () => (exited = true))

// The server's process, found by the arguments the shell starts it with.
function serverProcesses() {
  const marker = `--port ${port} --exit-on-stdin-close`
  const ours = (command) => command.includes('thingprism-server') && command.includes(marker)
  if (process.platform === 'linux') {
    return readdirSync('/proc')
      .filter((pid) => /^\d+$/.test(pid))
      .filter((pid) => {
        try {
          return ours(readFileSync(`/proc/${pid}/cmdline`, 'utf8').replaceAll('\0', ' '))
        } catch {
          return false
        }
      })
      .map(Number)
  }
  if (process.platform === 'win32') {
    const script = `Get-CimInstance Win32_Process -Filter "Name LIKE 'thingprism-server%'" | Where-Object { $_.CommandLine -like '*${marker}*' } | ForEach-Object { $_.ProcessId }`
    const out = execFileSync('powershell', ['-NoProfile', '-Command', script], { encoding: 'utf8' })
    return out.split(/\s+/).filter(Boolean).map(Number)
  }
  const out = execFileSync('ps', ['-axo', 'pid=,command='], { encoding: 'utf8' })
  return out
    .split('\n')
    .filter(ours)
    .map((line) => Number(line.trim().split(/\s+/)[0]))
}

/** Every cookie of an answer. Debian's own Node (18) has no `getSetCookie` and joins them with commas, which
 * also stand in their dates. */
function setCookies(headers) {
  if (headers.getSetCookie) return headers.getSetCookie()
  return (headers.get('set-cookie') ?? '').split(/,\s*(?=[^;,=\s]+=)/).filter(Boolean)
}

/** Finishes the first-run setup and returns the ids of the AI vendors the server offers. */
async function vendors() {
  const send = async (path, init) => {
    const response = await fetch(base + path, init)
    if (!response.ok) throw new Error(`${path} answered ${response.status}: ${await response.text()}`)
    return response
  }
  const made = await send('/api/setup', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      email: 'smoke@example.test',
      display_name: 'Smoke test',
      password: 'smoke-test-password',
      setup_token: readFileSync(join(dataDir, 'setup-token'), 'utf8').trim(),
    }),
  })
  const headers = { cookie: setCookies(made.headers).map((cookie) => cookie.split(';')[0]).join('; ') }
  const [workspace] = await (await send('/api/workspaces', { headers })).json()
  // Other apps are given this address: it has to be where the server really listens.
  const gateway = await (await send(`/api/workspaces/${workspace.id}/gateway`, { headers })).json()
  if (gateway.addresses.local !== base) throw new Error(`the gateway names ${gateway.addresses.local}, the server is at ${base}`)
  const providers = await (await send(`/api/workspaces/${workspace.id}/providers`, { headers })).json()
  return providers.map((provider) => provider.id)
}

const alive = (check) => async () => {
  if (exited) throw new Error('the app exited early')
  if (output.includes('server exited')) throw new Error('the bundled server exited')
  return check()
}

try {
  const health = await waitFor('the bundled server', alive(() => getJson('/api/health')), 120)
  console.log(`server: ${health.version} on ${health.database}, schema ${health.schema_revision}`)

  const setup = await getJson('/api/setup')
  if (!setup?.required) throw new Error(`expected first-run setup, got ${JSON.stringify(setup)}`)
  console.log('first-run setup is pending')

  // The shell says it is ready once its window exists. A first WebView2 start can be slow: under a
  // second on the windows-2025 runner image of 2026-12-07, 16 s and then over 30 s on the one of
  // 2026-12-13.
  await waitFor('the web UI', alive(() => output.includes('ThingPrism is ready')), 120)
  // Only the window fetches the SPA's bundled assets: this proves it left the splash.
  await waitFor('the window to load the web UI', alive(() => output.includes('"GET /assets/')), 60)
  console.log('web UI opened')
  // The pages' permissions for the shell's commands (src-tauri/src/grants.rs) are granted at start.
  const refused = /the pages have no .*/.exec(output)
  if (refused) throw new Error(`the shell did not let the web UI use a part of it: ${refused[0]}`)

  if (screenshot) {
    await sleep(6000)
    execFileSync('import', ['-window', 'root', screenshot])
    console.log(`screenshot: ${screenshot}`)
  }

  // Vendors are found in their folder while the server runs, not imported by name, so a build can
  // lose them without any other sign than an empty list.
  const found = await vendors()
  if (!found.includes('codex') || !found.includes('openai')) throw new Error(`vendors are missing from the build: ${found}`)
  console.log(`first-run setup works, ${found.length} vendors are there`)
} catch (error) {
  console.error(output)
  app.kill('SIGKILL')
  throw error
}

app.kill('SIGKILL')
await waitFor('the server to stop with the app', async () => !(await getJson('/api/health')), 30)
try {
  await waitFor('the server process to exit', async () => serverProcesses().length === 0, 30)
} catch (error) {
  const left = serverProcesses()
  console.error(`server process still running after the app was killed: ${left.join(', ')}`)
  // Do not leave it behind: it holds this script's output open and the CI step would never end.
  for (const pid of left) {
    try {
      process.kill(pid, 'SIGKILL')
    } catch {
      // It exited meanwhile.
    }
  }
  throw error
}
console.log('server stopped after the app was killed')
// The server exits by itself when its shutdown hangs, and leaves its threads' stacks behind.
const report = join(dataDir, 'shutdown-timeout.txt')
if (existsSync(report)) {
  console.log("::warning::the server's shutdown hung; it exited after its grace period")
  console.log(readFileSync(report, 'utf8'))
}

// The first start as people have it: no registration, no token, straight to the overview.
{
  const fresh = mkdtempSync(join(tmpdir(), 'thingprism-first-'))
  let said = ''
  const first = spawn(binary, [], {
    env: { ...process.env, THINGPRISM_DESKTOP_PORT: String(port), THINGPRISM_DATA_DIR: fresh },
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  first.stdout.on('data', (chunk) => (said += chunk))
  first.stderr.on('data', (chunk) => (said += chunk))
  try {
    await waitFor(
      'the window to be let in and load the overview',
      async () =>
        /"GET \/api\/shell\/enter\S* HTTP\/1\.1" 303\b/.test(said) &&
        /"GET \/api\/workspaces\/[^/\s]+\/activity\S* HTTP\/1\.1" 200\b/.test(said),
      120,
    )
    if ((await getJson('/api/setup'))?.required !== false) throw new Error('the server still asks for its setup')
    if (existsSync(join(fresh, 'setup-token'))) throw new Error('the setup token was left behind')
    const stranger = await fetch(`${base}/api/auth/me`)
    if (stranger.status !== 401) throw new Error(`somebody without the app was let in: ${stranger.status}`)
    console.log('first start: let in without asking, and nobody else')
  } catch (error) {
    console.error(said)
    throw error
  } finally {
    first.kill('SIGKILL')
  }
  await waitFor('the server to stop with the app', async () => !(await getJson('/api/health')), 30)
}
