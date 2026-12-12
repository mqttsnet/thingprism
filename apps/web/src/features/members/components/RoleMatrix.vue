<script setup lang="ts">
import { IconCheck } from '@tabler/icons-vue'
import { NCollapse, NCollapseItem, NTag } from 'naive-ui'
import { computed } from 'vue'

import { ROLE_LABELS, type Role } from '@/app/navigation'
import { useWorkspace } from '@/app/useWorkspace'
import { enabled } from '@/app/workspaceFeatures'

import { usePermissions } from '../api'

/**
 * What each role may do, permission by permission, for the features this workspace has. Roles are
 * fixed presets for now; the catalogue is what custom roles will be built from later.
 */
const { features } = useWorkspace()
const permissions = usePermissions()
const ROLES: Role[] = ['owner', 'admin', 'operator', 'editor', 'viewer']
const RISK: Record<string, { label: string; type: 'default' | 'info' | 'warning' | 'error' }> = {
  read: { label: '查看', type: 'default' },
  write: { label: '编辑', type: 'info' },
  publish: { label: '对外发布', type: 'warning' },
  admin: { label: '管理', type: 'error' },
}
const rows = computed(() => (permissions.data.value ?? []).filter((p) => enabled(p.feature ?? undefined, features.value)))
</script>

<template>
  <NCollapse>
    <NCollapseItem title="各角色能做什么" name="roles">
      <table class="matrix" data-testid="role-matrix">
        <thead>
          <tr>
            <th>权限</th>
            <th v-for="role in ROLES" :key="role" class="cell">{{ ROLE_LABELS[role] }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in rows" :key="p.key">
            <td>
              {{ p.label }}
              <NTag size="tiny" :type="RISK[p.risk]?.type ?? 'default'" :bordered="false">{{ RISK[p.risk]?.label ?? p.risk }}</NTag>
            </td>
            <td v-for="role in ROLES" :key="role" class="cell">
              <IconCheck v-if="p.roles.includes(role)" :size="16" :aria-label="`${ROLE_LABELS[role]}可以${p.label}`" />
            </td>
          </tr>
        </tbody>
      </table>
    </NCollapseItem>
  </NCollapse>
</template>

<style scoped>
.matrix {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.matrix th,
.matrix td {
  padding: 6px 8px;
  border-bottom: 1px solid var(--tp-border);
  text-align: left;
}

.matrix td:first-child {
  display: flex;
  align-items: center;
  gap: 6px;
}

.matrix .cell {
  width: 64px;
  text-align: center;
  color: var(--tp-success);
}

.matrix th.cell {
  color: inherit;
}
</style>
