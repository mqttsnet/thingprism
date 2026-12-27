import { defineVendor } from '../vendor'

export default defineVendor({
  id: 'codex',
  signInHints: { device_code: 'codex.deviceCode' },
  gateway: {
    name: 'Codex',
    icon: 'openai',
    config: (address) => `model_provider = "thingprism"

[model_providers.thingprism]
name = "ThingPrism"
base_url = "${address}/v1"
env_key = "THINGPRISM_KEY"
wire_api = "responses"`,
  },
})
