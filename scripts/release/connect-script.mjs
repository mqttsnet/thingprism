#!/usr/bin/env node
// connect.sh of a release: the script in deploy/headless/connect.sh with the version and the checksums of the
// two programs it fetches. They are known only once both are built, so the release makes it then.
//
//   node scripts/release/connect-script.mjs <dir> <out-file>   # <dir> holds both programs, as they are released
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'
import { basename, dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '../..')
export const TEMPLATE = join(ROOT, 'deploy/headless/connect.sh')
export const ARCHES = { X64: 'x64', ARM64: 'arm64' }

export const programName = (version, arch) => `ThingPrism_${version}_linux-${arch}.tar.gz`

export function connectScript(template, version, sums) {
  if (!/^\d+\.\d+\.\d+(-[0-9A-Za-z.]+)?$/.test(version)) throw new Error(`not a version: ${version}`)
  let text = template.replaceAll('@VERSION@', version)
  for (const [name, arch] of Object.entries(ARCHES)) {
    const sum = sums[arch]
    if (!/^[0-9a-f]{64}$/.test(sum ?? '')) throw new Error(`no checksum for linux-${arch}`)
    if (!text.includes(`@SHA256_${name}@`)) throw new Error(`the template has no place for linux-${arch}`)
    text = text.replaceAll(`@SHA256_${name}@`, sum)
  }
  const left = text.match(/@[A-Z0-9_]+@/)
  if (left) throw new Error(`${left[0]} was not filled in`)
  return text
}

export function build(dir, version, template = readFileSync(TEMPLATE, 'utf8')) {
  const sums = Object.fromEntries(
    Object.values(ARCHES).map((arch) => {
      const file = join(dir, programName(version, arch))
      const data = readFileSync(file)
      if (data.length === 0) throw new Error(`${file} is empty`)
      return [arch, createHash('sha256').update(data).digest('hex')]
    }),
  )
  return connectScript(template, version, sums)
}

if (process.argv[1] && basename(process.argv[1]) === basename(fileURLToPath(import.meta.url))) {
  try {
    const [dir, out] = process.argv.slice(2)
    if (!dir || !out) throw new Error('usage: connect-script.mjs <dir> <out-file>')
    const version = readFileSync(join(ROOT, 'VERSION'), 'utf8').trim()
    writeFileSync(out, build(dir, version), { mode: 0o644 })
    console.log(`${out}: ThingPrism ${version}`)
  } catch (error) {
    console.error(`connect-script: ${error.message}`)
    process.exit(1)
  }
}
