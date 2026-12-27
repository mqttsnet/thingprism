import { defineMessages } from '@/shared/i18n'

export default defineMessages({
  'zh-CN': {
    lock: {
      title: '已锁定',
      hint: '离开了一会儿，确认是你本人再继续',
      open: '解锁',
      reason: '解锁 ThingPrism',
      failed: '系统没有响应，请再试一次',
    },
    tray: {
      open: '开着的窗口',
      start: '用号池开一个窗口',
      balance: '余额 {amount}',
      poolEmpty: '{name} · 现在没有能用的账号',
      quit: {
        title: '退出 ThingPrism？',
        windows: '有 {count} 个窗口开着。退出后它们继续运行，但额度用完时不会自动换号，也不再提醒你。',
        gateway: '通过网关连着的应用会断开。',
        yes: '退出',
      },
    },
  },
  en: {
    lock: {
      title: 'Locked',
      hint: 'You were away for a while. Confirm that it is you to go on',
      open: 'Unlock',
      reason: 'unlock ThingPrism',
      failed: 'The system did not answer. Please try again',
    },
    tray: {
      open: 'Open windows',
      start: 'Open a window with a pool',
      balance: '{amount} left',
      poolEmpty: '{name} · no usable account now',
      quit: {
        title: 'Quit ThingPrism?',
        windows:
          '{count} window is open. It keeps running, but its account is not changed when the quota runs out, and nothing reminds you any more. | {count} windows are open. They keep running, but their accounts are not changed when the quota runs out, and nothing reminds you any more.',
        gateway: 'Programs connected through the gateway are cut off.',
        yes: 'Quit',
      },
    },
  },
})
