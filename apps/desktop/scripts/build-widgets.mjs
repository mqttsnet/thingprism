#!/usr/bin/env node
// Build the widgets of the macOS app (widgets/) and sign them, for `tauri build` to put into the app:
// tauri.macos.conf.json runs this before the app is bundled and names what it makes.
//
//   node apps/desktop/scripts/build-widgets.mjs            build and sign
//   node apps/desktop/scripts/build-widgets.mjs --test     run their tests; WIDGET_PICTURES=<folder> keeps
//                                                          a picture of every widget
//
// Output: apps/desktop/src-tauri/binaries/widgets/, for Apple silicon and Intel in one. Needs Xcode 16 or later,
// not only its command line tools: what one can choose for a widget is described to the system by Xcode's build.
// Signed with APPLE_SIGNING_IDENTITY (scripts/macos-signing.sh), else ad hoc, and before the app: signing the app
// seals what lies in it, and the widgets have a sandbox of their own that the app must not have.
import { execFileSync } from 'node:child_process'
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { basename, dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const desktop = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const root = resolve(desktop, '../..')
const widgets = join(desktop, 'widgets')
const work = join(desktop, '.build/widgets')
const target = join(desktop, 'src-tauri/binaries/widgets')

if (process.platform !== 'darwin') {
  console.log('The widgets are for macOS: nothing to build here')
  process.exit(0)
}

const read = (path) => readFileSync(path, 'utf8')
const config = JSON.parse(read(join(desktop, 'src-tauri/tauri.conf.json')))
// `tauri build --config …` can give the app another name to live under, and hands its changes on here.
const changes = JSON.parse(process.env.TAURI_CONFIG || '{}')
const identifier = changes.identifier ?? config.identifier
const version = changes.version ?? JSON.parse(read(join(desktop, 'package.json'))).version

function run(command, args, options = {}) {
  console.log(`$ ${command} ${args.join(' ')}`)
  execFileSync(command, args, { stdio: 'inherit', ...options })
}

try {
  execFileSync('xcrun', ['--find', 'xctest'], { stdio: 'ignore' })
} catch {
  console.error('The widgets need Xcode 16 or later. Install it and choose it with: sudo xcode-select -s /Applications/Xcode.app')
  process.exit(1)
}

icons()
const settings = [`THINGPRISM_IDENTIFIER=${identifier}`, `MARKETING_VERSION=${version.replace(/[^\d.].*$/, '')}`]
const project = ['-project', join(widgets, 'ThingPrismWidgets.xcodeproj'), '-quiet']
if (process.argv.includes('--test')) {
  test()
} else {
  build()
}

/** The logos of the web app as a catalog that SwiftUI shows sharp in every size. */
function icons() {
  const catalog = join(work, 'Icons.xcassets')
  rmSync(catalog, { recursive: true, force: true })
  mkdirSync(catalog, { recursive: true })
  const info = { author: 'xcode', version: 1 }
  writeFileSync(join(catalog, 'Contents.json'), JSON.stringify({ info }))
  const add = (file, name, coloured) => {
    const svg = read(file)
    const [open] = /<svg\b[^>]*>/.exec(svg)
    const viewBox = /viewBox="([^"]+)"/.exec(open)?.[1] ?? '0 0 24 24'
    const [, , width, height] = viewBox.split(/[\s,]+/)
    // Sizes in `em` mean something in a page only.
    const plain = open.replace(/\s(?:width|height|style)="[^"]*"/g, '').replace(/^<svg/, `<svg width="${width}" height="${height}"`)
    // One without a colour of its own takes that of the text, as in the page.
    coloured ??= /(?:fill|stroke|stop-color)="(?:#|url|(?!none|currentColor)[a-z])/i.test(svg)
    const folder = join(catalog, `${name}.imageset`)
    mkdirSync(folder)
    writeFileSync(join(folder, `${name}.svg`), svg.replace(open, plain).replace(/\bd="([^"]+)"/g, (_, path) => `d="${spelledOut(path)}"`))
    writeFileSync(
      join(folder, 'Contents.json'),
      JSON.stringify({
        images: [{ filename: `${name}.svg`, idiom: 'universal' }],
        info,
        properties: { 'preserves-vector-representation': true, 'template-rendering-intent': coloured ? 'original' : 'template' },
      }),
    )
  }
  for (const folder of ['providers', 'apps']) {
    const from = join(root, 'apps/web/src/assets/icons', folder)
    for (const file of readdirSync(from).filter((name) => name.endsWith('.svg'))) add(join(from, file), basename(file, '.svg'))
  }
  add(join(desktop, 'src-tauri/icons/tray-template.svg'), 'ThingPrism', false)
}

/**
 * A path with a space between all its numbers. The flags of an arc may be written without one (`a1 1 0 01.5 2`),
 * which the system reads as another number, and then draws something else or nothing.
 */
function spelledOut(path) {
  const number = /[\s,]*([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)/iy
  const flag = /[\s,]*([01])/y
  return path.replace(/([a-z])([^a-z]*(?:e[+-]?\d+[^a-z]*)*)/gi, (_, command, values) => {
    const out = []
    for (let at = 0; ; ) {
      const next = command.toLowerCase() === 'a' && [3, 4].includes(out.length % 7) ? flag : number
      next.lastIndex = at
      const found = next.exec(values)
      if (!found) break
      out.push(found[1])
      at = next.lastIndex
    }
    return `${command}${out.join(' ')} `
  })
}

function build() {
  const products = join(work, 'products')
  rmSync(products, { recursive: true, force: true })
  run('xcodebuild', [
    ...project,
    ...['-target', 'ThingPrismWidgets', '-target', 'thingprism_widgets', '-configuration', 'Release'],
    ...['ARCHS=arm64 x86_64', 'ONLY_ACTIVE_ARCH=NO', `SYMROOT=${products}`, `OBJROOT=${join(work, 'objects')}`],
    ...settings,
  ])

  rmSync(target, { recursive: true, force: true })
  mkdirSync(target, { recursive: true })
  const [extension, library] = ['ThingPrismWidgets.appex', 'libthingprism_widgets.dylib'].map((name) => {
    cpSync(join(products, 'Release', name), join(target, name), { recursive: true, verbatimSymlinks: true })
    return join(target, name)
  })
  // Without it a widget works and offers nothing to choose, which nobody would notice here.
  if (!existsSync(join(extension, 'Contents/Resources/Metadata.appintents/extract.actionsdata'))) {
    throw new Error('Xcode did not describe the choices of the widgets (Metadata.appintents)')
  }

  const entitlements = join(work, 'Entitlements.plist')
  writeFileSync(entitlements, read(join(widgets, 'Entitlements.plist')).replace('APP_IDENTIFIER', identifier))
  sign(library)
  sign(extension, '--entitlements', entitlements)
  console.log(`widgets: ${target} (${identifier}.widgets)`)
}

function sign(path, ...options) {
  const identity = process.env.APPLE_SIGNING_IDENTITY || '-'
  const time = identity === '-' ? '--timestamp=none' : '--timestamp'
  run('codesign', ['--force', '--sign', identity, '--options', 'runtime', time, ...options, path])
  run('codesign', ['--verify', '--strict', path])
}

function test() {
  const pictures = process.env.WIDGET_PICTURES
  run('xcodebuild', ['test', ...project, '-scheme', 'Tests', '-destination', 'platform=macOS', '-derivedDataPath', join(work, 'tests'), ...settings], {
    // xcodebuild hands on to the tests what begins with TEST_RUNNER_.
    env: { ...process.env, ...(pictures && { TEST_RUNNER_WIDGET_PICTURES: resolve(pictures) }) },
  })
}
