<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { t } from '../i18n/text'
import { pendingQuestion, type Pending } from './dialogs'
import OptionList from './OptionList.vue'
import Sheet from './Sheet.vue'
import TextField from './TextField.vue'
import UiButton from './UiButton.vue'

/** Shows the questions of ./dialogs.ts, once per page (App.vue). */
const open = computed({
  get: () => pendingQuestion.value !== null,
  set: (is) => is || pendingQuestion.value?.answer(null),
})
// The words stay while the sheet leaves.
const last = ref<Pending | null>(null)
const text = ref('')
const problem = ref<string | null>(null)

watch(
  pendingQuestion,
  (pending) => {
    if (!pending) return
    last.value = pending
    problem.value = null
    if (pending.question.kind === 'text') text.value = pending.question.value
  },
  { immediate: true },
)

const question = computed(() => last.value?.question)

function submit() {
  if (question.value?.kind === 'text') {
    const value = text.value.trim()
    problem.value = question.value.check?.(value) ?? null
    if (!problem.value) last.value?.answer(value)
  } else last.value?.answer('yes')
}
</script>

<template>
  <Sheet v-model:open="open" :title="question?.title" :description="question?.description" :width="question?.kind === 'confirm' ? 520 : 660">
    <form v-if="question?.kind === 'text'" id="tp-question" @submit.prevent="submit">
      <TextField v-model="text" :label="question.title" hide-label :placeholder="question.placeholder" :rows="question.long ? 4 : undefined" :type="question.type" :reveal="question.type === 'password'" :error="problem" autofocus />
    </form>
    <OptionList v-else-if="question?.kind === 'choice'" :options="question.options" :label="question.title" @choose="last?.answer($event)" />
    <template v-if="question && question.kind !== 'choice'" #footer>
      <UiButton v-if="question.kind === 'text'" kind="primary" wide type="submit" form="tp-question">{{ question.action }}</UiButton>
      <div v-else class="answers">
        <UiButton wide data-autofocus @click="last?.answer(null)">{{ (question?.kind === 'confirm' && question.cancel) || t('common.cancel') }}</UiButton>
        <UiButton kind="primary" wide @click="submit">{{ question.action }}</UiButton>
      </div>
    </template>
  </Sheet>
</template>

<style scoped>
.answers {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
</style>
