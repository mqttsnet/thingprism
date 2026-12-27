<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { t } from '@/shared/i18n/text'
import IconButton from '@/shared/ui/IconButton.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useSession } from '../auth/session'
import { useWorkspace } from '../useWorkspace'

/** 我的账户: who is signed in, the way to each part of the account, and signing out. */
const open = defineModel<boolean>('open', { required: true })

const session = useSession()
const router = useRouter()
const { workspaceId, workspace, role } = useWorkspace()

const PARTS = [
  { route: 'settings-security', hash: '#password', icon: 'key', title: 'me.password' },
  { route: 'settings-security', hash: '#two-step', icon: 'check', title: 'me.twoStep' },
  { route: 'settings-security', hash: '#devices', icon: 'pc', title: 'me.sessions' },
  { route: 'settings-sign-in', hash: '', icon: 'users', title: 'me.external' },
]

const who = computed(() => [session.user?.email, workspace.value?.name, role.value && t(`roles.${role.value}`)].filter(Boolean).join(' · '))

function show(part: (typeof PARTS)[number]) {
  open.value = false
  void router.push({ name: part.route, params: { workspaceId: workspaceId.value }, hash: part.hash })
}

async function leave() {
  await session.logout()
  open.value = false
  await router.replace({ name: 'login' })
}
</script>

<template>
  <Sheet v-model:open="open" :title="session.user?.display_name ?? t('me.title')" :description="who">
    <SettingRow v-for="part in PARTS" :key="part.title" :title="t(part.title)" :icon="part.icon">
      <IconButton icon="next" :label="t(part.title)" @click="show(part)" />
    </SettingRow>
    <template #footer><UiButton wide @click="leave">{{ t('me.signOut') }}</UiButton></template>
  </Sheet>
</template>
