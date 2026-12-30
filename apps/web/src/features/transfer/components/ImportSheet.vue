<script setup lang="ts">
import { computed, watch } from 'vue'

import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useTransferFlow } from '../transferFlow'
import { useImport } from '../useImport'
import AccountsStep from './AccountsStep.vue'
import CheckStep from './CheckStep.vue'
import DoneStep from './DoneStep.vue'
import FileStep from './FileStep.vue'

/** 从文件导入: open the file, choose, look at what will be different here, import. */
const flow = useTransferFlow()
const go = useImport()
const { step, fileName, password, fileError, passwordError, busy, preview, choice, proxy, checks, result, bringing } = go

const open = computed({ get: () => flow.importing, set: (is) => is || flow.closeImport() })
// Forgets the file and its password as soon as the dialog closes.
watch(open, go.reset)

const accounts = computed(() => {
  const keys = new Set(bringing.value.map((a) => a.key))
  return (preview.value?.accounts ?? []).filter((a) => keys.has(a.key))
})

const head = computed<{ title?: string; description?: string; label?: string }>(() => {
  if (step.value === 'file') return { title: t('transfer.import.title'), description: t('transfer.import.description') }
  if (step.value === 'accounts' && preview.value) {
    const { computer, made_at } = preview.value
    const when = sinceText(made_at, new Date())
    return {
      title: t('transfer.import.whichTitle'),
      description: computer ? t('transfer.import.from', { computer, when }) : t('transfer.import.fromUnknown', { when }),
    }
  }
  if (step.value === 'check') {
    return { title: t(checks.value ? 'transfer.check.title' : 'transfer.check.running'), description: t('transfer.check.description') }
  }
  return { label: t('transfer.done.title') }
})
</script>

<template>
  <Sheet v-model:open="open" v-bind="head" :width="step === 'check' ? 880 : 720">
    <FileStep
      v-if="step === 'file'"
      v-model:password="password"
      :file-name="fileName"
      :file-error="fileError"
      :password-error="passwordError"
      @file="go.take"
      @open="go.open"
    />
    <AccountsStep
      v-else-if="step === 'accounts' && preview"
      :accounts="preview.accounts"
      :choice="choice"
      @toggle="go.toggle"
      @decide="go.decide"
      @decide-all="go.decideAll"
    />
    <CheckStep v-else-if="step === 'check'" :accounts="accounts" :checks="checks" :proxy="proxy" @proxy="go.useProxy" />
    <DoneStep v-else-if="result" :result="result" @leave="open = false" />

    <template #footer>
      <UiButton
        v-if="step === 'file'"
        kind="primary"
        type="submit"
        form="transfer-file"
        wide
        :loading="busy"
        :disabled="!fileName || !password"
      >
        {{ t('transfer.import.open') }}
      </UiButton>
      <UiButton v-else-if="step === 'accounts'" kind="primary" wide :disabled="!bringing.length" @click="go.check">
        {{ t('transfer.import.toCheck') }}
      </UiButton>
      <div v-else-if="step === 'check'" class="two">
        <UiButton @click="go.back">{{ t('transfer.back') }}</UiButton>
        <UiButton v-if="!checks && !busy" kind="primary" wide @click="go.check">{{ t('transfer.check.again') }}</UiButton>
        <UiButton v-else kind="primary" wide :loading="busy" @click="go.run">{{ t('transfer.run') }}</UiButton>
      </div>
      <UiButton v-else kind="primary" wide @click="open = false">{{ t('common.done') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.two {
  display: flex;
  align-items: center;
  gap: 10px;
}

.two > :last-child {
  flex: 1;
}
</style>
