import { defineMessages } from '@/shared/i18n'

/** Vendors and products that are called something else in another language; the others go by the server's name. */
export default defineMessages({
  'zh-CN': {
    vendorNames: { bytedance: '豆包', alibaba: '通义千问', tencent: '腾讯元宝', zhipu: '智谱清言', custom: '其他' },
    /** Of models, where the vendor itself goes by the name of its site. */
    makerNames: { meta: 'Meta', tencent: '腾讯混元', zhipu: '智谱' },
    providerNames: { doubao: '豆包', doubao_web: '豆包', qwen: '通义千问', qwen_web: '通义千问', yuanbao: '腾讯元宝', zhipu: '智谱 GLM', chatglm: '智谱清言', custom: '自定义' },
  },
  en: {
    vendorNames: { bytedance: 'Doubao', alibaba: 'Qwen', tencent: 'Yuanbao', zhipu: 'ChatGLM', custom: 'Other' },
    makerNames: { meta: 'Meta', tencent: 'Tencent Hunyuan', zhipu: 'Zhipu' },
    providerNames: { doubao: 'Doubao', doubao_web: 'Doubao', qwen: 'Qwen', qwen_web: 'Qwen', yuanbao: 'Yuanbao', zhipu: 'Zhipu GLM', chatglm: 'ChatGLM', custom: 'Custom' },
  },
})
