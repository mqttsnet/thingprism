import { mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import CliSwitchSheet from './CliSwitchSheet.vue'

const pools = ref<unknown[] | undefined>()
const accounts = ref<unknown[]>([])
const applied = vi.fn(async () => ({ account_name: 'x', config_path: '~/.claude/settings.json' }))

vi.mock('@/app/useWorkspace', () => ({ useWorkspace: () => ({ allowed: () => true, workspace: ref({ features: ['gateway'] }) }) }))
vi.mock('@/features/accounts/api', () => ({ useAccounts: () => ({ data: accounts }) }))
vi.mock('@/features/accounts/vendors', () => ({ useVendors: () => ({ providerById: ref(new Map()) }) }))
vi.mock('@/features/gateway/api', () => ({ useGatewayModels: () => ({ data: ref([]) }) }))
vi.mock('@/features/pools/api', () => ({ usePools: () => ({ data: pools }) }))
vi.mock('../api', () => ({ useDeviceApi: () => ({ applyToolGateway: applied }) }))

const pool = (id: string, members: number) => ({ id, name: id, use: 'gateway', members: Array(members).fill({ account_id: 'k' }) })
const sheet = () =>
  mount(CliSwitchSheet, {
    props: { open: true, device: { id: 'd' } as never, provider: { id: 'claude', name: 'Claude Code' } as never },
    global: { stubs: { Sheet: { template: '<div><slot /><slot name="footer" /></div>' }, SelectField: { props: ['modelValue'], template: '<i class="target">{{ modelValue }}</i>' }, ModelFields: { props: ['nobody'], template: '<i class="nobody">{{ nobody }}</i>' } } },
  })

describe('switching a tool', () => {
  beforeEach(() => {
    accounts.value = [{ id: 'k', kind: 'api', provider: 'x', name: 'K', logins: [] }]
    pools.value = [pool('empty', 0), pool('full', 1)]
  })

  it('begins with a pool that works, also where it is shown open at once', async () => {
    const page = sheet()
    await nextTick()
    expect(page.get('.target').text()).toBe('pool:full')
    expect(page.get('button').attributes('disabled')).toBeUndefined()
  })

  it('waits for pools that come later', async () => {
    pools.value = undefined
    accounts.value = []
    const page = sheet()
    await nextTick()
    expect(page.get('.target').text(), 'nobody could answer').toBe('pool:all')
    expect(page.get('button').attributes('disabled')).toBeDefined()
  })

  it('does not write settings that lead to a pool nobody is in', async () => {
    pools.value = [pool('empty', 0)]
    accounts.value = []
    const page = sheet()
    await nextTick()
    expect(page.get('.nobody').text()).toBe('true')
    expect(page.get('button').attributes('disabled')).toBeDefined()
  })
})
