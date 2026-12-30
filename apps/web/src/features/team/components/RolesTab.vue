<script setup lang="ts">
import { computed, ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { t } from '@/shared/i18n/text'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Banner from '@/shared/ui/Banner.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useCustomRoles, usePermissionsCatalog, type CustomRole } from '../api'
import { useTeamActions } from '../useTeamActions'
import RoleSheet from './RoleSheet.vue'

/** 角色: custom permission roles alongside the four built-in workspace presets. */
const { role } = useWorkspace()
const isOwner = computed(() => role.value === 'owner')
const roles = useCustomRoles()
const catalog = usePermissionsCatalog()
const actions = useTeamActions()

const editing = ref<CustomRole | 'new' | null>(null)

const labelByKey = computed(() => {
  const map = new Map<string, string>()
  for (const item of catalog.data.value ?? []) map.set(item.key, item.label)
  return map
})

const BUILTIN = ['owner', 'admin', 'member', 'viewer'] as const
</script>

<template>
  <AsyncState :query="roles" :what="t('team.tab.roles')">
    <Banner v-if="!isOwner" icon="lock" class="banner">{{ t('team.customRole.ownerOnly') }}</Banner>

    <div v-if="isOwner && roles.data.value?.length" class="bar">
      <UiButton kind="primary" icon="plus" @click="editing = 'new'">{{ t('team.customRole.add') }}</UiButton>
    </div>

    <EmptyState
      v-if="!roles.data.value?.length"
      icon="lock"
      :title="t('team.customRole.emptyTitle')"
      :description="t('team.customRole.emptyHint')"
    >
      <UiButton v-if="isOwner" kind="primary" icon="plus" @click="editing = 'new'">{{ t('team.customRole.add') }}</UiButton>
    </EmptyState>

    <div v-else class="cards">
      <section v-for="item in roles.data.value" :key="item.id" class="card" data-testid="custom-role-card">
        <header class="card-head">
          <Tile icon="lock" />
          <div class="card-title">
            <b class="tp-strong">{{ item.name }}</b>
            <span class="tp-sub">
              {{
                [
                  item.description,
                  t('team.customRole.memberCount', { count: item.member_count }),
                  t('team.customRole.permissionCount', { count: item.permissions.length }),
                ]
                  .filter(Boolean)
                  .join(' · ')
              }}
            </span>
          </div>
          <div v-if="isOwner" class="card-actions">
            <IconButton icon="edit" :label="t('team.customRole.edit')" @click="editing = item" />
            <IconButton icon="trash" :label="t('team.customRole.remove')" @click="actions.deleteCustomRole(item)" />
          </div>
        </header>
        <div class="pills">
          <span v-for="key in item.permissions" :key="key" class="pill" :title="labelByKey.get(key) ?? key">
            {{ key }}
          </span>
        </div>
      </section>
    </div>

    <section class="builtin">
      <h3 class="tp-heading">{{ t('team.customRole.builtinTitle') }}</h3>
      <SettingRow v-for="r in BUILTIN" :key="r" :title="t(`roles.${r}`)" :description="t(`team.roleHint.${r}`)" dense />
    </section>
  </AsyncState>
  <RoleSheet v-model:target="editing" />
</template>

<style scoped>
.banner {
  margin-bottom: 12px;
}

.bar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 12px;
}

.cards {
  display: grid;
  gap: 12px;
}

.card {
  display: grid;
  gap: 10px;
  padding: 16px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-m);
  background: var(--tp-surface);
}

.card-head {
  display: flex;
  align-items: center;
  gap: 12px;
}

.card-title {
  display: grid;
  flex: 1;
  min-width: 0;
}

.card-actions {
  display: flex;
  gap: 4px;
}

.pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.pill {
  padding: 2px 8px;
  border-radius: var(--tp-radius-s);
  background: var(--tp-soft);
  color: var(--tp-text-muted);
  font-size: 0.78rem;
}

.builtin {
  margin-top: 24px;
}

.builtin h3 {
  margin-bottom: 6px;
}
</style>
