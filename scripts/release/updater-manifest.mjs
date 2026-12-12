#!/usr/bin/env node
// The update manifests the desktop app reads (tauri-plugin-updater), and their checks.
//
//   node scripts/release/updater-manifest.mjs build <assets> <download-url> <out-dir>
//   node scripts/release/updater-manifest.mjs verify <manifests> <assets> <download-url> <pubkey>
//   node scripts/release/updater-manifest.mjs verify-public <manifests> <repo> <tag> [--latest]
//   node scripts/release/updater-manifest.mjs pubkey [config.json]
//
// build writes latest.json, with every platform, and one latest-<os>-<arch>-<installer>.json per
// update package, with only that one. The app asks for its own manifest first and latest.json
// second (endpoints in apps/desktop/src-tauri/tauri.conf.json): either can be edited on a published
// release to hold one platform back. <assets> is the staged release (desktop-assets.mjs check).
//
// verify checks what build wrote against the staged files: the version, exactly the expected
// platforms, each URL under <download-url>, and each signature, which must be the package's .sig
// and must verify with <pubkey> (base64, as in tauri.conf.json) over the package, signed for this
// version. A package that does not verify would be refused by every installed app.
//
// verify-public reads the manifests back from the published release as the app gets them: each
// must equal the one built, each package and signature must download, and each signature in it
// must equal the published .sig. With --latest, releases/latest/download/latest.json must be it too.
//
// pubkey prints the updater public key configured for the app.
//
// The version is read from /VERSION.
import { createHash, createPublicKey, verify as verifySignature } from 'node:crypto'
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs'
import { basename, dirname, join } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'

import { SIGNATURE, updates } from './desktop-assets.mjs'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '../..')
const CONFIG = join(ROOT, 'apps/desktop/src-tauri/tauri.conf.json')
export const GENERIC = 'latest.json'

export function manifestName({ platform, installer }) {
  return `latest-${platform}-${installer}.json`
}

function url(base, file) {
  return `${base.replace(/\/+$/, '')}/${encodeURIComponent(file)}`
}

// Every manifest for the staged release: { [file name]: manifest }.
export function build(assets, base, version, pubDate = new Date().toISOString()) {
  const entries = updates(assets, version).map((update) => ({
    ...update,
    entry: {
      signature: readFileSync(join(assets, update.file + SIGNATURE), 'utf8').trim(),
      url: url(base, update.file),
    },
  }))
  const manifest = (platforms) => ({
    version,
    notes: `ThingPrism ${version}`,
    pub_date: pubDate,
    platforms,
  })
  const all = {}
  for (const { platform, installer, generic, entry } of entries) {
    all[`${platform}-${installer}`] = entry
    if (generic) all[platform] = entry
  }
  const manifests = { [GENERIC]: manifest(all) }
  for (const update of entries) {
    manifests[manifestName(update)] = manifest({ [`${update.platform}-${update.installer}`]: update.entry })
  }
  return manifests
}

// --- minisign, the format of Tauri's update signatures and public keys ---------------------------

const ED25519_SPKI = Buffer.from('302a300506032b6570032100', 'hex')

function lines(base64, what) {
  const text = Buffer.from(base64.trim(), 'base64').toString('utf8')
  const result = text.split('\n').map((line) => line.replace(/\r$/, ''))
  if (result.length < 2) throw new Error(`${what} is not a base64-encoded minisign file`)
  return result
}

// Minisign prints key IDs as the little-endian number in hex.
function keyIdText(id) {
  return Buffer.from(id).reverse().toString('hex').toUpperCase()
}

export function parsePublicKey(base64) {
  const raw = Buffer.from(lines(base64, 'the public key')[1], 'base64')
  if (raw.length !== 42 || raw.subarray(0, 2).toString('latin1') !== 'Ed') {
    throw new Error('the public key is not a minisign Ed25519 key')
  }
  return {
    keyId: keyIdText(raw.subarray(2, 10)),
    key: createPublicKey({ key: Buffer.concat([ED25519_SPKI, raw.subarray(10)]), format: 'der', type: 'spki' }),
  }
}

export function parseSignature(base64) {
  const [, signatureLine, trustedLine, globalLine] = lines(base64, 'the signature')
  const raw = Buffer.from(signatureLine ?? '', 'base64')
  const algorithm = raw.subarray(0, 2).toString('latin1')
  if (raw.length !== 74 || !['Ed', 'ED'].includes(algorithm)) throw new Error('the signature is not a minisign signature')
  const prefix = 'trusted comment: '
  if (!trustedLine?.startsWith(prefix)) throw new Error('the signature has no trusted comment')
  const global = Buffer.from(globalLine ?? '', 'base64')
  if (global.length !== 64) throw new Error('the signature has no global signature')
  return {
    // ED: the signature covers the BLAKE2b-512 hash of the file (minisign -H, what Tauri writes).
    prehashed: algorithm === 'ED',
    keyId: keyIdText(raw.subarray(2, 10)),
    signature: raw.subarray(10),
    trustedComment: trustedLine.slice(prefix.length),
    global,
  }
}

// Throws unless the signature is the public key's over data. Returns the signed fields of the
// trusted comment (Tauri writes timestamp, file and version).
export function verifyMinisign(publicKeyBase64, signatureBase64, data) {
  const publicKey = parsePublicKey(publicKeyBase64)
  const signed = parseSignature(signatureBase64)
  if (signed.keyId !== publicKey.keyId) {
    throw new Error(`signed with key ${signed.keyId}, but the app trusts key ${publicKey.keyId}`)
  }
  const message = signed.prehashed ? createHash('blake2b512').update(data).digest() : data
  if (!verifySignature(null, message, publicKey.key, signed.signature)) throw new Error('the signature does not match the file')
  const comment = Buffer.concat([signed.signature, Buffer.from(signed.trustedComment, 'utf8')])
  if (!verifySignature(null, comment, publicKey.key, signed.global)) throw new Error('the trusted comment was altered')
  return Object.fromEntries(
    signed.trustedComment.split('\t').map((field) => {
      const at = field.indexOf(':')
      return at < 0 ? [field, ''] : [field.slice(0, at), field.slice(at + 1)]
    }),
  )
}

// --- checks ----------------------------------------------------------------------------------------

function readManifests(dir) {
  return Object.fromEntries(
    readdirSync(dir)
      .filter((file) => file.endsWith('.json'))
      .sort()
      .map((file) => [file, JSON.parse(readFileSync(join(dir, file), 'utf8'))]),
  )
}

function checkShape(name, manifest, version) {
  if (manifest.version !== version) throw new Error(`${name}: version ${manifest.version}, expected ${version}`)
  if (Number.isNaN(Date.parse(manifest.pub_date))) throw new Error(`${name}: pub_date ${manifest.pub_date} is not a date`)
  if (typeof manifest.platforms !== 'object' || manifest.platforms === null) throw new Error(`${name}: no platforms`)
}

// Returns a line per checked package.
export function verify(dir, assets, base, version, pubkey) {
  const present = readManifests(dir)
  const expected = build(assets, base, version, 'unused')
  const missing = Object.keys(expected).filter((name) => !(name in present))
  const extra = Object.keys(present).filter((name) => !(name in expected))
  if (missing.length || extra.length) {
    throw new Error(`manifests in ${dir}: missing ${missing.join(', ') || 'none'}, unexpected ${extra.join(', ') || 'none'}`)
  }
  const report = []
  const verified = new Map()
  for (const [name, manifest] of Object.entries(present)) {
    checkShape(name, manifest, version)
    const want = Object.keys(expected[name].platforms).sort()
    const have = Object.keys(manifest.platforms).sort()
    if (want.join() !== have.join()) throw new Error(`${name}: platforms ${have.join(', ')}, expected ${want.join(', ')}`)
    for (const [platform, entry] of Object.entries(manifest.platforms)) {
      const { url: wantUrl, signature: wantSignature } = expected[name].platforms[platform]
      if (entry.url !== wantUrl) throw new Error(`${name}: ${platform} downloads ${entry.url}, expected ${wantUrl}`)
      if (entry.signature !== wantSignature) throw new Error(`${name}: the signature of ${platform} is not its .sig`)
      const file = decodeURIComponent(basename(new URL(entry.url).pathname))
      if (!verified.has(file)) {
        let fields
        try {
          fields = verifyMinisign(pubkey, entry.signature, readFileSync(join(assets, file)))
        } catch (error) {
          throw new Error(`${file}: ${error.message}`, { cause: error })
        }
        if (fields.version !== version) throw new Error(`${file} is signed for version ${fields.version}, expected ${version}`)
        verified.set(file, fields)
        report.push(`${file}: signature verified (key ${parsePublicKey(pubkey).keyId}, version ${fields.version})`)
      }
    }
  }
  return report
}

async function fetchText(address, { attempts = 5, range = false } = {}) {
  let lastError
  for (let attempt = 1; attempt <= attempts; attempt++) {
    try {
      const response = await fetch(address, {
        headers: { 'Cache-Control': 'no-cache', ...(range ? { Range: 'bytes=0-0' } : {}) },
        redirect: 'follow',
        signal: AbortSignal.timeout(30_000),
      })
      if (response.ok) return await response.text()
      lastError = new Error(`${address} answered HTTP ${response.status}`)
    } catch (error) {
      lastError = new Error(`${address}: ${error.message}`)
    }
    await sleep(attempt * 5_000)
  }
  throw lastError
}

// Returns a line per check.
export async function verifyPublic(dir, repo, tag, { latest = false } = {}) {
  const base = `https://github.com/${repo}/releases/download/${tag}`
  const report = []
  const sigs = new Map()
  for (const [name, built] of Object.entries(readManifests(dir))) {
    const published = JSON.parse(await fetchText(url(base, name)))
    if (JSON.stringify(published) !== JSON.stringify(built)) throw new Error(`the published ${name} differs from the one built`)
    for (const [platform, entry] of Object.entries(published.platforms)) {
      if (!entry.url.startsWith(`${base}/`)) throw new Error(`${name}: ${platform} downloads ${entry.url}, outside ${base}`)
      if (!sigs.has(entry.url)) {
        await fetchText(entry.url, { range: true })
        sigs.set(entry.url, (await fetchText(`${entry.url}${SIGNATURE}`)).trim())
        report.push(`${decodeURIComponent(basename(entry.url))}: downloads, and so does its signature`)
      }
      if (entry.signature !== sigs.get(entry.url)) throw new Error(`${name}: the signature of ${platform} differs from ${entry.url}${SIGNATURE}`)
    }
    report.push(`${name}: as built`)
  }
  if (latest) {
    const address = `https://github.com/${repo}/releases/latest/download/${GENERIC}`
    const expected = JSON.parse(readFileSync(join(dir, GENERIC), 'utf8'))
    // The latest release can take a moment to move after the release is published.
    for (let attempt = 1; ; attempt++) {
      const current = JSON.parse(await fetchText(address))
      if (JSON.stringify(current) === JSON.stringify(expected)) break
      if (attempt === 10) throw new Error(`${address} is still version ${current.version}, expected ${expected.version}`)
      await sleep(15_000)
    }
    report.push(`${address}: version ${expected.version}, what installed apps get`)
  }
  return report
}

export function configuredPubkey(config = CONFIG) {
  return JSON.parse(readFileSync(config, 'utf8')).plugins?.updater?.pubkey ?? ''
}

async function main(argv) {
  const version = readFileSync(join(ROOT, 'VERSION'), 'utf8').trim()
  const [command, ...args] = argv
  const positional = args.filter((arg) => !arg.startsWith('--'))
  const need = (count, usage) => {
    if (positional.length < count) throw new Error(`usage: updater-manifest.mjs ${command} ${usage}`)
  }
  switch (command) {
    case 'build': {
      need(3, '<assets> <download-url> <out-dir>')
      const [assets, base, out] = positional
      mkdirSync(out, { recursive: true })
      for (const [name, manifest] of Object.entries(build(assets, base, version))) {
        writeFileSync(join(out, name), `${JSON.stringify(manifest, null, 2)}\n`)
        console.log(name)
      }
      break
    }
    case 'verify': {
      need(4, '<manifests> <assets> <download-url> <pubkey>')
      const [dir, assets, base, pubkey] = positional
      for (const line of verify(dir, assets, base, version, pubkey)) console.log(line)
      break
    }
    case 'verify-public': {
      need(3, '<manifests> <repo> <tag> [--latest]')
      const [dir, repo, tag] = positional
      for (const line of await verifyPublic(dir, repo, tag, { latest: args.includes('--latest') })) console.log(line)
      break
    }
    case 'pubkey':
      console.log(configuredPubkey(positional[0]))
      break
    default:
      throw new Error('usage: updater-manifest.mjs build|verify|verify-public|pubkey …')
  }
}

if (process.argv[1] && basename(process.argv[1]) === basename(fileURLToPath(import.meta.url))) {
  main(process.argv.slice(2)).catch((error) => {
    console.error(`updater-manifest: ${error.message}`)
    process.exit(1)
  })
}
