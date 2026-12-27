<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { attempt } from '@/shared/api/attempt'
import type { Schemas } from '@/shared/api/client'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import Icon from '@/shared/ui/Icon.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useTeamApi, type LeftToDo, type TeamMember } from '../api'

/**
 * Removing a member: what goes by itself, what only the administrator can do at the vendor, and what is
 * not touched. It cannot be taken back, so all of it stands here before.
 */
const member = defineModel<TeamMember | null>('member', { required: true })
const api = useTeamApi()

const name = ref('')
const before = ref<Schemas['Removal'] | null>(null)
/** After it: what is left for the administrator. */
const left = ref<LeftToDo[] | null>(null)
const busy = ref(false)
const open = computed({ get: () => member.value !== null, set: (is) => is || (member.value = null) })

watch(member, async (next) => {
  if (!next) return
  name.value = next.display_name
  before.value = left.value = null
  const answer = await attempt(api.removalOf(next.user_id), t('common.failed'))
  if (answer) before.value = answer.value
  else member.value = null
})

const things = computed(() => {
  const { shares = 0, seats = 0 } = before.value ?? {}
  return [t('team.removal.keys'), shares ? t('team.removal.shares', { count: shares }) : '', seats ? t('team.removal.seats', { count: seats }) : ''].filter(Boolean)
})
const todo = computed(() => left.value ?? before.value?.left_to_do ?? [])

async function remove() {
  if (!member.value) return
  busy.value = true
  const done = await attempt(api.remove(member.value.user_id), t('common.failed'))
  busy.value = false
  if (!done) return
  toastDone(t('team.removed', { name: name.value }))
  if (done.value.left_to_do.length) left.value = done.value.left_to_do
  else member.value = null
}
</script>

<template>
  <Sheet v-model:open="open" :title="t(left ? 'team.removed' : 'team.removeTitle', { name })" :description="t(left ? 'team.removal.nowYou' : 'team.removeText')">
    <template v-if="before">
      <template v-if="!left">
        <h3 class="tp-heading">{{ t('team.removal.itself') }}</h3>
        <ul>
          <li v-for="thing in things" :key="thing"><Icon name="check" :size="16" /><span>{{ thing }}</span></li>
        </ul>
      </template>
      <template v-if="todo.length">
        <h3 class="tp-heading">{{ t('team.removal.yours') }}</h3>
        <ul>
          <li v-for="(item, i) in todo" :key="i">
            <Icon name="open" :size="16" />
            <span>{{ reasonText(item.what) }}</span>
            <UiButton v-if="item.url" kind="link" @click="openExternal(item.url)">{{ t('team.removal.open') }}</UiButton>
          </li>
        </ul>
      </template>
      <p v-if="!left" class="tp-sub">{{ t('team.removal.kept') }}</p>
    </template>
    <Icon v-else name="refresh" class="loading" />
    <template #footer>
      <UiButton v-if="left" kind="primary" wide @click="open = false">{{ t('common.done') }}</UiButton>
      <UiButton v-else kind="primary" wide :loading="busy" :disabled="!before" @click="remove">{{ t('team.remove') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
h3 {
  margin: 16px 0 6px;
}

li {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 34px;
}

li > span {
  flex: 1;
}

p {
  margin-top: 14px;
}

.loading {
  margin: 20px auto;
  animation: tp-spin 1s linear infinite;
}
</style>
