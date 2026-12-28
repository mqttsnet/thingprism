/** Where ThingPrism comes from: the build, the repository, the community and the copyright line. */

/** The version this page was built as (apps/web/package.json, kept equal to /VERSION). */
export const BUILD_VERSION: string = __THINGPRISM_VERSION__

export const REPOSITORY = 'mqttsnet/thingprism'

export const LINKS = {
  repository: 'https://github.com/mqttsnet/thingprism',
  issues: 'https://github.com/mqttsnet/thingprism/issues',
  releases: 'https://github.com/mqttsnet/thingprism/releases',
  license: 'https://github.com/mqttsnet/thingprism/blob/main/LICENSE',
  notices: 'https://github.com/mqttsnet/thingprism/blob/main/THIRD_PARTY_NOTICES.md',
  dockerHub: 'https://hub.docker.com/r/mqttsnet/thingprism',
  community: 'https://mqttsnet.com',
  thinglinks: 'https://github.com/mqttsnet/thinglinks',
} as const

/**
 * A document of the repository as it is for this version. Only a published one has a tag; a build of one's
 * own, and the ones that still call themselves 0.0.x, read what stands on main.
 */
export function documentUrl(path: string, deployment: string, version = BUILD_VERSION): string {
  const published = deployment !== 'source' && !version.startsWith('0.0.')
  return `${LINKS.repository}/blob/${published ? `v${version}` : 'main'}/${path}`
}

/** From 0.1 back to 0.0.x, for both databases. */
export const wayBack = (deployment: string) =>
  documentUrl('docs/release-maintenance.md#:~:text=%E4%BB%8E%200.0.x%20%E5%8D%87%E7%BA%A7%E5%88%B0%200.1', deployment)

export const COMMUNITY = {
  name: 'MqttsNet',
  site: 'mqttsnet.com',
  wechat: 'MqttsNet',
  email: 'mqttsnet@163.com',
} as const

export const COPYRIGHT = 'Copyright © 2026-present MqttsNet'
export const LICENSE_NAME = 'Apache License 2.0'

/** The release page of one version. */
export function releaseUrl(version: string): string {
  return `${LINKS.releases}/tag/v${version}`
}
