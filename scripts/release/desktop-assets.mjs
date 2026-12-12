#!/usr/bin/env node
// The installers a release ships, desktop and mobile: which Tauri bundles each desktop target builds,
// which files every target stages for the release, and the download table of the release notes.
//
//   node scripts/release/desktop-assets.mjs bundles <target>                       # tauri --bundles value
//   node scripts/release/desktop-assets.mjs stage <target> <bundle-dir> <out-dir>  # copy its installers
//   node scripts/release/desktop-assets.mjs check <dir>                            # the complete set, nothing else
//   node scripts/release/desktop-assets.mjs notes <dir> <download-url>             # markdown download table
//
// The version is read from /VERSION. Desktop file names are Tauri's own (productName_version_arch.ext),
// so they match what the build produced and what Linux package tools expect. The mobile apps are
// staged from apps/mobile/build, where scripts/build-{ios,android}.sh write ThingPrism-<version>-….
import { copyFileSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync } from 'node:fs'
import { basename, dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const PRODUCT = 'ThingPrism'

// Tauri bundle type -> its folder under target/release/bundle and a description for the notes.
const KINDS = {
  dmg: { folder: 'dmg', label: 'Disk image' },
  nsis: { folder: 'nsis', label: 'Installer' },
  msi: { folder: 'msi', label: 'MSI package' },
  deb: { folder: 'deb', label: 'Debian, Ubuntu' },
  rpm: { folder: 'rpm', label: 'Fedora, RHEL, openSUSE' },
  appimage: { folder: 'appimage', label: 'AppImage' },
  ipa: { folder: '.', label: 'Unsigned IPA (sign it yourself)' },
  apk: { folder: '.', label: 'APK' },
}

// Every target a release ships, in the order of the release notes. The pattern pins the
// architecture in Tauri's file name, so an installer built on the wrong runner is rejected.
export const TARGETS = {
  'macos-aarch64': { label: 'macOS (Apple silicon)', extra: ['app'], assets: { dmg: /_aarch64\.dmg$/ } },
  'macos-x64': { label: 'macOS (Intel)', extra: ['app'], assets: { dmg: /_x64\.dmg$/ } },
  'windows-x64': {
    label: 'Windows (x64)',
    assets: { nsis: /_x64-setup\.exe$/, msi: /_x64_[a-z]{2}-[A-Z]{2}\.msi$/ },
  },
  'linux-x64': {
    label: 'Linux (x64)',
    assets: { deb: /_amd64\.deb$/, rpm: /\.x86_64\.rpm$/, appimage: /_amd64\.AppImage$/ },
  },
  'linux-arm64': {
    label: 'Linux (arm64)',
    assets: { deb: /_arm64\.deb$/, rpm: /\.aarch64\.rpm$/, appimage: /_aarch64\.AppImage$/ },
  },
  ios: { label: 'iOS', assets: { ipa: /-ios-unsigned\.ipa$/ } },
  android: { label: 'Android', assets: { apk: /-android\.apk$/ } },
}

// WiX accepts only a numeric prerelease (X.Y.Z-N, N <= 65535), so 1.0.0-rc.1 ships no MSI.
export function msiSupported(version) {
  const pre = version.split('+')[0].split('-').slice(1).join('-')
  return pre === '' || (/^\d+$/.test(pre) && Number(pre) <= 65535)
}

function target(name) {
  const spec = TARGETS[name]
  if (!spec) throw new Error(`unknown target ${name} (expected ${Object.keys(TARGETS).join(', ')})`)
  return spec
}

// The bundle kinds a target ships for this version.
export function kinds(name, version) {
  return Object.keys(target(name).assets).filter((kind) => kind !== 'msi' || msiSupported(version))
}

export function bundles(name, version) {
  return [...(target(name).extra ?? []), ...kinds(name, version)].join(',')
}

// Does this file name look like the target's installer of this kind, for this version? Tauri
// writes rpm versions its own way (no '-'), so only the X.Y.Z core is required in every name.
function matches(file, name, kind, version) {
  const core = version.split(/[-+]/)[0].replaceAll('.', '\\.')
  return (
    new RegExp(`^${PRODUCT}[_-]${core}[-_.~]`).test(file) && target(name).assets[kind].test(file)
  )
}

function files(dir) {
  try {
    return readdirSync(dir)
      .filter((file) => statSync(join(dir, file)).isFile())
      .sort()
  } catch (error) {
    if (error.code === 'ENOENT') return []
    throw error
  }
}

function one(candidates, what) {
  if (candidates.length === 1) return candidates[0]
  const found = candidates.length ? `found ${candidates.join(', ')}` : 'found none'
  throw new Error(`expected exactly one ${what}, ${found}`)
}

// Copy the target's installers from Tauri's bundle folder into outDir. Returns the file names.
export function stage(name, bundleDir, outDir, version) {
  const picked = kinds(name, version).map((kind) => {
    const dir = join(bundleDir, KINDS[kind].folder)
    const file = one(
      files(dir).filter((file) => matches(file, name, kind, version)),
      `${kind} for ${name} ${version} in ${dir}`,
    )
    return [join(dir, file), file]
  })
  rmSync(outDir, { recursive: true, force: true })
  mkdirSync(outDir, { recursive: true })
  for (const [source, file] of picked) copyFileSync(source, join(outDir, file))
  return picked.map(([, file]) => file)
}

// Every target's installers, exactly once each, and no other file. Returns [{target, kind, file}].
export function check(dir, version) {
  const present = files(dir)
  const assets = []
  for (const name of Object.keys(TARGETS)) {
    for (const kind of kinds(name, version)) {
      const file = one(
        present.filter((file) => matches(file, name, kind, version)),
        `${kind} for ${name} ${version} in ${dir}`,
      )
      assets.push({ target: name, kind, file })
    }
  }
  const expected = new Set(assets.map((asset) => asset.file))
  const extra = present.filter((file) => !expected.has(file))
  if (extra.length) throw new Error(`unexpected files in ${dir}: ${extra.join(', ')}`)
  return assets
}

function size(bytes) {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.ceil(bytes / 1024)} KB`
}

export function notes(dir, url, version) {
  const base = url.replace(/\/+$/, '')
  const rows = check(dir, version).map(({ target: name, kind, file }) => {
    const link = `[${file}](${base}/${encodeURIComponent(file)})`
    return `| ${TARGETS[name].label} | ${KINDS[kind].label} | ${link} | ${size(statSync(join(dir, file)).size)} |`
  })
  return ['| Platform | Package | File | Size |', '| --- | --- | --- | --- |', ...rows].join('\n')
}

function main(argv) {
  const root = join(dirname(fileURLToPath(import.meta.url)), '../..')
  const version = readFileSync(join(root, 'VERSION'), 'utf8').trim()
  const [command, ...args] = argv
  const need = (count, usage) => {
    if (args.length !== count) throw new Error(`usage: desktop-assets.mjs ${command} ${usage}`)
  }
  switch (command) {
    case 'bundles':
      need(1, '<target>')
      console.log(bundles(args[0], version))
      break
    case 'stage':
      need(3, '<target> <bundle-dir> <out-dir>')
      for (const file of stage(args[0], args[1], args[2], version)) console.log(file)
      break
    case 'check':
      need(1, '<dir>')
      for (const { target: name, kind, file } of check(args[0], version)) console.log(`${name}\t${kind}\t${file}`)
      break
    case 'notes':
      need(2, '<dir> <download-url>')
      console.log(notes(args[0], args[1], version))
      break
    default:
      throw new Error('usage: desktop-assets.mjs bundles|stage|check|notes …')
  }
}

if (process.argv[1] && basename(process.argv[1]) === basename(fileURLToPath(import.meta.url))) {
  try {
    main(process.argv.slice(2))
  } catch (error) {
    console.error(`desktop-assets: ${error.message}`)
    process.exit(1)
  }
}
