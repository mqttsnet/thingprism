<script setup lang="ts">
import { IconArrowBigUpLines, IconCheck, IconChevronRight, IconLogout, IconServer } from '@tabler/icons-vue'
import { NAvatar } from 'naive-ui'
import { computed, ref, type Component } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { useSession } from '@/app/auth/session'
import { useWorkspace } from '@/app/useWorkspace'
import PageHeader from '@/shared/ui/PageHeader.vue'

import { BUILD_VERSION } from '../about'
import { APPEARANCE_LABELS, useAppearance, type AppearanceMode } from '../appearance'
import { navTree, ROLE_LABELS, settingsTree, type Role } from '../navigation'
import { useUpdateDialog, useUpdates } from '../updates/useUpdates'
import ActionSheet from './ActionSheet.vue'
import { IN_APP, switchServerUrl } from './platform'
import { moreSections } from './tabs'

/**
 * 我的: the phone's fifth tab, an iOS settings-style list. Who is signed in, a newer release (super
 * admins), the workspace, every area without a tab of its own, the settings pages the member may
 * open (平台管理 for platform admins), appearance, and sign out. Pages of a feature the workspace
 * has not been given are left out, as in the side navigation.
 */
const router = useRouter()
const session = useSession()
const appearance = useAppearance()
const { workspaceId, workspace, role, features } = useWorkspace()
const { t } = useI18n()
const updates = useUpdates()
const updateDialog = useUpdateDialog()
const newVersion = computed(() => (updates.available.value ? updates.status.value?.latest?.version : undefined))

const initial = computed(() => (session.user?.display_name.trim()[0] ?? '?').toUpperCase())
const roleLabel = computed(() => (role.value ? (ROLE_LABELS[role.value as Role] ?? role.value) : ''))

interface Row {
  key: string
  label: string
  icon?: Component
  /** Tile colour, a --tp-* variable. */
  tint: string
}

const TINTS: Record<string, string> = {
  agent: 'var(--tp-info)',
  accounts: 'var(--tp-secondary)',
  insights: 'var(--tp-success)',
  personal: 'var(--tp-primary)',
  workspace: 'var(--tp-warning)',
  platform: 'var(--tp-secondary)',
  system: 'var(--tp-text-muted)',
}

/** Group titles above the settings lists; a group not listed here is called 「…设置」. */
const GROUP_TITLES: Record<string, string> = { platform: '平台管理' }

const more = computed<Row[]>(() =>
  moreSections(navTree(router.getRoutes(), role.value, features.value)).flatMap((section) =>
    section.pages.map((page) => ({
      key: page.key,
      label: page.label,
      icon: page.icon ?? section.icon,
      tint: TINTS[section.key] ?? 'var(--tp-primary)',
    })),
  ),
)

const settings = computed(() =>
  settingsTree(router.getRoutes(), role.value, session.user?.platform_role, features.value).map((group) => ({
    key: group.key,
    label: GROUP_TITLES[group.key] ?? `${group.label}设置`,
    rows: group.pages.map<Row>((page) => ({
      key: page.key,
      label: page.label,
      icon: page.icon ?? group.icon,
      tint: TINTS[group.key] ?? 'var(--tp-primary)',
    })),
  })),
)

const modes: AppearanceMode[] = ['auto', 'light', 'dark']
const server = globalThis.location?.host ?? ''

function open(name: string) {
  void router.push({ name, params: { workspaceId: workspaceId.value } })
}

function switchWorkspace(id: string) {
  if (id !== workspaceId.value) void router.push({ name: 'home', params: { workspaceId: id } })
}

function switchServer() {
  const url = switchServerUrl()
  if (url) window.location.href = url
}

const confirmLogout = ref(false)

async function onLogout(key: string) {
  if (key !== 'logout') return
  await session.logout()
  await router.replace({ name: 'login' })
}
</script>

<template>
  <PageHeader title="我的" />

  <button type="button" class="group profile" @click="open('settings-appearance')">
    <NAvatar round :size="56" class="avatar">{{ initial }}</NAvatar>
    <span class="who">
      <strong>{{ session.user?.display_name }}</strong>
      <span>{{ session.user?.email }}</span>
    </span>
    <IconChevronRight :size="20" stroke="2" class="chevron" />
  </button>

  <div v-if="newVersion" class="group update-group">
    <button type="button" class="row" data-testid="phone-update-entry" @click="updateDialog.show()">
      <span class="tile" :style="{ background: 'var(--tp-primary)' }"><IconArrowBigUpLines :size="18" stroke="2" /></span>
      <span class="label">{{ t('updates.entry.label') }}</span>
      <span class="value">v{{ newVersion }}</span>
      <span class="dot" aria-hidden="true" />
      <IconChevronRight :size="18" stroke="2" class="chevron" />
    </button>
  </div>

  <h2 class="group-title">工作区</h2>
  <div class="group">
    <template v-if="session.workspaces.length > 1">
      <button
        v-for="w in session.workspaces"
        :key="w.id"
        type="button"
        class="row"
        :aria-current="w.id === workspaceId ? 'true' : undefined"
        @click="switchWorkspace(w.id)"
      >
        <span class="label">{{ w.name }}</span>
        <span class="value">{{ ROLE_LABELS[w.role as Role] ?? w.role }}</span>
        <IconCheck v-if="w.id === workspaceId" :size="20" stroke="2.2" class="check" />
        <span v-else class="check-space" />
      </button>
    </template>
    <div v-else class="row static">
      <span class="label">{{ workspace?.name }}</span>
      <span class="value">{{ roleLabel }}</span>
    </div>
  </div>

  <template v-if="more.length">
    <h2 class="group-title">更多功能</h2>
    <div class="group">
      <button v-for="row in more" :key="row.key" type="button" class="row" @click="open(row.key)">
        <span class="tile" :style="{ background: row.tint }"><component :is="row.icon" :size="18" stroke="2" /></span>
        <span class="label">{{ row.label }}</span>
        <IconChevronRight :size="18" stroke="2" class="chevron" />
      </button>
    </div>
  </template>

  <template v-for="group in settings" :key="group.key">
    <h2 class="group-title">{{ group.label }}</h2>
    <div class="group">
      <button v-for="row in group.rows" :key="row.key" type="button" class="row" @click="open(row.key)">
        <span class="tile" :style="{ background: row.tint }"><component :is="row.icon" :size="18" stroke="2" /></span>
        <span class="label">{{ row.label }}</span>
        <IconChevronRight :size="18" stroke="2" class="chevron" />
      </button>
    </div>
  </template>

  <h2 class="group-title">外观</h2>
  <div class="group">
    <div class="row static">
      <div class="segmented" role="radiogroup" aria-label="外观">
        <button
          v-for="mode in modes"
          :key="mode"
          type="button"
          role="radio"
          :aria-checked="appearance.mode === mode"
          :class="{ active: appearance.mode === mode }"
          @click="appearance.set(mode)"
        >
          {{ APPEARANCE_LABELS[mode] }}
        </button>
      </div>
    </div>
  </div>

  <template v-if="IN_APP">
    <h2 class="group-title">服务器</h2>
    <div class="group">
      <button type="button" class="row" @click="switchServer">
        <span class="tile" :style="{ background: 'var(--tp-secondary)' }"><IconServer :size="18" stroke="2" /></span>
        <span class="label">切换服务器</span>
        <span class="value">{{ server }}</span>
        <IconChevronRight :size="18" stroke="2" class="chevron" />
      </button>
    </div>
  </template>

  <div class="group logout-group">
    <button type="button" class="row logout" @click="confirmLogout = true">
      <IconLogout :size="20" stroke="1.8" />
      退出登录
    </button>
  </div>

  <p class="footer">ThingPrism {{ BUILD_VERSION }}</p>

  <ActionSheet
    v-model:show="confirmLogout"
    message="退出后需要重新登录才能使用。"
    :options="[{ key: 'logout', label: '退出登录', destructive: true }]"
    @select="onLogout"
  />
</template>

<style scoped>
.group,
.row,
.profile {
  box-sizing: border-box;
}

.group {
  overflow: hidden;
  border-radius: 12px;
  background: var(--tp-surface);
}

.group-title {
  margin: 24px 16px 6px;
  font-size: 13px;
  font-weight: 400;
  color: var(--tp-text-muted);
}

.profile {
  display: flex;
  align-items: center;
  gap: 14px;
  width: 100%;
  padding: 14px 16px;
  border: 0;
  font: inherit;
  text-align: left;
  color: var(--tp-text);
  cursor: pointer;
}

.avatar {
  flex: none;
  background: var(--tp-primary);
  color: #fff;
  font-size: 24px;
  font-weight: 600;
}

.who {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.who strong {
  font-size: 20px;
  font-weight: 600;
}

.who span {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  font-size: 14px;
  color: var(--tp-text-muted);
}

.row {
  position: relative;
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 48px;
  padding: 0 16px;
  border: 0;
  background: transparent;
  color: var(--tp-text);
  font: inherit;
  font-size: 16px;
  text-align: left;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}

.row.static {
  cursor: default;
}

/* Hairline between rows, starting under the text as in iOS. */
.row + .row::before {
  content: '';
  position: absolute;
  top: 0;
  right: 0;
  left: 16px;
  border-top: 0.5px solid var(--tp-border);
}

.row:has(.tile) + .row:has(.tile)::before {
  left: 57px;
}

.row:not(.static):active,
.profile:active {
  background: var(--tp-page);
}

.tile {
  display: inline-grid;
  place-items: center;
  flex: none;
  width: 29px;
  height: 29px;
  border-radius: 7px;
  color: #fff;
}

.label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.value {
  flex: none;
  max-width: 45%;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: var(--tp-text-muted);
  font-size: 15px;
}

.chevron {
  flex: none;
  color: var(--tp-text-muted);
  opacity: 0.6;
}

.check {
  flex: none;
  color: var(--tp-primary);
}

.check-space {
  flex: none;
  width: 20px;
}

.segmented {
  display: flex;
  flex: 1;
  margin: 8px 0;
  padding: 2px;
  border-radius: 9px;
  background: color-mix(in srgb, var(--tp-text) 8%, transparent);
}

.segmented button {
  flex: 1;
  height: 32px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--tp-text);
  font: inherit;
  font-size: 14px;
  cursor: pointer;
}

.segmented button.active {
  background: var(--tp-surface);
  font-weight: 600;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.12);
}

.update-group {
  margin-top: 16px;
}

/* The unread dot iOS puts next to Software Update. */
.dot {
  flex: none;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--tp-primary);
}

.logout-group {
  margin-top: 32px;
}

.logout {
  justify-content: center;
  gap: 8px;
  color: var(--tp-error);
}

.footer {
  margin: 20px 0 0;
  text-align: center;
  font-size: 13px;
  color: var(--tp-text-muted);
}
</style>
