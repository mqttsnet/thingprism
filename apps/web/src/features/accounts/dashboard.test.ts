import { describe, expect, it } from 'vitest'

import { accountAttention } from './dashboard'
import { account } from './testAccount'

describe('accounts on the 工作台', () => {
  it('counts each state a member has to act on, most urgent first, linking to the filtered list', () => {
    const items = accountAttention(
      [
        account({ id: '1', status: 'logged_out' }),
        account({ id: '2', status: 'logged_out' }),
        account({ id: '3', status: 'needs_verification' }),
        account({ id: '4' }, { runner_online: false }),
        account({ id: '5', paused: true }),
        account({ id: '6' }),
      ],
      'w1',
    )
    expect(items.map((i) => [i.label, i.tone])).toEqual([
      ['1 个账号的执行节点离线', 'error'],
      ['1 个账号需要处理平台验证', 'warning'],
      ['2 个账号需要登录', 'warning'],
      ['1 个账号暂停了发布', 'info'],
    ])
    expect(items[2]!.to).toEqual({ name: 'accounts', params: { workspaceId: 'w1' }, query: { state: 'logged_out' } })
  })

  it('leaves out accounts the member may not use, and says nothing when all is well', () => {
    expect(accountAttention([account({ status: 'logged_out', can_use: false })], 'w1')).toEqual([])
    expect(accountAttention([account()], 'w1')).toEqual([])
  })

  it('does not call a disabled account offline', () => {
    expect(accountAttention([account({ status: 'disabled' }, { runner_online: false })], 'w1')).toEqual([])
  })
})
