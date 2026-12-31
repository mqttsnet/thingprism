<script setup lang="ts">
import { computed, ref } from 'vue'

import { vendor } from '@/providers/registry'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import CopyRow from '@/shared/ui/CopyRow.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import type { SignIn } from '../../api'
import { normalizeCallbackPaste } from '../../signInForm'

/** Sign in anywhere with a link, then hand over what the page answered (supports one-click clipboard paste). */
const props = defineProps<{ signIn: SignIn; busy: boolean }>()
const emit = defineEmits<{ paste: [text: string] }>()

const text = ref('')
const empty = ref(false)
const words = computed(() => vendor(props.signIn.provider).paste)
const error = computed(() => (empty.value ? t('signIn.link.empty') : reasonText(props.signIn.message) || null))

function finish() {
  const normalized = normalizeCallbackPaste(text.value)
  text.value = normalized
  empty.value = !normalized
  if (!empty.value) emit('paste', normalized)
}

async function pasteAndFinish() {
  if (!navigator.clipboard?.readText) {
    toastError(t('signIn.link.clipboardBlocked'))
    return
  }
  try {
    const raw = await navigator.clipboard.readText()
    const normalized = normalizeCallbackPaste(raw)
    if (!normalized) {
      empty.value = true
      return
    }
    text.value = normalized
    empty.value = false
    emit('paste', normalized)
  } catch {
    toastError(t('signIn.link.clipboardBlocked'))
  }
}
</script>

<template>
  <form @submit.prevent="finish">
    <ol>
      <li>
        <span>{{ t('signIn.link.open') }}</span>
        <CopyRow v-if="signIn.url" :name="t('signIn.link.address')" :value="signIn.url" />
        <UiButton v-if="signIn.url" kind="link" icon="open" @click="openExternal(signIn.url)">{{ t('signIn.link.openHere') }}</UiButton>
      </li>
      <li>
        <TextField
          v-model="text"
          :label="t(words?.question ?? 'signIn.link.paste')"
          :placeholder="t(words?.placeholder ?? 'signIn.link.placeholder')"
          :error="error"
          autocomplete="off"
          mono
          @update:model-value="empty = false"
        />
      </li>
    </ol>
    <p class="tp-sub promise">{{ t('signIn.link.promise') }}</p>
    <div class="submit-row">
      <UiButton kind="primary" type="submit" wide :loading="busy">{{ t('signIn.link.finish') }}</UiButton>
      <UiButton type="button" wide icon="copy" :disabled="busy" @click="pasteAndFinish">{{ t('signIn.link.pasteAndFinish') }}</UiButton>
    </div>
  </form>
</template>

<style scoped>
ol {
  counter-reset: step;
}

li {
  position: relative;
  min-width: 0;
  margin-top: 18px;
  padding-left: 34px;
  line-height: 1.5;
  counter-increment: step;
}

li::before {
  position: absolute;
  top: 0;
  left: 0;
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: var(--tp-text);
  color: var(--tp-surface);
  font-size: 12px;
  font-weight: 600;
  content: counter(step);
}

li :deep(.field) {
  margin-top: 0;
}

.promise {
  margin: 14px 0 18px 34px;
}

.submit-row {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
</style>
