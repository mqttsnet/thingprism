<script setup lang="ts">
import { IconDots } from '@tabler/icons-vue'
import { NButton, NDataTable, NDropdown, NTag, NTooltip, type DataTableColumns, type DataTableRowKey } from 'naive-ui'
import { computed, h, type HTMLAttributes } from 'vue'

import { usePhone } from '@/app/phone/platform'
import type { ChannelInfo } from '@/features/channels/api'
import PlatformBadge from '@/features/variants/components/PlatformBadge.vue'
import { formatTime } from '@/shared/lib/format'

import { actionMenu, nextStep, type AccountEvent } from '../accountActions'
import { LEASE_LABELS, STATUS_TONE, type Account } from '../api'

/** Accounts as rows: many at a glance, sortable, and selectable for the batch bar. */
const props = defineProps<{
  accounts: Account[]
  platform: (a: Account) => { name: string; short: string }
  /** The authorization of an account published through an official API. */
  channel: (a: Account) => ChannelInfo | null
  isAdmin: boolean
  canOperate: boolean
  checked: string[]
}>()
const emit = defineEmits<{ act: [Account, AccountEvent]; 'update:checked': [string[]] }>()

const who = computed(() => ({ isAdmin: props.isAdmin, canOperate: props.canOperate }))

const muted = (text: string) => h('div', { class: 'tp-muted sub' }, text)

// Pinned name and action columns would fill a phone screen and hide the ones between them.
const phone = usePhone()
const pin = <S extends 'left' | 'right'>(side: S) => (phone.value ? undefined : side)

const columns = computed<DataTableColumns<Account>>(() => [
  ...(props.canOperate ? [{ type: 'selection' as const, fixed: pin('left') }] : []),
  {
    title: '账号',
    key: 'name',
    minWidth: 220,
    fixed: pin('left'),
    sorter: (x, y) => x.name.localeCompare(y.name, 'zh-CN'),
    render: (a) => {
      const p = props.platform(a)
      return h('div', { class: 'who' }, [
        h(PlatformBadge, { short: p.short, name: p.name, size: 'small' }),
        h('div', { class: 'name' }, [
          h('a', { class: 'open', href: '#', 'data-testid': 'account-open', onClick: (e: Event) => (e.preventDefault(), emit('act', a, 'details')) }, a.name),
          a.platform_uid ? muted(a.platform_uid) : null,
          a.notes ? h('div', { class: 'tp-muted sub notes', title: a.notes }, a.notes) : null,
        ]),
      ])
    },
  },
  {
    title: '状态',
    key: 'status',
    width: 120,
    sorter: (x, y) => x.status_label.localeCompare(y.status_label, 'zh-CN'),
    render: (a) => {
      const reason = a.paused ? a.paused_reason : a.status !== 'active' ? a.status_reason : null
      return h('div', [
        h('div', { class: 'tags' }, [
          h(NTag, { type: STATUS_TONE[a.status], size: 'small', round: true }, () => a.status_label),
          a.paused ? h(NTag, { type: 'warning', size: 'small', round: true }, () => '已暂停') : null,
          a.checking ? h(NTag, { type: 'info', size: 'small', round: true }, () => '检查中') : null,
          a.environment.exit_changed ? h(NTag, { type: 'warning', size: 'small', round: true }, () => '出口变了') : null,
        ]),
        reason ? muted(reason) : null,
        !a.can_use && props.canOperate ? muted('未授权给你') : null,
      ])
    },
  },
  {
    title: '正在',
    key: 'lease',
    width: 100,
    render: (a) =>
      a.lease
        ? h('div', [
            h('span', LEASE_LABELS[a.lease.holder_kind]),
            a.lease.holder_user_name ? h('span', { class: 'tp-muted' }, `（${a.lease.holder_user_name}）`) : null,
            muted(`${formatTime(a.lease.acquired_at)}起`),
          ])
        : h('span', { class: 'tp-muted' }, a.checking ? '等待检查' : '空闲'),
  },
  {
    title: '浏览器',
    key: 'environment',
    width: 170,
    render: (a) => {
      if (a.official) {
        const channel = props.channel(a)
        return h('div', [
          h('div', '官方接口'),
          muted([channel?.as ?? '未授权', channel?.targets ? `发布到 ${channel.target ?? '未选择'}` : ''].filter(Boolean).join(' · ')),
        ])
      }
      const env = a.environment
      return h('div', [
        h('div', [
          h('span', { class: ['dot', env.runner_online ? 'on' : 'off'] }),
          env.runner_name ?? '未分配执行节点',
          env.runner_name && !env.runner_online ? h('span', { class: 'tp-muted' }, '（离线）') : null,
        ]),
        muted(
          [env.proxy_name ?? '直连', env.exit_ip ? `${env.exit_ip}${env.exit_location ? ` · ${env.exit_location}` : ''}` : '']
            .filter(Boolean)
            .join(' · '),
        ),
      ])
    },
  },
  {
    title: '标签',
    key: 'tags',
    width: 120,
    render: (a) => h('div', { class: 'tags' }, a.tags.map((t) => h(NTag, { size: 'tiny', bordered: false }, () => t))),
  },
  {
    title: '负责人',
    key: 'owner',
    width: 90,
    sorter: (x, y) => (x.owner_name ?? '').localeCompare(y.owner_name ?? '', 'zh-CN'),
    render: (a) => a.owner_name ?? h('span', { class: 'tp-muted' }, '—'),
  },
  {
    title: '最近登录',
    key: 'last_login_at',
    width: 160,
    sorter: (x, y) => (x.last_login_at ?? '').localeCompare(y.last_login_at ?? ''),
    render: (a) =>
      h('div', [
        a.last_login_at ? formatTime(a.last_login_at) : h('span', { class: 'tp-muted' }, '从未'),
        a.last_checked_at ? muted(`${formatTime(a.last_checked_at)}检查`) : null,
      ]),
  },
  {
    title: '',
    key: 'actions',
    width: 110,
    fixed: pin('right'),
    render: (a) => {
      const next = nextStep(a, who.value, props.channel(a))
      const menu = actionMenu(a, who.value, props.channel(a))
      return h('div', { class: 'ops' }, [
        next
          ? h(
              NTooltip,
              { disabled: !next.blocked },
              {
                trigger: () =>
                  h(
                    NButton,
                    { size: 'tiny', type: 'primary', disabled: !!next.blocked, onClick: () => emit('act', a, next.event) },
                    () => next.label,
                  ),
                default: () => next.blocked,
              },
            )
          : null,
        menu.length
          ? h(
              NDropdown,
              { trigger: 'click', options: menu, onSelect: (key: AccountEvent) => emit('act', a, key) },
              () => h(NButton, { size: 'tiny', quaternary: true, circle: true, 'aria-label': `${a.name} 的更多操作` }, () => h(IconDots, { size: 14 })),
            )
          : null,
      ])
    },
  },
])

/** Wide enough for every column, so the fixed 操作 column never covers one; narrower screens scroll. */
const scrollX = computed(() =>
  columns.value.reduce((sum, c) => sum + Number(('width' in c && c.width) || ('minWidth' in c && c.minWidth) || 48), 0),
)

function rowProps(a: Account) {
  return { 'data-testid': 'account-row', 'data-account': a.name } as HTMLAttributes
}

function onChecked(keys: DataTableRowKey[]) {
  emit('update:checked', keys.map(String))
}
</script>

<template>
  <NDataTable
    :columns="columns"
    :data="accounts"
    :row-key="(a: Account) => a.id"
    :row-props="rowProps"
    :checked-row-keys="checked"
    :scroll-x="scrollX"
    table-layout="fixed"
    size="small"
    class="accounts"
    @update:checked-row-keys="onChecked"
  />
</template>

<style scoped>
.accounts :deep(.who) {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.accounts :deep(.name) {
  flex: 1;
  min-width: 0;
}

.accounts :deep(.sub) {
  font-size: 12px;
  line-height: 1.5;
}

.accounts :deep(.open) {
  color: var(--tp-text);
  font-weight: 600;
  text-decoration: none;
}

.accounts :deep(.open:hover) {
  color: var(--tp-primary);
}

.accounts :deep(.notes) {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.accounts :deep(.tags) {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.accounts :deep(.ops) {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
}

.accounts :deep(.dot) {
  display: inline-block;
  width: 8px;
  height: 8px;
  margin-right: 6px;
  border-radius: 50%;
  background: var(--tp-text-muted);
}

.accounts :deep(.dot.on) {
  background: var(--tp-success);
}
</style>
