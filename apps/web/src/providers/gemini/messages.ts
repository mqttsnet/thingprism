import { defineMessages } from '@/shared/i18n'

export default defineMessages({
  'zh-CN': { gemini: { switchNote: '切换期间 Gemini CLI 不读项目自己的 .env，还原后照旧' } },
  en: { gemini: { switchNote: 'While it is switched, Gemini CLI does not read a project’s own .env. Undo brings that back' } },
})
