import type { Schemas } from '@/shared/api/client'

export type Protocol = Schemas['Protocol']

export const PROTOCOL_LABELS: Record<Protocol, string> = {
  openai: 'OpenAI 协议',
  anthropic: 'Anthropic 协议',
}

export const PROTOCOL_HINTS: Record<Protocol, string> = {
  openai: 'Chat Completions，兼容绝大多数服务和本地模型',
  anthropic: 'Messages，Claude 原生格式',
}

/** Known services: picking one fills in the address for the chosen protocol. */
export interface ProviderPreset {
  key: string
  name: string
  description: string
  protocols: Protocol[]
  baseUrls: Partial<Record<Protocol, string>>
  /** Where an administrator creates an API key. */
  keyUrl?: string
  docsUrl?: string
  keyRequired: boolean
  recommended?: boolean
}

export const THINGROUTE: ProviderPreset = {
  key: 'thingroute',
  name: 'ThingRoute',
  description: '一个地址接入 Claude、GPT、Gemini、DeepSeek 等主流模型，同时支持 OpenAI 与 Anthropic 两种协议。',
  protocols: ['openai', 'anthropic'],
  baseUrls: { openai: 'https://thingroute.com/v1', anthropic: 'https://thingroute.com' },
  keyUrl: 'https://thingroute.com/keys',
  docsUrl: 'https://docs.thingroute.com',
  keyRequired: true,
  recommended: true,
}

export const PRESETS: ProviderPreset[] = [
  THINGROUTE,
  {
    key: 'openai',
    name: 'OpenAI',
    description: 'GPT 系列模型。',
    protocols: ['openai'],
    baseUrls: { openai: 'https://api.openai.com/v1' },
    keyUrl: 'https://platform.openai.com/api-keys',
    keyRequired: true,
  },
  {
    key: 'anthropic',
    name: 'Anthropic',
    description: 'Claude 系列模型。',
    protocols: ['anthropic'],
    baseUrls: { anthropic: 'https://api.anthropic.com' },
    keyUrl: 'https://console.anthropic.com/settings/keys',
    keyRequired: true,
  },
  {
    key: 'deepseek',
    name: 'DeepSeek',
    description: 'DeepSeek 对话与推理模型。',
    protocols: ['openai'],
    baseUrls: { openai: 'https://api.deepseek.com/v1' },
    keyUrl: 'https://platform.deepseek.com/api_keys',
    keyRequired: true,
  },
  {
    key: 'ollama',
    name: 'Ollama',
    description: '本机或局域网运行的开源模型，不需要密钥。Docker 中访问本机请用 host.docker.internal。',
    protocols: ['openai'],
    baseUrls: { openai: 'http://host.docker.internal:11434/v1' },
    keyRequired: false,
  },
  {
    key: 'custom',
    name: '其他服务',
    description: '任何兼容 OpenAI 或 Anthropic 接口的服务，例如 vLLM、LM Studio、企业网关。',
    protocols: ['openai', 'anthropic'],
    baseUrls: {},
    keyRequired: false,
  },
]

/** The preset a saved configuration came from, judged by its address. */
export function presetFor(baseUrl: string): ProviderPreset {
  const host = (url: string) => {
    try {
      return new URL(url).host
    } catch {
      return ''
    }
  }
  const target = host(baseUrl)
  return (
    PRESETS.find((p) => Object.values(p.baseUrls).some((url) => url && host(url) === target)) ??
    PRESETS.find((p) => p.key === 'custom')!
  )
}
