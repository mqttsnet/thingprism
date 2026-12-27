import { defineMessages } from '@/shared/i18n'

export default defineMessages({
  'zh-CN': {
    welcome: {
      window: '欢迎',
      title: '所有 AI 账号，一眼看清',
      local: '不用注册，数据都在这台电脑上',
      looking: '正在看这台电脑上有没有登录过的工具',
      signedIn: '已登录的 {tool}',
      take: '加入这个账号 | 加入这 {count} 个账号',
      untouched: '只是记下来，工具里的登录原样不动',
      none: '这台电脑上没有找到登录过的工具',
      add: '添加账号',
      later: '先不加',
      added: '已加入 {count} 个账号',
    },
  },
  en: {
    welcome: {
      window: 'Welcome',
      title: 'All your AI accounts at a glance',
      local: 'No sign-up. Everything stays on this computer',
      looking: 'Looking for tools that are signed in on this computer',
      signedIn: '{tool}, signed in',
      take: 'Add this account | Add these {count} accounts',
      untouched: 'They are only listed; the sign-ins in the tools stay as they are',
      none: 'No signed-in tool was found on this computer',
      add: 'Add an account',
      later: 'Not now',
      added: '{count} account added | {count} accounts added',
    },
  },
})
