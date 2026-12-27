import { defineMessages } from '@/shared/i18n'

/** Vendors that are called something else in another language; the others go by the server's name. */
export default defineMessages({
  'zh-CN': { vendorNames: { bytedance: '豆包', alibaba: '千问', tencent: '腾讯', zhipu: '智谱', custom: '其他' } },
  en: { vendorNames: { bytedance: 'Doubao', alibaba: 'Qwen', tencent: 'Tencent', zhipu: 'Zhipu', custom: 'Other' } },
})
