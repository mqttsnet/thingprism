import js from '@eslint/js'
import vue from 'eslint-plugin-vue'
import globals from 'globals'
import tseslint from 'typescript-eslint'

export default tseslint.config(
  {
    ignores: [
      '**/dist/**',
      '**/node_modules/**',
      '**/generated/**',
      '**/target/**',
      'server/**',
      'apps/desktop/.build/**',
      'apps/mobile/android/**',
      'apps/mobile/ios/**',
      'apps/mobile/build/**',
      'e2e/test-results/**',
      'e2e/playwright-report/**',
      '.claude/**',
    ],
  },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  ...vue.configs['flat/recommended'],
  {
    files: ['**/*.vue'],
    languageOptions: { parserOptions: { parser: tseslint.parser } },
  },
  {
    languageOptions: { globals: { ...globals.browser, ...globals.node } },
    rules: {
      'vue/multi-word-component-names': 'off',
      'vue/max-attributes-per-line': 'off',
      'vue/singleline-html-element-content-newline': 'off',
      'vue/html-self-closing': 'off',
    },
  },
  {
    // Ionic's components are web components: `slot="start"` places an element in their shadow DOM,
    // not a Vue slot (Ionic's own lint setup turns this rule off).
    files: ['apps/phone/**/*.vue'],
    rules: { 'vue/no-deprecated-slot-attribute': 'off' },
  },
)
