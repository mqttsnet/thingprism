// node --test scripts/release/*.test.mjs
import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, readdirSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'

import { bundles, check, kinds, msiSupported, notes, stage, TARGETS } from './desktop-assets.mjs'

// What Tauri 2 writes under target/release/bundle for each target.
const BUILT = {
  'macos-aarch64': ['dmg/ThingPrism_1.2.3_aarch64.dmg'],
  'macos-x64': ['dmg/ThingPrism_1.2.3_x64.dmg'],
  'windows-x64': ['nsis/ThingPrism_1.2.3_x64-setup.exe', 'msi/ThingPrism_1.2.3_x64_en-US.msi'],
  'linux-x64': [
    'deb/ThingPrism_1.2.3_amd64.deb',
    'rpm/ThingPrism-1.2.3-1.x86_64.rpm',
    'appimage/ThingPrism_1.2.3_amd64.AppImage',
  ],
  'linux-arm64': [
    'deb/ThingPrism_1.2.3_arm64.deb',
    'rpm/ThingPrism-1.2.3-1.aarch64.rpm',
    'appimage/ThingPrism_1.2.3_aarch64.AppImage',
  ],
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

test('stage copies only the installers, ignoring leftovers', () => {
  const dir = tree([
    ...BUILT['macos-aarch64'],
    'dmg/ThingPrism_1.2.2_aarch64.dmg', // an older build's installer
    'dmg/rw.12345.ThingPrism_1.2.3_aarch64.dmg', // scratch image of a failed DMG attempt
    'dmg/bundle_dmg.sh',
    'macos/ThingPrism.app/Contents/Info.plist',
  ])
  const out = join(mkdtempSync(join(tmpdir(), 'out-')), 'staged')
  assert.deepEqual(stage('macos-aarch64', dir, out, '1.2.3'), ['ThingPrism_1.2.3_aarch64.dmg'])
  assert.deepEqual(readdirSync(out), ['ThingPrism_1.2.3_aarch64.dmg'])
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
  const assets = check(staged(), '1.2.3')
  assert.equal(assets.length, 12)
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

test('notes link every installer under the release download URL', () => {
  const table = notes(staged(), 'https://github.com/o/r/releases/download/v1.2.3/', '1.2.3')
  const lines = table.split('\n')
  assert.equal(lines.length, 14)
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
