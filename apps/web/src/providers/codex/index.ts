import { defineVendor } from '../vendor'

export default defineVendor({
  id: 'codex',
  installGuide: 'https://developers.openai.com/codex/cli',
  resetPage: 'https://chatgpt.com/codex/settings/usage',
  signInHints: { device_code: 'codex.deviceCode' },
  gateway: {
    name: 'Codex',
    icon: 'openai',
    file: '~/.codex/config.toml',
    config: (address, key) => `model_provider = "thingprism"

[model_providers.thingprism]
name = "ThingPrism"
base_url = "${address}/v1"
wire_api = "responses"
experimental_bearer_token = "${key}"`,
  },
})
