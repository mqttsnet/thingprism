import { defineVendor } from '../vendor'

export default defineVendor({
  id: 'claude',
  installGuide: 'https://code.claude.com/docs/en/setup',
  desktopNote: 'claude.desktopNote',
  paste: { question: 'claude.paste', placeholder: 'claude.code' },
  gateway: {
    name: 'Claude Code',
    icon: 'claude',
    config: (address, key) => `ANTHROPIC_BASE_URL=${address}\nANTHROPIC_AUTH_TOKEN=${key}`,
    alias: 'claude-*',
  },
})
