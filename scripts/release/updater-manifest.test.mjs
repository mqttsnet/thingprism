// node --test scripts/release/*.test.mjs
import assert from 'node:assert/strict'
import { createHash, generateKeyPairSync, randomBytes, sign } from 'node:crypto'
import { mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'

import { build, configuredPubkey, parsePublicKey, verify, verifyMinisign } from './updater-manifest.mjs'

const VERSION = '1.2.3'
const BASE = 'https://github.com/o/r/releases/download/v1.2.3'

// A minisign key pair in Tauri's encoding (base64 of the minisign files).
function keyPair() {
  const { publicKey, privateKey } = generateKeyPairSync('ed25519')
  const keyId = randomBytes(8)
  const raw = Buffer.from(publicKey.export({ format: 'jwk' }).x, 'base64url')
  const id = Buffer.from(keyId).reverse().toString('hex').toUpperCase()
  const file = `untrusted comment: minisign public key: ${id}\n${Buffer.concat([Buffer.from('Ed'), keyId, raw]).toString('base64')}\n`
  return {
    pubkey: Buffer.from(file).toString('base64'),
    // What `tauri build` writes to <file>.sig (minisign -H, the version in the trusted comment).
    sign(data, { name = 'file', version = VERSION, alter } = {}) {
      const signature = sign(null, createHash('blake2b512').update(data).digest(), privateKey)
      const trusted = `timestamp:1765500000\tfile:${name}\tversion:${version}`
      const global = sign(null, Buffer.concat([signature, Buffer.from(trusted)]), privateKey)
      const lines = [
        'untrusted comment: signature from tauri secret key',
        Buffer.concat([Buffer.from('ED'), keyId, signature]).toString('base64'),
        `trusted comment: ${alter ?? trusted}`,
        global.toString('base64'),
      ]
      return Buffer.from(`${lines.join('\n')}\n`).toString('base64')
    },
  }
}

// The update packages of a staged release (see desktop-assets.test.mjs) and every installer.
const INSTALLERS = [
  'ThingPrism_1.2.3_aarch64.dmg',
  'ThingPrism_1.2.3_x64.dmg',
  'ThingPrism_1.2.3_x64-setup.exe',
  'ThingPrism_1.2.3_x64_en-US.msi',
  'ThingPrism_1.2.3_amd64.deb',
  'ThingPrism-1.2.3-1.x86_64.rpm',
  'ThingPrism_1.2.3_amd64.AppImage',
  'ThingPrism_1.2.3_arm64.deb',
  'ThingPrism-1.2.3-1.aarch64.rpm',
  'ThingPrism_1.2.3_aarch64.AppImage',
  'ThingPrism_1.2.3_linux-x64.tar.gz',
  'ThingPrism_1.2.3_linux-arm64.tar.gz',
  'ThingPrism-1.2.3-ios-unsigned.ipa',
  'ThingPrism-1.2.3-android.apk',
]
const PACKAGES = [
  'ThingPrism_1.2.3_aarch64.app.tar.gz',
  'ThingPrism_1.2.3_x64.app.tar.gz',
  'ThingPrism_1.2.3_x64-setup.exe',
  'ThingPrism_1.2.3_x64_en-US.msi',
  'ThingPrism_1.2.3_amd64.AppImage',
  'ThingPrism_1.2.3_aarch64.AppImage',
]

function release(keys = keyPair()) {
  const dir = mkdtempSync(join(tmpdir(), 'updater-assets-'))
  for (const file of new Set([...INSTALLERS, ...PACKAGES])) writeFileSync(join(dir, file), `${file} ${randomBytes(16).toString('hex')}`)
  for (const file of PACKAGES) writeFileSync(join(dir, `${file}.sig`), keys.sign(readFileSync(join(dir, file)), { name: file }))
  return { dir, keys }
}

function written(assets) {
  const out = mkdtempSync(join(tmpdir(), 'updater-manifests-'))
  for (const [name, manifest] of Object.entries(build(assets, BASE, VERSION, '2026-12-12T00:00:00.000Z'))) {
    writeFileSync(join(out, name), JSON.stringify(manifest))
  }
  return out
}

test('latest.json lists every update package, the generic platforms, and no Linux package-manager or phone entry', () => {
  const { dir } = release()
  const manifests = build(dir, BASE, VERSION, '2026-12-12T00:00:00.000Z')
  const latest = manifests['latest.json']
  assert.equal(latest.version, VERSION)
  assert.equal(latest.pub_date, '2026-12-12T00:00:00.000Z')
  assert.deepEqual(Object.keys(latest.platforms), [
    'darwin-aarch64-app',
    'darwin-aarch64',
    'darwin-x86_64-app',
    'darwin-x86_64',
    'windows-x86_64-nsis',
    'windows-x86_64',
    'windows-x86_64-msi',
    'linux-x86_64-appimage',
    'linux-aarch64-appimage',
  ])
  assert.deepEqual(latest.platforms['windows-x86_64'], latest.platforms['windows-x86_64-nsis'])
  assert.equal(latest.platforms['darwin-x86_64'].url, `${BASE}/ThingPrism_1.2.3_x64.app.tar.gz`)
  assert.equal(
    latest.platforms['linux-aarch64-appimage'].signature,
    readFileSync(join(dir, 'ThingPrism_1.2.3_aarch64.AppImage.sig'), 'utf8').trim(),
  )
})

test('each update package also gets a manifest of its own', () => {
  const { dir } = release()
  const manifests = build(dir, BASE, VERSION)
  assert.deepEqual(Object.keys(manifests).sort(), [
    'latest-darwin-aarch64-app.json',
    'latest-darwin-x86_64-app.json',
    'latest-linux-aarch64-appimage.json',
    'latest-linux-x86_64-appimage.json',
    'latest-windows-x86_64-msi.json',
    'latest-windows-x86_64-nsis.json',
    'latest.json',
  ])
  assert.deepEqual(Object.keys(manifests['latest-windows-x86_64-msi.json'].platforms), ['windows-x86_64-msi'])
})

test('verify accepts the manifests it built, with the key that signed them', () => {
  const { dir, keys } = release()
  const report = verify(written(dir), dir, BASE, VERSION, keys.pubkey)
  assert.equal(report.length, PACKAGES.length)
  assert.match(report[0], /signature verified \(key [0-9A-F]{16}, version 1\.2\.3\)/)
})

test('verify refuses another key, an altered package, another version, or an altered comment', () => {
  const { dir, keys } = release()
  const manifests = written(dir)
  assert.throws(() => verify(manifests, dir, BASE, VERSION, keyPair().pubkey), /signed with key [0-9A-F]+, but the app trusts key/)

  const appimage = 'ThingPrism_1.2.3_amd64.AppImage'
  writeFileSync(join(dir, appimage), 'something else')
  assert.throws(() => verify(manifests, dir, BASE, VERSION, keys.pubkey), /amd64\.AppImage: the signature does not match the file/)

  const data = readFileSync(join(dir, appimage))
  for (const [options, message] of [
    [{ version: '1.2.2' }, /signed for version 1\.2\.2/],
    [{ alter: 'timestamp:1\tfile:x\tversion:1.2.3' }, /trusted comment was altered/],
  ]) {
    writeFileSync(join(dir, `${appimage}.sig`), keys.sign(data, options))
    assert.throws(() => verify(written(dir), dir, BASE, VERSION, keys.pubkey), message)
  }
})

test('verify refuses a missing manifest, another version, or a manifest that does not match the files', () => {
  const { dir, keys } = release()
  let manifests = written(dir)
  rmSync(join(manifests, 'latest-linux-x86_64-appimage.json'))
  assert.throws(() => verify(manifests, dir, BASE, VERSION, keys.pubkey), /missing latest-linux-x86_64-appimage\.json/)

  manifests = written(dir)
  const latest = JSON.parse(readFileSync(join(manifests, 'latest.json'), 'utf8'))
  latest.platforms['linux-x86_64'] = latest.platforms['linux-x86_64-appimage']
  writeFileSync(join(manifests, 'latest.json'), JSON.stringify(latest))
  assert.throws(() => verify(manifests, dir, BASE, VERSION, keys.pubkey), /latest\.json: platforms .*linux-x86_64,/)

  manifests = written(dir)
  const nsis = JSON.parse(readFileSync(join(manifests, 'latest-windows-x86_64-nsis.json'), 'utf8'))
  nsis.platforms['windows-x86_64-nsis'].url = `${BASE}/ThingPrism_1.2.3_x64_en-US.msi`
  writeFileSync(join(manifests, 'latest-windows-x86_64-nsis.json'), JSON.stringify(nsis))
  assert.throws(() => verify(manifests, dir, BASE, VERSION, keys.pubkey), /downloads .*msi, expected .*setup\.exe/)

  assert.throws(() => verify(written(dir), dir, BASE, '1.2.4', keys.pubkey), /update package|found none/)
  assert.deepEqual(readdirSync(written(dir)).length, 7)
})

test('minisign parsing rejects what is not a key or a signature', () => {
  assert.throws(() => parsePublicKey(Buffer.from('untrusted comment: x\nAAAA\n').toString('base64')), /not a minisign Ed25519 key/)
  const keys = keyPair()
  assert.throws(() => verifyMinisign(keys.pubkey, Buffer.from('nonsense').toString('base64'), Buffer.from('x')), /not a base64-encoded minisign/)
  assert.deepEqual(verifyMinisign(keys.pubkey, keys.sign(Buffer.from('x'), { name: 'a b' }), Buffer.from('x')), {
    timestamp: '1765500000',
    file: 'a b',
    version: VERSION,
  })
})

test('the app is configured with an updater public key field', () => {
  assert.equal(typeof configuredPubkey(), 'string')
})
