import { defineVendor } from '../vendor'

export default defineVendor({
  id: 'copilot',
  installGuide: 'https://docs.github.com/copilot/how-tos/copilot-cli/set-up-copilot-cli/install-copilot-cli',
  signInHints: { existing: 'copilot.existing' },
})
