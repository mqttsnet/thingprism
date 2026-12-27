<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { t } from '@/shared/i18n/text'
import IconButton from '@/shared/ui/IconButton.vue'

import { useSession } from '../auth/session'
import { shellHeader } from '../shell'
import UpdateEntry from '../updates/UpdateEntry.vue'

/** The strip above the page: which workspace, search, what features add (the bell), and you. */
defineProps<{ workspaceId: string }>()
const emit = defineEmits<{ search: []; account: [] }>()

const session = useSession()
const router = useRouter()

const isMac = /Mac|iPhone|iPad/.test(globalThis.navigator?.platform ?? '')
const keys = isMac ? '⌘K' : 'Ctrl K'
const initial = computed(() => (session.user?.display_name.trim()[0] ?? '?').toUpperCase())

function switchWorkspace(event: Event) {
  void router.push({ name: 'overview', params: { workspaceId: (event.target as HTMLSelectElement).value } })
}
</script>

<template>
  <header class="top-bar">
    <select v-if="session.workspaces.length > 1" class="workspace" :value="workspaceId" :aria-label="t('shell.switchWorkspace')" @change="switchWorkspace">
      <option v-for="workspace in session.workspaces" :key="workspace.id" :value="workspace.id">{{ workspace.name }}</option>
    </select>
    <span class="tp-spacer" />
    <UpdateEntry />
    <IconButton icon="search" :label="t('shell.search', { keys })" @click="emit('search')" />
    <component :is="part.component" v-for="part in shellHeader" :key="part.id" :workspace-id="workspaceId" />
    <button type="button" class="avatar" :aria-label="t('me.title')" :title="t('me.title')" @click="emit('account')">{{ initial }}</button>
  </header>
</template>

<style scoped>
.top-bar {
  display: flex;
  align-items: center;
  flex: none;
  gap: 8px;
  height: 46px;
  padding: 0 10px 0 6px;
}

.workspace {
  max-width: 240px;
  height: 30px;
  margin-left: 86px;
  padding: 0 6px;
  border: 0;
  border-radius: 9px;
  background: transparent;
  color: var(--tp-text-muted);
  font-size: 13px;
  text-overflow: ellipsis;
}

.workspace:hover {
  background: var(--tp-surface);
  color: var(--tp-text);
}

.avatar {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  margin: 0 4px;
  border-radius: 50%;
  background: var(--tp-text);
  color: var(--tp-surface);
  font-size: 12px;
  font-weight: 600;
  transition: transform var(--tp-spring-time) var(--tp-spring);
}

.avatar:active {
  transform: scale(0.9);
  transition-duration: 0.06s;
}
</style>
