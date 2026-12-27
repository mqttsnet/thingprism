import { defineMessages } from '@/shared/i18n'

/** Vendors that are called something else in another language; the others go by the server's name. */
export default defineMessages({
  'zh-CN': { vendorNames: { bytedance: '豆包', qwen: '通义千问', zhipu: '智谱', custom: '其他' } },
  en: { vendorNames: { bytedance: 'Doubao', qwen: 'Qwen', zhipu: 'Zhipu', custom: 'Other' } },
})
