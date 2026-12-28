import { describe, expect, it } from 'vitest'

import { documentUrl } from './about'

describe('documentUrl', () => {
  const of = (deployment: string, version: string) => documentUrl('docs/x.md', deployment, version).split('/blob/')[1]

  it('is that of the published version', () => {
    expect(of('docker', '0.1.0')).toBe('v0.1.0/docs/x.md')
    expect(of('desktop', '0.1.0-rc.1')).toBe('v0.1.0-rc.1/docs/x.md')
  })

  it('is main where there is no tag with this document', () => {
    expect(of('source', '0.1.0')).toBe('main/docs/x.md')
    expect(of('docker', '0.0.9')).toBe('main/docs/x.md')
  })
})
