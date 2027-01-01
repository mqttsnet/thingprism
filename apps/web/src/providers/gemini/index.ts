import { defineVendor } from '../vendor'

export default defineVendor({
  id: 'gemini',
  installGuide: 'https://geminicli.com/docs/get-started/installation/',
  switchNote: 'gemini.switchNote',
  maker: 'google',
  gateway: {
    name: 'Gemini CLI',
    icon: 'gemini',
    // A Google sign-in that was chosen once wins over the key, so the choice belongs to it.
    config: (address, key) => `# ~/.gemini/.env
GEMINI_API_KEY=${key}
GOOGLE_GEMINI_BASE_URL=${address}

# ~/.gemini/settings.json
{ "security": { "auth": { "selectedType": "gemini-api-key" } } }`,
    alias: 'gemini-*',
  },
})
