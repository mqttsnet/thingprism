<script setup lang="ts">
import { computed, ref } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import { confirm } from '@/shared/ui/dialogs'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useSyncApi, type SyncConflict, type SyncQuestion } from '../api'

/**
 * What the computers do not agree on by themselves: accounts that were deleted on one and are still on
 * another, and what two of them changed without knowing of each other. Only there when there is something.
 */
const props = defineProps<{ questions: readonly SyncQuestion[]; conflicts: readonly SyncConflict[] }>()
const api = useSyncApi()
const now = useNow()
const busy = ref(false)

/** Those of one computer belong together. */
const groups = computed(() => {
  const found = new Map<string, SyncQuestion[]>()
  for (const q of props.questions) {
    const title = q.where === 'here' ? t('sync.questions.here') : q.computer ? t('sync.questions.there', { name: q.computer }) : t('sync.questions.unknown')
    found.set(title, [...(found.get(title) ?? []), q])
  }
  return [...found].map(([title, items]) => ({ title, items, here: items[0]!.where === 'here' }))
})

const factsOf = (q: SyncQuestion) =>
  [
    q.signed_in && t('sync.questions.signedIn'),
    q.note && t('sync.questions.note'),
    q.otp && t('sync.questions.otp'),
    q.since && sinceText(q.since, now.value),
  ]
    .filter(Boolean)
    .join(' · ')

async function answer(items: readonly SyncQuestion[], keep: boolean) {
  if (!keep) {
    const sure = await confirm({ title: t('sync.questions.sure', { count: items.length }), description: t('sync.questions.sureText'), action: t('sync.questions.away') })
    if (!sure) return
  }
  busy.value = true
  await attempt(api.answer(items.map((q) => q.id), keep), t('common.failed'))
  busy.value = false
}
async function choose(conflict: SyncConflict, other: boolean) {
  busy.value = true
  await attempt(api.choose(conflict, other), t('common.failed'))
  busy.value = false
}
</script>

<template>
  <DrawerSection v-for="group in groups" :key="group.title" :title="group.title" data-testid="sync-questions">
    <template v-if="group.items.length > 1" #action>
      <UiButton size="s" :disabled="busy" @click="answer(group.items, true)">{{ t('sync.questions.backAll') }}</UiButton>
      <UiButton size="s" :disabled="busy" @click="answer(group.items, false)">{{ t('sync.questions.awayAll') }}</UiButton>
    </template>
    <p v-if="group.here" class="tp-sub">{{ t('sync.questions.hereWhy') }}</p>
    <SettingRow v-for="q in group.items" :key="q.id" dense :title="q.name" :description="factsOf(q) || undefined">
      <UiButton size="s" :disabled="busy" @click="answer([q], true)">{{ t('sync.questions.back') }}</UiButton>
      <UiButton size="s" :disabled="busy" @click="answer([q], false)">{{ t('sync.questions.away') }}</UiButton>
    </SettingRow>
  </DrawerSection>
  <DrawerSection v-if="conflicts.length" :title="t('sync.conflicts.title')" data-testid="sync-conflicts">
    <div v-for="c in conflicts" :key="`${c.id}:${c.field}`" class="conflict">
      <b>{{ t(`sync.conflicts.${c.field}`, { name: c.name }) }}</b>
      <div class="values">
        <div>
          <span class="tp-sub">{{ t('sync.conflicts.now') }}</span>
          <p>{{ c.now ?? t('sync.conflicts.hidden') }}</p>
          <UiButton size="s" :disabled="busy" @click="choose(c, false)">{{ t('sync.conflicts.keep') }}</UiButton>
        </div>
        <div>
          <span class="tp-sub">{{ t('sync.conflicts.other') }}</span>
          <p>{{ c.other ?? t('sync.conflicts.hidden') }}</p>
          <UiButton size="s" :disabled="busy" @click="choose(c, true)">{{ t('sync.conflicts.take') }}</UiButton>
        </div>
      </div>
    </div>
  </DrawerSection>
</template>

<style scoped>
/* It stands below the row that says how sync is doing. */
section {
  margin-top: 22px;
}

.conflict {
  padding: 12px 0;
  border-bottom: 1px solid var(--tp-border);
}

.conflict:last-child {
  border-bottom: 0;
}

b {
  font-weight: 550;
}

.values {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 10px;
  margin-top: 8px;
}

.values > div {
  display: grid;
  gap: 6px;
  align-content: space-between;
  justify-items: start;
  padding: 10px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
}

.values p {
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
</style>
