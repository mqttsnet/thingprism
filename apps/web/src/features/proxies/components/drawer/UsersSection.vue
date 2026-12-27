<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { useVendors } from '@/features/accounts/vendors'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Proxy } from '../../api'
import { useProxyActions } from '../../useProxyActions'

/** 用它的账号, each leads to its own page. */
const props = defineProps<{ proxy: Proxy; editable: boolean }>()
const emit = defineEmits<{ assign: [] }>()
const router = useRouter()
const workspaceId = useWorkspaceId()
const { vendorIcon, vendorLabel } = useVendors()
const actions = useProxyActions()
const users = computed(() => actions.usersOf(props.proxy))
</script>

<template>
  <DrawerSection :title="t('proxies.usedBy', { count: users.length })">
    <template v-if="editable" #action><UiButton kind="link" @click="emit('assign')">{{ t('proxies.assign') }}</UiButton></template>
    <RouterLink
      v-for="a in users"
      :key="a.id"
      class="user"
      :to="router.resolve({ name: 'accounts', params: { workspaceId }, query: { id: a.id } })"
    >
      <Tile :icon="vendorIcon(a.vendor_id)" />
      <span class="words">
        <b class="tp-strong">{{ a.name }}</b>
        <span class="tp-sub">{{ vendorLabel(a.vendor_id) }}</span>
      </span>
    </RouterLink>
    <p v-if="!users.length" class="tp-sub">{{ t('proxies.nobody') }}</p>
  </DrawerSection>
</template>

<style scoped>
.user {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 50px;
  margin: 0 -8px;
  padding: 4px 8px;
  border-radius: var(--tp-radius);
  color: inherit;
  text-decoration: none;
}

.user:hover {
  --tp-inset: var(--tp-surface);

  background: var(--tp-soft);
}

.words {
  display: grid;
  min-width: 0;
}
</style>
