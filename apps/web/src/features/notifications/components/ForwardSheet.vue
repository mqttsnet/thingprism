<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { ApiError, errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import PillFilter from '@/shared/ui/PillFilter.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { placeName, PLACES, placeText, WITH_SECRET, type ForwardPlace, type ForwardTargetIn } from '../forwards'

/** Adding a place to forward to: which service, its address, and a first message that has to arrive. */
const props = defineProps<{ add: (body: ForwardTargetIn) => Promise<unknown> }>()
const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{ added: [name: string] }>()

const place = ref<ForwardPlace>('wecom')
const address = ref('')
const secret = ref('')
const error = ref<string | null>(null)
const sending = ref(false)
const options = computed(() => PLACES.map((value) => ({ value, label: placeName(value) })))
const wantsSecret = computed(() => WITH_SECRET.has(place.value))

watch(open, (is) => {
  if (is) address.value = secret.value = ''
})
watch([place, address, secret, open], () => (error.value = null))

async function send() {
  if (!/^https?:\/\/.{4,}/i.test(address.value.trim())) {
    error.value = t('notifications.forward.incomplete')
    return
  }
  sending.value = true
  try {
    await props.add({ place: place.value, address: address.value.trim(), secret: (wantsSecret.value && secret.value.trim()) || null, categories: null })
    open.value = false
    emit('added', placeName(place.value))
  } catch (problem) {
    error.value = problem instanceof ApiError ? errorText(problem, t('common.failed')) : t('common.failed')
  } finally {
    sending.value = false
  }
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('notifications.forward.title')" :width="640">
    <form id="forward-form" novalidate @submit.prevent="send">
      <PillFilter v-model="place" :options="options" :label="t('notifications.forward.title')" />
      <TextField
        :key="place"
        v-model="address"
        :label="placeText(place, 'address')"
        placeholder="https://…"
        :hint="placeText(place, 'addressHint')"
        :error="error"
        type="url"
        mono
        autofocus
      />
      <TextField v-if="wantsSecret" v-model="secret" :label="placeText(place, 'secret')" type="password" mono autocomplete="new-password" />
      <p class="tp-sub">{{ t('notifications.forward.sealed') }}</p>
    </form>
    <template #footer>
      <UiButton kind="primary" wide type="submit" form="forward-form" :loading="sending" data-testid="forward-add">{{ t('notifications.forward.send') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
form {
  display: grid;
}

form > .tp-sub {
  margin-top: 12px;
}
</style>
