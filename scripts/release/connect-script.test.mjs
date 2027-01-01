import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'

import { build, connectScript, programName, TEMPLATE } from './connect-script.mjs'

const VERSION = '9.9.9'
const SUM = 'a'.repeat(64)
const template = readFileSync(TEMPLATE, 'utf8')

/** Both programs as a release has them: a folder `thingprism` with something that says its version. */
function programs(says = VERSION) {
  const dir = mkdtempSync(join(tmpdir(), 'tp-connect-'))
  const app = join(dir, 'src/thingprism')
  mkdirSync(app, { recursive: true })
  writeFileSync(join(app, 'thingprism'), `#!/bin/sh\n[ "$1" = --version ] && echo ${says} && exit\necho "called: $*"\n`)
  chmodSync(join(app, 'thingprism'), 0o755)
  for (const arch of ['x64', 'arm64']) {
    const made = spawnSync('tar', ['-czf', join(dir, programName(VERSION, arch)), '-C', join(dir, 'src'), 'thingprism'])
    assert.equal(made.status, 0, String(made.stderr))
  }
  return dir
}

/** Runs the script as a user of a Linux computer does, with stand-ins for what asks the system and fetches. */
function run(dir, script, args, { arch = 'x86_64', libc = 'glibc 2.36', env = {}, shell = 'sh', cwd, home = mkdtempSync(join(tmpdir(), 'tp-home-')) } = {}) {
  const bin = join(home, 'bin')
  mkdirSync(bin, { recursive: true })
  const tools = {
    uname: `[ "$1" = -s ] && echo Linux || echo ${arch}`,
    getconf: libc ? `echo '${libc}'` : 'exit 1',
    ldd: 'echo "musl libc" >&2; exit 1',
    // The last two arguments of our call are the file and the address.
    curl: `for a in "$@"; do file="$address"; address="$a"; done
echo "$address" >> "${home}/fetched"
cp "${dir}/$(basename "$address")" "$file"`,
  }
  for (const [name, body] of Object.entries(tools)) {
    writeFileSync(join(bin, name), `#!/bin/sh\n${body}\n`)
    chmodSync(join(bin, name), 0o755)
  }
  const done = spawnSync(shell, ['-s', '--', ...args], {
    input: script,
    encoding: 'utf8',
    env: { HOME: home, PATH: `${bin}:/usr/bin:/bin`, LANG: 'en_US.UTF-8', ...env },
    cwd,
    detached: true, // no terminal to ask at
  })
  const fetched = existsSync(join(home, 'fetched')) ? readFileSync(join(home, 'fetched'), 'utf8').trim() : ''
  const apps = join(home, '.thingprism/app')
  return { ...done, home, fetched, apps: existsSync(apps) ? readdirSync(apps).sort() : [] }
}

test('nothing is left to fill in, and nothing may be missing', () => {
  const text = connectScript(template, VERSION, { x64: SUM, arm64: SUM })
  assert.doesNotMatch(text, /@[A-Z0-9_]+@/)
  assert.throws(() => connectScript(template, VERSION, { x64: SUM }), /no checksum for linux-arm64/)
  assert.throws(() => connectScript(template, VERSION, { x64: SUM, arm64: '' }), /no checksum/)
  assert.throws(() => connectScript(template, '', { x64: SUM, arm64: SUM }), /not a version/)
  assert.throws(() => connectScript(template.replace('@SHA256_X64@', ''), VERSION, { x64: SUM, arm64: SUM }), /no place/)
  assert.throws(() => build(mkdtempSync(join(tmpdir(), 'tp-none-')), VERSION), /ENOENT/)
})

for (const shell of ['sh', 'dash'].filter((name) => spawnSync(name, ['-c', 'true']).status === 0)) {
  test(`it installs and connects (${shell})`, () => {
    const dir = programs()
    const done = run(dir, build(dir, VERSION), ['https://s.example/connect#AAAA', '--yes'], { shell })
    assert.equal(done.status, 0, done.stderr)
    assert.match(done.stdout, /called: connect https:\/\/s\.example\/connect#AAAA --yes/)
    const address = `https://github.com/mqttsnet/thingprism/releases/download/v${VERSION}`
    assert.equal(done.fetched, `${address}/${programName(VERSION, 'x64')}`)
    assert.deepEqual(done.apps, [VERSION, 'current'])
    const named = spawnSync(join(done.home, '.local/bin/thingprism'), ['--version'], { encoding: 'utf8' })
    assert.equal(named.stdout.trim(), VERSION)
  })
}

for (const shell of ['sh', 'dash', 'bash'].filter((name) => spawnSync(name, ['-c', 'true']).status === 0)) {
  test(`without a terminal the program is still asked to connect, and says what it needs (${shell})`, () => {
    const dir = programs()
    const done = run(dir, build(dir, VERSION), ['https://s.example/connect#AAAA'], { shell })
    assert.equal(done.status, 0, done.stderr)
    assert.match(done.stdout, /called: connect https:\/\/s\.example\/connect#AAAA\n/)
  })
}

test('the file is for the processor, and may come from a mirror', () => {
  const dir = programs()
  const env = { THINGPRISM_MIRROR: 'https://mirror.example/tp' }
  const done = run(dir, build(dir, VERSION), ['x', '--yes'], { arch: 'aarch64', env })
  assert.equal(done.fetched, `https://mirror.example/tp/${programName(VERSION, 'arm64')}`)
  assert.equal(done.status, 0, done.stderr)
})

test('a program of the same name that is not ours stays', () => {
  const dir = programs()
  const home = mkdtempSync(join(tmpdir(), 'tp-home-'))
  const named = join(home, '.local/bin/thingprism')
  mkdirSync(join(home, '.local/bin'), { recursive: true })
  writeFileSync(named, 'mine')
  const done = run(dir, build(dir, VERSION), ['x', '--yes'], { home })
  assert.equal(done.status, 0, done.stderr)
  assert.equal(readFileSync(named, 'utf8'), 'mine')
  assert.match(done.stderr, /was left alone\. This one is .*app\/current\/thingprism/)
  assert.match(done.stdout, /called: connect x --yes/)
  assert.doesNotMatch(done.stderr, /export PATH/)
})

test('again is no harm, and ours is renewed', () => {
  const dir = programs()
  const first = run(dir, build(dir, VERSION), ['x', '--yes'])
  const again = run(dir, build(dir, VERSION), ['x', '--yes'], { home: first.home })
  assert.equal(again.status, 0, again.stderr)
  assert.doesNotMatch(again.stderr, /left alone/)
})

test('it says how the program is found by its name', () => {
  const dir = programs()
  const script = build(dir, VERSION)
  const first = run(dir, script, ['x', '--yes'])
  assert.match(first.stderr, /add it to ~\/\.profile to keep it:\n {2}export PATH="\$HOME\/\.local\/bin:\$PATH"/)
  const home = mkdtempSync(join(tmpdir(), 'tp-home-'))
  writeFileSync(join(home, '.profile'), 'if [ -d "$HOME/.local/bin" ] ; then PATH="$HOME/.local/bin:$PATH"; fi\n')
  assert.match(run(dir, script, ['x', '--yes'], { home }).stderr, /after you have signed in again/)
  const there = mkdtempSync(join(tmpdir(), 'tp-home-'))
  const done = run(dir, script, ['x', '--yes'], { home: there, env: { PATH: `${there}/bin:${there}/.local/bin:/usr/bin:/bin` } })
  assert.doesNotMatch(done.stderr, /export PATH/)
})

test('where GitHub cannot be opened it says how to use a mirror', () => {
  const dir = programs()
  const script = build(dir, VERSION)
  const done = run(mkdtempSync(join(tmpdir(), 'tp-none-')), script, ['x', '--yes'])
  assert.equal(done.status, 1)
  assert.match(done.stderr, new RegExp(`THINGPRISM_MIRROR=.* sh .*${programName(VERSION, 'x64')}`))
  assert.deepEqual(done.apps, [])
})

test('the file may have been copied there by hand, and is checked all the same', () => {
  const dir = programs()
  const script = build(dir, VERSION)
  for (const from of [dir, '.']) {
    const done = run(dir, script, ['x', '--yes'], { env: { THINGPRISM_FROM: from }, cwd: dir })
    assert.equal(done.status, 0, done.stderr)
    assert.equal(done.fetched, '', 'nothing is fetched')
    assert.match(done.stdout, /called: connect x --yes/)
  }
  assert.match(run(dir, script, ['--update'], { env: { THINGPRISM_FROM: dir } }).stdout, /called: update --done/)

  const empty = mkdtempSync(join(tmpdir(), 'tp-none-'))
  const missing = run(dir, script, ['x', '--yes'], { arch: 'aarch64', env: { THINGPRISM_FROM: empty } })
  assert.equal(missing.status, 1)
  assert.match(missing.stderr, new RegExp(`no ${programName(VERSION, 'arm64')} in the folder`), 'it names the one for its processor')
  writeFileSync(join(empty, programName(VERSION, 'x64')), 'something else')
  const other = run(dir, script, ['x', '--yes'], { env: { THINGPRISM_FROM: empty } })
  assert.match(other.stderr, /not what was published/)
  for (const done of [missing, other]) {
    assert.equal(done.fetched, '')
    assert.equal(existsSync(join(done.home, '.thingprism')), false, 'nothing is left behind')
  }
})

test('an update puts the version in place and hands over to it', () => {
  const dir = programs()
  const done = run(dir, build(dir, VERSION), ['--update'])
  assert.match(done.stdout, /called: update --done/)
})

test('another file than the published one is not installed', () => {
  const dir = programs()
  const script = build(dir, VERSION)
  writeFileSync(join(dir, programName(VERSION, 'x64')), 'something else')
  const done = run(dir, script, ['x', '--yes'])
  assert.equal(done.status, 1)
  assert.match(done.stderr, /not what was published/)
  assert.deepEqual(done.apps, [], 'nothing is left behind')
  assert.equal(existsSync(join(done.home, '.thingprism')), false)
  assert.equal(existsSync(join(done.home, '.local/bin/thingprism')), false)
})

test('a program that does not run there is not installed', () => {
  const dir = programs('something else')
  const done = run(dir, build(dir, VERSION), ['x', '--yes'])
  assert.equal(done.status, 1)
  assert.deepEqual(done.apps, [])
})

for (const [what, options, words] of [
  ['an old system', { libc: 'glibc 2.27' }, /too old.*2\.27/],
  ['another C library', { libc: '' }, /no glibc/],
  ['another processor', { arch: 'riscv64' }, /riscv64/],
]) {
  test(`${what} is told before anything is fetched`, () => {
    const dir = programs()
    const done = run(dir, build(dir, VERSION), ['x'], options)
    assert.equal(done.status, 1)
    assert.match(done.stderr, words)
    assert.equal(done.fetched, '')
    assert.deepEqual(done.apps, [])
  })
}

test('without a link it says so, and in the language of the terminal', () => {
  const dir = programs()
  assert.match(run(dir, build(dir, VERSION), []).stderr, /The link is missing/)
  assert.match(run(dir, build(dir, VERSION), [], { env: { LANG: 'zh_CN.UTF-8' } }).stderr, /链接/)
})

test('half a script does nothing', () => {
  const dir = programs()
  const script = build(dir, VERSION)
  const done = run(dir, script.slice(0, script.lastIndexOf('main "$@"')), ['x', '--yes'])
  assert.equal(done.fetched, '')
  assert.deepEqual(done.apps, [])
})
