// node --test scripts/release/*.test.mjs
import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'

import { build as connectScript } from './connect-script.mjs'
import { bundles, check, CONNECT, kinds, msiSupported, notes, stage, TARGETS, updates } from './desktop-assets.mjs'

// What Tauri 2 writes under target/release/bundle for each target, with the update key set
// (createUpdaterArtifacts: every updatable bundle gets a .sig, deb and rpm included).
const BUILT = {
  'macos-aarch64': ['dmg/ThingPrism_1.2.3_aarch64.dmg', 'macos/ThingPrism.app.tar.gz', 'macos/ThingPrism.app.tar.gz.sig'],
  'macos-x64': ['dmg/ThingPrism_1.2.3_x64.dmg', 'macos/ThingPrism.app.tar.gz', 'macos/ThingPrism.app.tar.gz.sig'],
  'windows-x64': [
    'nsis/ThingPrism_1.2.3_x64-setup.exe',
    'nsis/ThingPrism_1.2.3_x64-setup.exe.sig',
    'msi/ThingPrism_1.2.3_x64_en-US.msi',
    'msi/ThingPrism_1.2.3_x64_en-US.msi.sig',
  ],
  'linux-x64': [
    'deb/ThingPrism_1.2.3_amd64.deb',
    'deb/ThingPrism_1.2.3_amd64.deb.sig',
    'rpm/ThingPrism-1.2.3-1.x86_64.rpm',
    'rpm/ThingPrism-1.2.3-1.x86_64.rpm.sig',
    'appimage/ThingPrism_1.2.3_amd64.AppImage',
    'appimage/ThingPrism_1.2.3_amd64.AppImage.sig',
  ],
  'linux-arm64': [
    'deb/ThingPrism_1.2.3_arm64.deb',
    'rpm/ThingPrism-1.2.3-1.aarch64.rpm',
    'appimage/ThingPrism_1.2.3_aarch64.AppImage',
    'appimage/ThingPrism_1.2.3_aarch64.AppImage.sig',
  ],
  // What the headless job of the Desktop workflow puts into a folder of its own.
  'headless-x64': ['ThingPrism_1.2.3_linux-x64.tar.gz'],
  'headless-arm64': ['ThingPrism_1.2.3_linux-arm64.tar.gz'],
  // What apps/mobile/scripts/build-{ios,android}.sh write to apps/mobile/build.
  ios: ['ThingPrism-1.2.3-ios-unsigned.ipa'],
  android: ['ThingPrism-1.2.3-android.apk'],
}

function tree(paths) {
  const dir = mkdtempSync(join(tmpdir(), 'desktop-assets-'))
  for (const path of paths) {
    mkdirSync(join(dir, path, '..'), { recursive: true })
    writeFileSync(join(dir, path), path)
  }
  return dir
}

function staged(version = '1.2.3', built = BUILT) {
  const out = mkdtempSync(join(tmpdir(), 'release-'))
  for (const [name, paths] of Object.entries(built)) {
    if (!(name in TARGETS)) continue
    const target = mkdtempSync(join(tmpdir(), `${name}-`))
    stage(name, tree(paths), target, version)
    for (const file of readdirSync(target)) writeFileSync(join(out, file), file)
  }
  return out
}

test('every target has its built files', () => {
  assert.deepEqual(Object.keys(BUILT), Object.keys(TARGETS))
})

test('bundles: what tauri build is asked for', () => {
  assert.equal(bundles('macos-aarch64', '1.2.3'), 'app,dmg')
  assert.equal(bundles('windows-x64', '1.2.3'), 'nsis,msi')
  assert.equal(bundles('linux-arm64', '1.2.3'), 'deb,rpm,appimage')
  assert.throws(() => bundles('windows-arm64', '1.2.3'), /unknown target/)
})

test('a prerelease WiX cannot number ships no MSI', () => {
  assert.ok(msiSupported('1.2.3'))
  assert.ok(msiSupported('1.2.3-7'))
  assert.ok(!msiSupported('1.2.3-rc.1'))
  assert.ok(!msiSupported('1.2.3-70000'))
  assert.deepEqual(kinds('windows-x64', '1.2.3-rc.1'), ['nsis'])
  assert.equal(bundles('windows-x64', '1.2.3-rc.1'), 'nsis')
})

test('stage copies only the installers and update packages, ignoring leftovers', () => {
  const dir = tree([
    ...BUILT['macos-aarch64'],
    'dmg/ThingPrism_1.2.2_aarch64.dmg', // an older build's installer
    'dmg/rw.12345.ThingPrism_1.2.3_aarch64.dmg', // scratch image of a failed DMG attempt
    'dmg/bundle_dmg.sh',
    'macos/ThingPrism.app/Contents/Info.plist',
  ])
  const out = join(mkdtempSync(join(tmpdir(), 'out-')), 'staged')
  const expected = [
    'ThingPrism_1.2.3_aarch64.dmg',
    'ThingPrism_1.2.3_aarch64.app.tar.gz',
    'ThingPrism_1.2.3_aarch64.app.tar.gz.sig',
  ]
  assert.deepEqual(stage('macos-aarch64', dir, out, '1.2.3'), expected)
  assert.deepEqual(readdirSync(out).sort(), [...expected].sort())
})

test('stage leaves the deb and rpm signatures to the package manager', () => {
  const out = mkdtempSync(join(tmpdir(), 'out-'))
  assert.deepEqual(stage('linux-x64', tree(BUILT['linux-x64']), out, '1.2.3'), [
    'ThingPrism_1.2.3_amd64.deb',
    'ThingPrism-1.2.3-1.x86_64.rpm',
    'ThingPrism_1.2.3_amd64.AppImage',
    'ThingPrism_1.2.3_amd64.AppImage.sig',
  ])
})

test('stage refuses a build without update signatures', () => {
  const out = mkdtempSync(join(tmpdir(), 'out-'))
  const unsigned = (paths) => tree(paths.filter((path) => !path.endsWith('.sig')))
  assert.throws(() => stage('windows-x64', unsigned(BUILT['windows-x64']), out, '1.2.3'), /signature .*setup\.exe\.sig.*TAURI_SIGNING_PRIVATE_KEY/)
  assert.throws(() => stage('macos-x64', tree(['dmg/ThingPrism_1.2.3_x64.dmg']), out, '1.2.3'), /update archive/)
})

test('stage refuses a missing, ambiguous, mis-versioned or wrong-architecture installer', () => {
  const out = mkdtempSync(join(tmpdir(), 'out-'))
  assert.throws(() => stage('linux-x64', tree(BUILT['linux-x64'].slice(1)), out, '1.2.3'), /exactly one deb.*found none/)
  assert.throws(() => stage('macos-x64', tree(BUILT['macos-x64']), out, '1.2.4'), /found none/)
  assert.throws(() => stage('macos-x64', tree(['dmg/ThingPrism_11.2.3_x64.dmg']), out, '1.2.3'), /found none/)
  assert.throws(() => stage('macos-x64', tree(BUILT['macos-aarch64']), out, '1.2.3'), /found none/)
  assert.throws(
    () => stage('linux-x64', tree([...BUILT['linux-x64'], 'deb/ThingPrism_1.2.3-1_amd64.deb']), out, '1.2.3'),
    /exactly one deb.*found ThingPrism_1\.2\.3-1_amd64\.deb, ThingPrism_1\.2\.3_amd64\.deb/,
  )
})

test('check accepts the complete set and lists it in release order', () => {
  const dir = staged()
  assert.equal(readdirSync(dir).length, 22)
  const assets = check(dir, '1.2.3')
  assert.equal(assets.length, 14)
  assert.deepEqual(
    assets.map((asset) => asset.target),
    Object.entries(TARGETS).flatMap(([name, spec]) => Object.keys(spec.assets).map(() => name)),
  )
})

test('check refuses a missing target and any other file', () => {
  const partial = Object.fromEntries(Object.entries(BUILT).filter(([name]) => name !== 'linux-arm64'))
  assert.throws(() => check(staged('1.2.3', partial), '1.2.3'), /deb for linux-arm64/)
  const dir = staged()
  writeFileSync(join(dir, 'notes.md'), '')
  assert.throws(() => check(dir, '1.2.3'), /unexpected files.*notes\.md/)
})

test('check refuses a missing update package or signature', () => {
  for (const file of ['ThingPrism_1.2.3_x64.app.tar.gz', 'ThingPrism_1.2.3_amd64.AppImage.sig']) {
    const dir = staged()
    rmSync(join(dir, file))
    assert.throws(() => check(dir, '1.2.3'), new RegExp(`update package ${file.replaceAll('.', '\\.')}`))
  }
})

test('updates: what latest.json offers on each platform', () => {
  const offered = updates(staged(), '1.2.3').map(({ platform, installer, generic, file }) => [
    `${platform}-${installer}`,
    generic,
    file,
  ])
  assert.deepEqual(offered, [
    ['darwin-aarch64-app', true, 'ThingPrism_1.2.3_aarch64.app.tar.gz'],
    ['darwin-x86_64-app', true, 'ThingPrism_1.2.3_x64.app.tar.gz'],
    ['windows-x86_64-nsis', true, 'ThingPrism_1.2.3_x64-setup.exe'],
    ['windows-x86_64-msi', false, 'ThingPrism_1.2.3_x64_en-US.msi'],
    ['linux-x86_64-appimage', false, 'ThingPrism_1.2.3_amd64.AppImage'],
    ['linux-aarch64-appimage', false, 'ThingPrism_1.2.3_aarch64.AppImage'],
  ])
})

test('a prerelease without an MSI offers only the NSIS update on Windows', () => {
  const built = Object.fromEntries(
    Object.entries(BUILT).map(([name, paths]) => [
      name,
      paths.filter((path) => !path.startsWith('msi/')).map((path) => path.replace('1.2.3', '1.2.3-rc.1')),
    ]),
  )
  built['linux-x64'] = built['linux-x64'].map((path) => path.replace('ThingPrism-1.2.3-rc.1-1', 'ThingPrism-1.2.3~rc.1-1'))
  built['linux-arm64'] = built['linux-arm64'].map((path) => path.replace('ThingPrism-1.2.3-rc.1-1', 'ThingPrism-1.2.3~rc.1-1'))
  const windows = updates(staged('1.2.3-rc.1', built), '1.2.3-rc.1').filter((u) => u.target === 'windows-x64')
  assert.deepEqual(windows.map((u) => u.installer), ['nsis'])
})

test('notes link every installer under the release download URL', () => {
  const table = notes(staged(), 'https://github.com/o/r/releases/download/v1.2.3/', '1.2.3')
  const lines = table.split('\n')
  assert.equal(lines.length, 16)
  assert.equal(lines[0], '| Platform | Package | File | Size |')
  assert.match(
    lines[2],
    /^\| macOS \(Apple silicon\) \| Disk image \| \[ThingPrism_1\.2\.3_aarch64\.dmg\]\(https:\/\/github\.com\/o\/r\/releases\/download\/v1\.2\.3\/ThingPrism_1\.2\.3_aarch64\.dmg\) \| 1 KB \|$/,
  )
  assert.match(table, /\| Windows \(x64\) \| MSI package \| \[ThingPrism_1\.2\.3_x64_en-US\.msi\]/)
  assert.match(table, /\| iOS \| Unsigned IPA \(sign it yourself\) \| \[ThingPrism-1\.2\.3-ios-unsigned\.ipa\]/)
  assert.match(table, /\| Android \| APK \| \[ThingPrism-1\.2\.3-android\.apk\]/)
})

test('stage picks the mobile app of this version from the build folder', () => {
  const dir = tree([
    'ThingPrism-1.2.2-android.apk', // an older build
    'ThingPrism-1.2.3-android.apk',
    'ThingPrism-1.2.3-ios-unsigned.ipa',
    'ios-derived/Build/Products/Release-iphoneos/App.app/Info.plist',
  ])
  const out = mkdtempSync(join(tmpdir(), 'out-'))
  assert.deepEqual(stage('android', dir, out, '1.2.3'), ['ThingPrism-1.2.3-android.apk'])
  assert.deepEqual(stage('ios', dir, out, '1.2.3'), ['ThingPrism-1.2.3-ios-unsigned.ipa'])
  assert.throws(() => stage('ios', tree(['ThingPrism-1.2.3-android.apk']), out, '1.2.3'), /exactly one ipa.*found none/)
})

test('connect.sh belongs to the two programs beside it', () => {
  const dir = staged()
  assert.doesNotMatch(notes(dir, 'https://x.test/v1.2.3', '1.2.3'), /connect\.sh\]/)
  writeFileSync(join(dir, CONNECT), connectScript(dir, '1.2.3'))
  check(dir, '1.2.3')
  assert.match(notes(dir, 'https://x.test/v1.2.3', '1.2.3'), /\[connect\.sh\]\(https:\/\/x\.test\/v1\.2\.3\/connect\.sh\)/)
  writeFileSync(join(dir, 'ThingPrism_1.2.3_linux-x64.tar.gz'), 'another build')
  assert.throws(() => check(dir, '1.2.3'), /connect\.sh is not the one/)
})
