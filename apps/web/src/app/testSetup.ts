import { beforeEach } from 'vitest'

import { applyLanguage } from '@/shared/i18n/text'

import './i18n'

/** Every test starts in Chinese, whatever the machine speaks; tests of English say so. */
applyLanguage('zh-CN')
beforeEach(() => applyLanguage('zh-CN'))
