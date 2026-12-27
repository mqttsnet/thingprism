#!/usr/bin/env node
// Freeze the ThingPrism server and the built web UI into one folder for the desktop app.
//
//   node apps/desktop/scripts/build-sidecar.mjs [--skip-web]
//
// Output: apps/desktop/src-tauri/binaries/server/, which tauri.conf.json carries as a resource. Needs uv.
// Set UV_PYTHON to pick the interpreter; PyInstaller needs a CPython built with a shared libpython.
import { execFileSync } from 'node:child_process'
import { cpSync, rmSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const desktop = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const root = resolve(desktop, '../..')
const work = join(desktop, '.build')
const windows = process.platform === 'win32'
const exe = windows ? '.exe' : ''

function run(command, args, options = {}) {
  console.log(`$ ${command} ${args.join(' ')}`)
  execFileSync(command, args, { stdio: 'inherit', cwd: root, ...options })
}

if (!process.argv.includes('--skip-web')) {
  // pnpm is a .cmd shim on Windows, which needs a shell; these arguments contain no spaces.
  run('pnpm', ['--filter', '@thingprism/web', 'build'], { shell: windows })
}

const venv = join(work, 'venv')
const env = {
  ...process.env,
  UV_PROJECT_ENVIRONMENT: venv,
  THINGPRISM_SIDECAR_WEB_DIST: join(root, 'apps/web/dist'),
}
if (process.platform === 'darwin') {
  // cryptography publishes macOS wheels for arm64 only, so on Intel Macs uv builds it from source,
  // which links Homebrew's libssl.3.dylib. PyInstaller then bundles that library and Python's own
  // libssl.3.dylib under one name, keeps only one, and cryptography fails to load against Python's
  // older OpenSSL. Link OpenSSL statically instead, as the published wheels do.
  env.OPENSSL_STATIC ??= '1'
}
run('uv', ['sync', '--project', 'server', '--frozen', '--no-dev', '--group', 'desktop', '--no-editable'], { env })
run(
  join(venv, windows ? 'Scripts/pyinstaller.exe' : 'bin/pyinstaller'),
  [
    '--noconfirm',
    '--clean',
    '--log-level',
    'WARN',
    '--distpath',
    join(work, 'dist'),
    '--workpath',
    join(work, 'pyinstaller'),
    join(desktop, 'sidecar/thingprism-server.spec'),
  ],
  { env },
)

const built = join(work, 'dist/thingprism-server')
run(join(built, `thingprism-server${exe}`), ['--version'])
run(join(built, `thingprism-server${exe}`), ['--check-bundle'])
const target = join(desktop, 'src-tauri/binaries/server')
rmSync(target, { recursive: true, force: true })
cpSync(built, target, { recursive: true, verbatimSymlinks: true })
console.log(`sidecar: ${target}`)
