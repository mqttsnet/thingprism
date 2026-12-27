import { defineMessages } from '@/shared/i18n'

export default defineMessages({
  'zh-CN': {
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
