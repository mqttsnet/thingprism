#!/usr/bin/env node
// Propagate the product version in /VERSION to every manifest. `--check` only verifies (CI).
import { readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const version = readFileSync(join(root, 'VERSION'), 'utf8').trim()
const check = process.argv.includes('--check')

if (!/^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/.test(version)) {
  console.error(`VERSION is not semver: ${version}`)
  process.exit(1)
}

// The app stores take a plain X.Y.Z (iOS) and an increasing integer build number (both stores).
const [major, minor, patch] = version.split('-')[0].split('.').map(Number)
const marketing = `${major}.${minor}.${patch}`
const buildNumber = String(major * 1_000_000 + minor * 1_000 + patch)

const targets = [
  ['package.json', /("version":\s*")[^"]+(")/],
  ['apps/web/package.json', /("version":\s*")[^"]+(")/],
  ['apps/phone/package.json', /("version":\s*")[^"]+(")/],
  ['apps/desktop/package.json', /("version":\s*")[^"]+(")/],
  ['e2e/package.json', /("version":\s*")[^"]+(")/],
  ['server/pyproject.toml', /^(version\s*=\s*")[^"]+(")/m],
  ['apps/mobile/package.json', /("version":\s*")[^"]+(")/],
  ['apps/mobile/android/app/build.gradle', /(versionName ")[^"]+(")/, marketing],
  ['apps/mobile/android/app/build.gradle', /(versionCode )\d+()/, buildNumber],
  ['apps/mobile/ios/App/App.xcodeproj/project.pbxproj', /(MARKETING_VERSION = )[^;]+(;)/g, marketing],
  ['apps/mobile/ios/App/App.xcodeproj/project.pbxproj', /(CURRENT_PROJECT_VERSION = )[^;]+(;)/g, buildNumber],
]

let drift = false
for (const [file, pattern, value = version] of targets) {
  const path = join(root, file)
  const text = readFileSync(path, 'utf8')
  const current = text.match(pattern)?.[0]
  const next = text.replace(pattern, `$1${value}$2`)
  if (next === text) continue
  drift = true
  if (check) console.error(`${file}: ${current} (expected ${value})`)
  else writeFileSync(path, next)
}

if (check && drift) process.exit(1)
console.log(check ? `versions match ${version}` : `synced ${version}`)
