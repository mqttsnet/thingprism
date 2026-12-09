<script setup lang="ts">
import { IconDots, IconLogin, IconPlayerPause, IconPlayerPlay, IconPlugConnected, IconPointer, IconTarget } from '@tabler/icons-vue'
import { NAlert, NButton, NDropdown, NTag, NTooltip } from 'naive-ui'
import { computed } from 'vue'

import type { ChannelInfo } from '@/features/channels/api'
import PlatformBadge from '@/features/variants/components/PlatformBadge.vue'
import { formatTime } from '@/shared/lib/format'

import { actionMenu, nextStep } from '../accountActions'
import { LEASE_LABELS, STATUS_TONE, type Account } from '../api'

/** One platform account: whether it can publish now, where its browser runs, and what to do next. */
const props = defineProps<{
  account: Account
  platformName: string
  platformShort: string
  isAdmin: boolean
  canOperate: boolean
  /** Its authorization, for an account published through an official API. */
  channel?: ChannelInfo | null
}>()
const emit = defineEmits<{
  details: []
  check: []
  login: []
  takeover: []
  pause: []
  resume: []
  confirmExit: []
  edit: []
  environment: []
  grants: []
  toggleDisabled: []
  remove: []
  connect: []
  target: []
  disconnect: []
}>()

const a = computed(() => props.account)
const who = computed(() => ({ isAdmin: props.isAdmin, canOperate: props.canOperate }))
const usable = computed(() => props.canOperate && a.value.can_use)
const env = computed(() => a.value.environment)
const next = computed(() => nextStep(a.value, who.value, props.channel))
const NEXT_ICONS = { login: IconLogin, takeover: IconPointer, resume: IconPlayerPlay, connect: IconPlugConnected, target: IconTarget }
const menu = computed(() => actionMenu(a.value, who.value, props.channel))
const seen = computed(() =>
  (a.value.official
    ? [a.value.last_login_at ? `${formatTime(a.value.last_login_at)}授权` : '还没有授权过']
    : [
        a.value.last_login_at ? `${formatTime(a.value.last_login_at)}登录` : '还没有登录过',
        a.value.last_checked_at ? `${formatTime(a.value.last_checked_at)}检查` : '',
      ]
  )
    .filter(Boolean)
    .join(' · '),
)

function pick(key: string | number) {
  ;(emit as (event: string) => void)(String(key))
}
</script>

<template>
  <article class="card" :class="{ dim: !usable }" data-testid="account-card" :data-account="a.name">
    <header>
      <PlatformBadge :short="platformShort" :name="platformName" size="small" />
      <NTag :type="STATUS_TONE[a.status]" size="small" round data-testid="account-status">{{ a.status_label }}</NTag>
      <NTag v-if="a.paused" type="warning" size="small" round>已暂停</NTag>
      <NTag v-if="a.checking" type="info" size="small" round>检查中</NTag>
      <NDropdown v-if="menu.length" trigger="click" :options="menu" @select="pick">
        <NButton quaternary circle size="small" class="more" :aria-label="`${a.name} 的更多操作`"><IconDots :size="16" /></NButton>
      </NDropdown>
    </header>

    <h3>
      <a href="#" class="open" data-testid="account-open" @click.prevent="emit('details')">{{ a.name }}</a>
    </h3>
    <p v-if="a.notes" class="notes tp-muted">{{ a.notes }}</p>
    <div v-if="a.tags.length" class="tags">
      <NTag v-for="tag in a.tags" :key="tag" size="tiny" :bordered="false">{{ tag }}</NTag>
    </div>

    <dl v-if="a.official">
      <dt>发布方式</dt>
      <dd>官方接口</dd>
      <dt>授权</dt>
      <dd data-testid="account-connection">{{ channel?.as ?? '未授权' }}</dd>
      <template v-if="channel?.targets">
        <dt>发布到</dt>
        <dd>{{ channel.target ?? '未选择' }}</dd>
      </template>
      <template v-if="a.lease">
        <dt>正在</dt>
        <dd>{{ LEASE_LABELS[a.lease.holder_kind] }}</dd>
      </template>
    </dl>
    <dl v-else>
      <dt>浏览器</dt>
      <dd>
        <span class="dot" :class="env.runner_online ? 'on' : 'off'" />
        {{ env.runner_name ?? '未分配执行节点' }}<span v-if="env.runner_name && !env.runner_online" class="tp-muted">（离线）</span>
      </dd>
      <dt>代理</dt>
      <dd>{{ env.proxy_name ?? '直连' }}</dd>
      <template v-if="env.exit_ip">
        <dt>出口</dt>
        <dd>
          {{ env.exit_ip }}<span v-if="env.exit_location" class="tp-muted"> · {{ env.exit_location }}</span>
        </dd>
      </template>
      <template v-if="a.lease">
        <dt>正在</dt>
        <dd>
          {{ LEASE_LABELS[a.lease.holder_kind] }}<span v-if="a.lease.holder_user_name" class="tp-muted">（{{ a.lease.holder_user_name }}）</span>
        </dd>
      </template>
    </dl>

    <NAlert v-if="env.exit_changed" type="warning" :show-icon="false" class="notice">
      代理出口从 {{ env.previous_exit_ip }} 变成了 {{ env.exit_ip }}。平台可能把它当成异地登录。
      <NButton v-if="canOperate && a.can_use" text type="primary" size="small" @click="emit('confirmExit')">这是正常的</NButton>
    </NAlert>
    <NAlert v-if="channel?.problem && a.status === 'active'" type="warning" :show-icon="false" class="notice">授权续期失败：{{ channel.problem }}</NAlert>
    <NAlert v-if="a.paused && a.paused_reason" type="warning" :show-icon="false" class="notice">{{ a.paused_reason }}</NAlert>
    <NAlert v-else-if="a.status_reason && a.status !== 'active'" type="info" :show-icon="false" class="notice">{{ a.status_reason }}</NAlert>

    <footer>
      <span class="tp-muted when">{{ seen }}</span>
      <span v-if="!a.can_use && canOperate" class="tp-muted when">未授权给你</span>
      <NTooltip v-if="next" :disabled="!next.blocked">
        <template #trigger>
          <NButton size="small" type="primary" :disabled="!!next.blocked" :data-testid="`account-${next.event}`" @click="pick(next.event)">
            <template #icon><component :is="NEXT_ICONS[next.event]" :size="16" /></template>
            {{ next.label }}
          </NButton>
        </template>
        {{ next.blocked }}
      </NTooltip>
      <NButton v-else-if="usable && a.status === 'active'" size="small" secondary :disabled="a.paused" @click="emit('pause')">
        <template #icon><IconPlayerPause :size="16" /></template>
        暂停
      </NButton>
    </footer>
  </article>
</template>

<style scoped>
.card {
  display: grid;
  align-content: start;
  gap: 8px;
  padding: 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  box-shadow: var(--tp-card-shadow);
}

.card.dim {
  opacity: 0.75;
}

header {
  display: flex;
  align-items: center;
  gap: 6px;
}

.more {
  margin-left: auto;
}

h3 {
  margin: 0;
  font-size: 16px;
}

.open {
  color: var(--tp-text);
  text-decoration: none;
}

.open:hover {
  color: var(--tp-primary);
}

.notes {
  margin: 0;
  font-size: 12px;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

dl {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 4px 12px;
  margin: 0;
  font-size: 13px;
}

dt {
  color: var(--tp-text-muted);
}

dd {
  margin: 0;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  margin-right: 4px;
  border-radius: 50%;
}

.dot.on {
  background: var(--tp-success);
}

.dot.off {
  background: var(--tp-text-muted);
}

.notice {
  font-size: 12px;
}

footer {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 4px;
}

footer .when {
  font-size: 12px;
}

footer :deep(.n-button) {
  margin-left: auto;
}
</style>
