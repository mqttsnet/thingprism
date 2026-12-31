<script setup lang="ts">
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { listText, t } from '@/shared/i18n/text'
import AsyncState from '@/shared/ui/AsyncState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { RowOf } from '@/shared/ui/row'
import SettingRow from '@/shared/ui/SettingRow.vue'

import { useCustomRoles, usePermissionsCatalog, type CustomRole } from '../api'
import { permissionText } from '../texts'
import { useTeamActions } from '../useTeamActions'
import RoleSheet from './RoleSheet.vue'

/** 角色: the four every workspace has, and those its owner made. */
const editing = defineModel<CustomRole | 'new' | null>('editing', { required: true })
const { role } = useWorkspace()
const isOwner = computed(() => role.value === 'owner')
const roles = useCustomRoles()
const catalog = usePermissionsCatalog()
const actions = useTeamActions()

const allows = (item: CustomRole) => listText((catalog.data.value ?? []).filter((p) => item.permissions.includes(p.key)).map(permissionText))
const about = (item: CustomRole) =>
  [
    item.description,
    t('team.customRole.permissionCount', { count: item.permissions.length }),
    t('team.customRole.memberCount', { count: item.member_count }),
  ]
    .filter(Boolean)
    .join(' · ')
const BUILTIN = ['owner', 'admin', 'member', 'viewer'] as const
</script>

<template>
  <AsyncState :query="roles" :what="t('team.tab.roles')">
    <SettingRow v-for="r in BUILTIN" :key="r" icon="users" :title="t(`roles.${r}`)" :description="t(`team.roleHint.${r}`)" />
    <h2 class="tp-heading">{{ t('team.customRole.title') }}</h2>
    <SettingRow v-for="item in roles.data.value" :key="item.id" icon="lock" :title="item.name" data-testid="custom-role-card">
      <template #description><span :title="allows(item)">{{ about(item) }}</span></template>
      <RowOf v-if="isOwner" :name="item.name">
        <IconButton icon="edit" :label="t('team.customRole.edit')" @click="editing = item" />
        <IconButton icon="trash" :label="t('team.customRole.remove')" @click="actions.deleteCustomRole(item)" />
      </RowOf>
    </SettingRow>
    <p v-if="!roles.data.value?.length" class="tp-sub">{{ t(isOwner ? 'team.customRole.emptyHint' : 'team.customRole.ownerOnly') }}</p>
  </AsyncState>
  <RoleSheet v-model:target="editing" />
</template>

<style scoped>
h2 {
  margin: 26px 0 4px;
}
</style>
