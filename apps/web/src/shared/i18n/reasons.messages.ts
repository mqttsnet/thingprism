import { defineMessages } from './index'

/**
 * The words for every code the server answers with (contracts/reasons.json): states, refusals and
 * the steps of a log. ./reasons.test.ts fails when one is missing or takes other values.
 */
export default defineMessages({
  'zh-CN': { reasons: { unknown: '原因不明' } },
  en: { reasons: { unknown: 'Unknown reason' } },
})
