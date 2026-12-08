#!/usr/bin/env node
// Smoke-test a built desktop app: start it, wait for the bundled server and the web UI, check the
// first-run state, then kill the app without letting it clean up and make sure its server stops too.
//
//   node apps/desktop/scripts/smoke.mjs <app-binary> [--screenshot file.png]
//
// Linux needs a display (xvfb-run) and a session bus (dbus-run-session). --screenshot uses
// ImageMagick's `import` and is meant for Xvfb.
import { execFileSync, spawn } from 'node:child_process'
import { mkdtempSync } from 'node:fs'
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
const app = spawn(binary, [], {
  env: { ...process.env, THINGPRISM_DESKTOP_PORT: String(port), THINGPRISM_DATA_DIR: dataDir },
  stdio: ['ignore', 'pipe', 'pipe'],
})
app.stdout.on('data', (chunk) => (output += chunk))
app.stderr.on('data', (chunk) => (output += chunk))
app.on('exit', () => (exited = true))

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

  await waitFor('the web UI', alive(() => output.includes('ThingPrism is ready')), 30)
  // Only the window fetches the SPA's bundled assets: this proves it left the splash.
  await waitFor('the window to load the web UI', alive(() => output.includes('"GET /assets/')), 30)
  console.log('web UI opened')

  if (screenshot) {
    await sleep(6000)
    execFileSync('import', ['-window', 'root', screenshot])
    console.log(`screenshot: ${screenshot}`)
  }
} catch (error) {
  console.error(output)
  app.kill('SIGKILL')
  throw error
}

app.kill('SIGKILL')
await waitFor('the server to stop with the app', async () => !(await getJson('/api/health')), 30)
console.log('server stopped after the app was killed')
