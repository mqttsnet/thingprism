<script setup lang="ts">
import { ref } from 'vue'

import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import TextField from '@/shared/ui/TextField.vue'

import { serverIsHere } from '../state'

/** The file and its password. A file can be dropped here as well. */
defineProps<{ fileName: string; fileError: string | null; passwordError: string | null }>()
const password = defineModel<string>('password', { required: true })
const emit = defineEmits<{ file: [file: File]; open: [] }>()

const { host, hostname } = window.location
const away = !serverIsHere(hostname)
const input = ref<HTMLInputElement | null>(null)
const over = ref(false)

function take(files: FileList | null | undefined) {
  const file = files?.[0]
  if (file) emit('file', file)
}

function onDrop(event: DragEvent) {
  over.value = false
  take(event.dataTransfer?.files)
}

function onPick(event: Event) {
  const element = event.target as HTMLInputElement
  take(element.files)
  element.value = '' // the same file may be chosen again after it was copied anew
}
</script>

<template>
  <form id="transfer-file" @submit.prevent="emit('open')">
    <button
      type="button"
      class="drop"
      :class="{ over, bad: fileError }"
      :aria-describedby="fileError ? 'transfer-file-error' : undefined"
      @click="input?.click()"
      @dragover.prevent="over = true"
      @dragleave="over = false"
      @drop.prevent="onDrop"
    >
      <Icon name="file" />
      <span class="tp-ellipsis" :class="{ named: fileName }">{{ fileName || t('transfer.import.dropHere') }}</span>
      <em v-if="fileName">{{ t('transfer.import.again') }}</em>
    </button>
    <input ref="input" type="file" accept=".tpx" class="tp-visually-hidden" tabindex="-1" :aria-label="t('transfer.import.choose')" @change="onPick" />
    <p v-if="fileError" id="transfer-file-error" class="tp-sub tp-warn" role="alert">{{ fileError }}</p>
    <TextField
      v-model="password"
      type="password"
      reveal
      maxlength="256"
      :label="t('transfer.password')"
      :hint="t('transfer.import.passwordHint')"
      :error="passwordError"
    />
    <p v-if="away" class="tp-sub trust">{{ t('transfer.import.trust', { server: host }) }}</p>
  </form>
</template>

<style scoped>
.drop {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 58px;
  margin-top: 16px;
  padding: 0 14px;
  border: 1.5px dashed var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
  color: var(--tp-text-muted);
  text-align: left;
  transition: background-color 0.16s;
}

.drop:hover,
.drop.over {
  background: var(--tp-soft-strong);
}

.drop span {
  flex: 1;
}

.drop .named {
  color: var(--tp-text);
  font-weight: 600;
}

.drop em {
  color: var(--tp-primary);
  font-style: normal;
}

p {
  margin-top: 6px;
}

.password {
  margin-top: 14px;
}

.trust {
  margin-top: 10px;
}
</style>
