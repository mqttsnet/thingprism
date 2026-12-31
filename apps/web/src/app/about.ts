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
