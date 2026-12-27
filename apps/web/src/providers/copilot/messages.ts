import { defineMessages } from '@/shared/i18n'

export default defineMessages({
  'zh-CN': {
    copilot: {
      existing:
        '先在终端里运行 copilot login 登录。它把登录放在系统的钥匙串里，不同账号不保证能分开，所以一台电脑只能加一个账号；它也不保证完全走代理，所以这个账号不能带代理',
    },
  },
  en: {
    copilot: {
      existing:
        'First sign in by running copilot login in a terminal. It keeps sign-ins in the key store of the system, where accounts are not sure to stay apart, so a computer holds one account. Nor is it sure to keep to a proxy, so this account cannot have one',
    },
  },
})
