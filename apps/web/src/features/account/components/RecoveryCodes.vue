<script setup lang="ts">
import { computed } from 'vue'

import { useSession } from '@/app/auth/session'
import { t } from '@/shared/i18n/text'
import { copyText } from '@/shared/lib/clipboard'
import { saveFile } from '@/shared/lib/download'
import { toastDone, toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

/** The recovery codes, on the only occasion they can be seen. */
const props = defineProps<{ codes: readonly string[] }>()
const session = useSession()

const text = computed(() => [t('account.codes.fileTitle', { email: session.user?.email ?? '' }), t('account.codes.use'), '', ...props.codes, ''].join('\n'))

async function copy() {
  if (await copyText(text.value)) toastDone(t('ui.copied', { name: t('auth.recoveryCode') }))
  else toastError(t('ui.copyBlocked'))
}
</script>

<template>
  <p class="tp-sub">{{ t('account.codes.use') }} <b>{{ t('account.codes.once') }}</b></p>
  <ul data-testid="recovery-codes">
    <li v-for="code in codes" :key="code"><code>{{ code }}</code></li>
  </ul>
  <div class="tp-row">
    <UiButton icon="copy" @click="copy">{{ t('common.copy') }}</UiButton>
    <UiButton icon="down2" @click="saveFile('thingprism-recovery-codes.txt', text, 'text/plain;charset=utf-8')">{{ t('account.codes.save') }}</UiButton>
  </div>
</template>

<style scoped>
p {
  margin-top: 12px;
  line-height: 1.6;
}

b {
  color: var(--tp-text);
  font-weight: 600;
}

ul {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 6px 16px;
  margin: 14px 0;
  padding: 14px 16px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  list-style: none;
}

code {
  font-family: var(--tp-mono);
  font-size: 13.5px;
}
</style>
