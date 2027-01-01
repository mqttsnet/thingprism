#!/usr/bin/env node
// What a release ships: the installers of the desktop and mobile apps, and the program for computers without
// a screen with the script that fetches it (connect-script.mjs). Which Tauri bundles each desktop target builds,
// which files every target stages for the release, and the download table of the release notes. Each
// desktop target also ships the package the in-app updater installs, with its signature (see
// updater-manifest.mjs).
//
//   node scripts/release/desktop-assets.mjs bundles <target>                       # tauri --bundles value
//   node scripts/release/desktop-assets.mjs stage <target> <bundle-dir> <out-dir>  # copy its installers
//   node scripts/release/desktop-assets.mjs check <dir>                            # the complete set, nothing else
//   node scripts/release/desktop-assets.mjs notes <dir> <download-url>             # markdown download table
//
// The version is read from /VERSION. Desktop file names are Tauri's own (productName_version_arch.ext),
// so they match what the build produced and what Linux package tools expect. Tauri names the macOS
// update archive ThingPrism.app.tar.gz on both architectures, so it is renamed like the disk image.
// The mobile apps are staged from apps/mobile/build, where scripts/build-{ios,android}.sh write
// ThingPrism-<version>-….
import { copyFileSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync } from 'node:fs'
import { basename, dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

import { build as connectScript } from './connect-script.mjs'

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
  program: { folder: '.', label: 'Fetched by connect.sh' },
}

// Every target a release ships, in the order of the release notes. The pattern pins the
// architecture in Tauri's file name, so an installer built on the wrong runner is rejected.
//
// `updater` is what the in-app updater installs on that target: `platform` is its {os}-{arch} in
// latest.json, and `packages` maps the updater's installer names ({os}-{arch}-{installer}) to the
// installer kind whose file is the update package, or to `archive` for the macOS app archive.
// `generic` is the one also listed under the bare {os}-{arch}. Linux has none: deb and rpm are
// updated by the package manager and must never be offered the AppImage. The phone apps have no
// `updater`: they keep no data and are updated by installing the new version.
export const TARGETS = {
  'macos-aarch64': {
    label: 'macOS (Apple silicon)',
    extra: ['app'],
    assets: { dmg: /_aarch64\.dmg$/ },
    updater: { platform: 'darwin-aarch64', arch: 'aarch64', packages: { app: 'archive' }, generic: 'app' },
  },
  'macos-x64': {
    label: 'macOS (Intel)',
    extra: ['app'],
    assets: { dmg: /_x64\.dmg$/ },
    updater: { platform: 'darwin-x86_64', arch: 'x64', packages: { app: 'archive' }, generic: 'app' },
  },
  'windows-x64': {
    label: 'Windows (x64)',
    assets: { nsis: /_x64-setup\.exe$/, msi: /_x64_[a-z]{2}-[A-Z]{2}\.msi$/ },
    updater: { platform: 'windows-x86_64', packages: { nsis: 'nsis', msi: 'msi' }, generic: 'nsis' },
  },
  'linux-x64': {
    label: 'Linux (x64)',
    assets: { deb: /_amd64\.deb$/, rpm: /\.x86_64\.rpm$/, appimage: /_amd64\.AppImage$/ },
    updater: { platform: 'linux-x86_64', packages: { appimage: 'appimage' } },
  },
  'linux-arm64': {
    label: 'Linux (arm64)',
    assets: { deb: /_arm64\.deb$/, rpm: /\.aarch64\.rpm$/, appimage: /_aarch64\.AppImage$/ },
    updater: { platform: 'linux-aarch64', packages: { appimage: 'appimage' } },
  },
  // Built by the headless job of the Desktop workflow from deploy/headless/Dockerfile.
  'headless-x64': { label: 'Linux without a screen (x64)', assets: { program: /_linux-x64\.tar\.gz$/ } },
  'headless-arm64': { label: 'Linux without a screen (arm64)', assets: { program: /_linux-arm64\.tar\.gz$/ } },
  ios: { label: 'iOS', assets: { ipa: /-ios-unsigned\.ipa$/ } },
  android: { label: 'Android', assets: { apk: /-android\.apk$/ } },
}

// Where Tauri writes the macOS app archive the updater installs (createUpdaterArtifacts).
const ARCHIVE = { folder: 'macos', file: `${PRODUCT}.app.tar.gz` }
export const SIGNATURE = '.sig'
// Made once everything else is there: it knows the checksums of both programs.
export const CONNECT = 'connect.sh'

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

// The release name of a target's macOS app archive.
function archiveName(name, version) {
  return `${PRODUCT}_${version}_${target(name).updater.arch}.app.tar.gz`
}

// The update packages a target ships for this version: [{installer, source}], where source is an
// installer kind or 'archive'. None for a target without an in-app updater.
function packages(name, version) {
  const available = kinds(name, version)
  return Object.entries(target(name).updater?.packages ?? {})
    .filter(([, source]) => source === 'archive' || available.includes(source))
    .map(([installer, source]) => ({ installer, source }))
}

// Copy the target's installers, its update packages and their signatures from Tauri's bundle folder
// into outDir. Returns the file names.
export function stage(name, bundleDir, outDir, version) {
  const installers = Object.fromEntries(
    kinds(name, version).map((kind) => {
      const dir = join(bundleDir, KINDS[kind].folder)
      const file = one(
        files(dir).filter((file) => matches(file, name, kind, version)),
        `${kind} for ${name} ${version} in ${dir}`,
      )
      return [kind, [join(dir, file), file]]
    }),
  )
  const picked = Object.values(installers)
  for (const { source } of packages(name, version)) {
    const archive = source === 'archive'
    const [path, file] = archive
      ? [join(bundleDir, ARCHIVE.folder, ARCHIVE.file), archiveName(name, version)]
      : installers[source]
    const present = files(dirname(path))
    if (archive && !present.includes(ARCHIVE.file)) throw new Error(`expected the update archive ${path}`)
    if (!present.includes(basename(path) + SIGNATURE)) {
      throw new Error(`expected the signature ${path}${SIGNATURE}: build with the update key (TAURI_SIGNING_PRIVATE_KEY)`)
    }
    if (archive) picked.push([path, file])
    picked.push([path + SIGNATURE, file + SIGNATURE])
  }
  rmSync(outDir, { recursive: true, force: true })
  mkdirSync(outDir, { recursive: true })
  for (const [source, file] of picked) copyFileSync(source, join(outDir, file))
  return picked.map(([, file]) => file)
}

// Every target's installers, update packages and signatures, exactly once each, and no other file.
// Returns the installers, [{target, kind, file}].
export function check(dir, version) {
  const assets = []
  const expected = new Set()
  const present = files(dir)
  for (const name of Object.keys(TARGETS)) {
    for (const kind of kinds(name, version)) {
      const file = one(
        present.filter((file) => matches(file, name, kind, version)),
        `${kind} for ${name} ${version} in ${dir}`,
      )
      assets.push({ target: name, kind, file })
      expected.add(file)
    }
  }
  for (const update of updates(dir, version, assets)) {
    expected.add(update.file)
    expected.add(update.file + SIGNATURE)
  }
  if (present.includes(CONNECT)) {
    if (readFileSync(join(dir, CONNECT), 'utf8') !== connectScript(dir, version)) {
      throw new Error(`${CONNECT} is not the one for these files`)
    }
    expected.add(CONNECT)
  }
  const extra = present.filter((file) => !expected.has(file))
  if (extra.length) throw new Error(`unexpected files in ${dir}: ${extra.join(', ')}`)
  return assets
}

// What the in-app updater installs, from a directory of staged files: [{target, platform, installer,
// generic, file}], each with its signature next to it. `installers` is check()'s result.
export function updates(dir, version, installers = check(dir, version)) {
  const present = new Set(files(dir))
  const result = []
  for (const name of Object.keys(TARGETS)) {
    if (!target(name).updater) continue
    const { platform, generic } = target(name).updater
    for (const { installer, source } of packages(name, version)) {
      const file =
        source === 'archive'
          ? archiveName(name, version)
          : installers.find((asset) => asset.target === name && asset.kind === source).file
      for (const needed of [file, file + SIGNATURE]) {
        if (!present.has(needed)) throw new Error(`expected the update package ${needed} for ${name} in ${dir}`)
      }
      result.push({ target: name, platform, installer, generic: installer === generic, file })
    }
  }
  return result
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
  if (files(dir).includes(CONNECT)) {
    const size_ = size(statSync(join(dir, CONNECT)).size)
    rows.push(`| Linux without a screen | The server shows the line to run | [${CONNECT}](${base}/${CONNECT}) | ${size_} |`)
  }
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
