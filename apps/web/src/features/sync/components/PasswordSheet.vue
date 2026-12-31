<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import OwnPassword from '@/features/account/components/OwnPassword.vue'
import { errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

/** One's own password before something that hands the list to somebody, as for an export. */
export interface Asked {
  title: string
  description?: string
  action: string
  /** Fails when the password is wrong; then it is asked again. */
  run: (password: string) => Promise<void>
}
const asked = defineModel<Asked | null>('asked', { required: true })
const open = computed({ get: () => asked.value !== null, set: (is) => is || (asked.value = null) })
const password = ref('')
const wrong = ref<string | null>(null)
const busy = ref(false)
watch(open, () => {
  password.value = ''
  wrong.value = null
})
watch(password, () => (wrong.value = null))

async function go() {
  busy.value = true
  try {
    await asked.value?.run(password.value)
    asked.value = null
  } catch (error) {
    wrong.value = errorText(error, t('common.failed'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Sheet v-model:open="open" :title="asked?.title" :description="asked?.description" :width="460">
    <form id="tp-sync-password" @submit.prevent="go">
      <OwnPassword v-model="password" :label="t('sync.invite.password')" :error="wrong" />
    </form>
    <template #footer>
      <UiButton kind="primary" wide type="submit" form="tp-sync-password" :loading="busy" :disabled="!password">{{ asked?.action }}</UiButton>
    </template>
  </Sheet>
</template>
