import { defineVendor } from '../vendor'

export default defineVendor({
  id: 'claude',
  installGuide: 'https://code.claude.com/docs/en/setup',
  desktopNote: 'claude.desktopNote',
  paste: { question: 'claude.paste', placeholder: 'claude.code' },
  gateway: {
    name: 'Claude Code',
    icon: 'claude',
    file: '~/.claude/settings.json',
    config: (address, key) => JSON.stringify({ env: { ANTHROPIC_BASE_URL: address, ANTHROPIC_AUTH_TOKEN: key } }, null, 2),
    alias: 'claude-*',
  },
})
