import { describe, expect, it } from 'vitest'

import { compareVersions, isNewer, versionJump } from './versions'

function memory(): Pick<Storage, 'getItem' | 'setItem'> {
  const data = new Map<string, string>()
  return { getItem: (k) => data.get(k) ?? null, setItem: (k, v) => void data.set(k, v) }
}

describe('versions', () => {
  it('orders like semantic versioning', () => {
    const ordered = ['0.0.4', '0.0.5-rc.1', '0.0.5-rc.2', '0.0.5-rc.10', '0.0.5', '0.1.0', '1.0.0']
    const shuffled = [...ordered].reverse().sort((a, b) => compareVersions(a, b)!)
    expect(shuffled).toEqual(ordered)
    expect(isNewer('v0.0.5', '0.0.4')).toBe(true)
    expect(isNewer('0.0.4', '0.0.4')).toBe(false)
    expect(isNewer('0.0.5-rc.1', '0.0.5')).toBe(false)
    expect(compareVersions('dev', '0.0.4')).toBeNull()
  })

  it('says once that this browser now runs a newer version', () => {
    const storage = memory()
    expect(versionJump('0.0.4', storage)).toBeNull() // first visit: nothing to compare with
    expect(versionJump('0.0.4', storage)).toBeNull()
    expect(versionJump('0.0.5', storage)).toBe('0.0.4')
    expect(versionJump('0.0.5', storage)).toBeNull()
    expect(versionJump('0.0.3', storage)).toBeNull() // a downgrade is not an update
    expect(versionJump('0.0.4', undefined)).toBeNull()
  })
})
