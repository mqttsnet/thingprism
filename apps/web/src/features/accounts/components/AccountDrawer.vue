<script setup lang="ts">
import { IconLogin, IconPlayerPlay, IconPlugConnected, IconPointer, IconSettings, IconShieldCheck, IconTarget } from '@tabler/icons-vue'
import { useQuery } from '@tanstack/vue-query'
import { NAlert, NButton, NDrawer, NDrawerContent, NEmpty, NSpin, NTag, NTimeline, NTimelineItem, NTooltip } from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { auditDetails, type AuditEvent } from '@/features/audit/details'
import type { ChannelInfo } from '@/features/channels/api'
import { fetchJobs, STATUS_TONE as JOB_TONE } from '@/features/publishing/api'
import PlatformBadge from '@/features/variants/components/PlatformBadge.vue'
import { formatDateTime, formatTime } from '@/shared/lib/format'

import { checkBlocked, nextStep, type AccountEvent } from '../accountActions'
import { LEASE_LABELS, STATUS_TONE, useAccountActivity, type Account } from '../api'

/** One account at a glance: whether it can post now and why not, where its browser runs, its
 * latest posts and everything that happened to it (logins, checks, changes, exits, posts). */
const props = defineProps<{
  workspaceId: string
  account: Account | null
  platform: { name: string; short: string } | null
  isAdmin: boolean
  canOperate: boolean
  channel?: ChannelInfo | null
}>()
const emit = defineEmits<{ close: []; act: [Account, AccountEvent] }>()

const PAGE = 20
const a = computed(() => props.account)
const who = computed(() => ({ isAdmin: props.isAdmin, canOperate: props.canOperate }))
const usable = computed(() => !!a.value && props.canOperate && a.value.can_use)
const next = computed(() => (a.value ? nextStep(a.value, who.value, props.channel) : null))
const NEXT_ICONS = { login: IconLogin, takeover: IconPointer, resume: IconPlayerPlay, connect: IconPlugConnected, target: IconTarget }
const checkReason = computed(() => (a.value ? checkBlocked(a.value) : null))

// The activity log is for the people who may use the account, like the audit log is for admins.
const seesActivity = computed(() => !!a.value && (props.isAdmin || usable.value))
const limit = ref(PAGE)
watch(
  () => a.value?.id,
  () => (limit.value = PAGE),
)
const activity = useAccountActivity(
  () => props.workspaceId,
  () => (seesActivity.value ? a.value!.id : null),
  limit,
)
const events = computed(() => activity.data.value?.items ?? [])
const more = computed(() => (activity.data.value?.total ?? 0) > events.value.length)

const jobs = useQuery({
  queryKey: computed(() => ['publish-jobs', props.workspaceId, { accountId: a.value?.id, limit: 5 }]),
  queryFn: () => fetchJobs(props.workspaceId, { accountId: a.value!.id, limit: 5 }),
  enabled: computed(() => !!a.value),
  refetchInterval: 15000,
})

function tone(e: AuditEvent): 'default' | 'success' | 'warning' | 'error' | 'info' {
  const loggedIn = e.details?.logged_in
  if (e.action.endsWith('failed') || e.action === 'account.login_lost') return 'error'
  if (loggedIn === false || ['paused', 'exit_changed', 'unknown'].some((end) => e.action.endsWith(end))) return 'warning'
  if (loggedIn === true || e.action.endsWith('succeeded') || e.action === 'account.logged_in') return 'success'
  return 'default'
}

/** The account and its platform are this drawer's subject; its timeline does not repeat them. */
const detailsOf = (e: AuditEvent) => auditDetails(e, undefined, ['account', 'platform'])

function act(event: AccountEvent) {
  if (a.value) emit('act', a.value, event)
}
</script>

<template>
  <NDrawer :show="!!account" :width="520" placement="right" @update:show="!$event && emit('close')">
    <NDrawerContent v-if="a" closable :title="a.name" :native-scrollbar="false">
      <div class="head" data-testid="account-drawer">
        <PlatformBadge :short="platform?.short ?? '?'" :name="platform?.name ?? a.platform" size="small" />
        <NTag :type="STATUS_TONE[a.status]" round size="small" data-testid="drawer-status">{{ a.status_label }}</NTag>
        <NTag v-if="a.paused" type="warning" round size="small">已暂停</NTag>
        <NTag v-if="a.checking" type="info" round size="small">检查中</NTag>
        <NTag v-else-if="a.lease" type="info" round size="small">
          {{ LEASE_LABELS[a.lease.holder_kind] }}<template v-if="a.lease.holder_user_name">（{{ a.lease.holder_user_name }}）</template>
        </NTag>
      </div>
      <p class="tp-muted when">
        {{ a.last_login_at ? `${formatTime(a.last_login_at)}登录` : '还没有登录过' }}
        <template v-if="a.last_checked_at"> · {{ formatTime(a.last_checked_at) }}检查过登录</template>
      </p>

      <NAlert v-if="a.environment.exit_changed" type="warning" :show-icon="false" class="block">
        代理出口从 {{ a.environment.previous_exit_ip }} 变成了 {{ a.environment.exit_ip }}。平台可能把它当成异地登录。
        <NButton v-if="usable" text type="primary" size="small" @click="act('confirmExit')">这是正常的</NButton>
      </NAlert>
      <NAlert v-if="a.paused && a.paused_reason" type="warning" :show-icon="false" class="block">{{ a.paused_reason }}</NAlert>
      <NAlert v-else-if="a.status_reason && a.status !== 'active'" type="info" :show-icon="false" class="block">{{ a.status_reason }}</NAlert>

      <div v-if="usable || isAdmin" class="actions">
        <NTooltip v-if="next" :disabled="!next.blocked">
          <template #trigger>
            <NButton type="primary" size="small" :disabled="!!next.blocked" @click="act(next.event)">
              <template #icon><component :is="NEXT_ICONS[next.event]" :size="16" /></template>
              {{ next.label }}
            </NButton>
          </template>
          {{ next.blocked }}
        </NTooltip>
        <template v-if="a.official">
          <NButton v-if="usable && next?.event !== 'connect'" size="small" secondary data-testid="drawer-connect" @click="act('connect')">
            <template #icon><IconPlugConnected :size="16" /></template>
            {{ channel?.connection ? '重新授权' : '授权' }}
          </NButton>
          <NButton v-if="usable && channel?.connection && channel.targets && next?.event !== 'target'" size="small" quaternary @click="act('target')">
            <template #icon><IconTarget :size="16" /></template>
            选择{{ channel.targets }}
          </NButton>
        </template>
        <NTooltip v-else-if="usable" :disabled="!checkReason">
          <template #trigger>
            <NButton size="small" secondary :disabled="!!checkReason" data-testid="drawer-check" @click="act('check')">
              <template #icon><IconShieldCheck :size="16" /></template>
              {{ a.checking ? '正在检查登录…' : '检查登录状态' }}
            </NButton>
          </template>
          {{ checkReason }}
        </NTooltip>
        <NButton v-if="isAdmin && !a.official" size="small" quaternary :disabled="!!a.lease" @click="act('environment')">
          <template #icon><IconSettings :size="16" /></template>
          浏览器环境
        </NButton>
      </div>

      <section class="section">
        <h3>账号</h3>
        <dl>
          <template v-if="a.platform_uid">
            <dt>平台 ID</dt>
            <dd>{{ a.platform_uid }}</dd>
          </template>
          <dt>负责人</dt>
          <dd>{{ a.owner_name ?? '—' }}</dd>
          <template v-if="a.tags.length">
            <dt>标签</dt>
            <dd class="tags">
              <NTag v-for="t in a.tags" :key="t" size="tiny" :bordered="false">{{ t }}</NTag>
            </dd>
          </template>
          <template v-if="a.notes">
            <dt>备注</dt>
            <dd class="notes">{{ a.notes }}</dd>
          </template>
          <template v-if="a.official">
            <dt>最近授权</dt>
            <dd>{{ a.last_login_at ? formatDateTime(a.last_login_at) : '从未' }}</dd>
          </template>
          <template v-else>
            <dt>最近登录</dt>
            <dd>{{ a.last_login_at ? formatDateTime(a.last_login_at) : '从未' }}</dd>
            <dt>最近检查</dt>
            <dd>{{ a.last_checked_at ? formatDateTime(a.last_checked_at) : '从未' }}</dd>
          </template>
          <template v-if="isAdmin && a.grants">
            <dt>授权成员</dt>
            <dd>{{ a.grants.length ? `${a.grants.length} 人` : '只有管理员' }}</dd>
          </template>
        </dl>
      </section>

      <section v-if="a.official" class="section">
        <h3>官方接口</h3>
        <dl>
          <dt>授权账号</dt>
          <dd>{{ channel?.as ?? '未授权' }}</dd>
          <template v-if="channel?.targets">
            <dt>发布到</dt>
            <dd>{{ channel.target ?? `未选择${channel.targets}` }}</dd>
          </template>
          <template v-if="channel?.connection?.expires_at">
            <dt>授权有效期</dt>
            <dd>{{ formatDateTime(channel.connection.expires_at) }}<span class="tp-muted">（到期前自动续期）</span></dd>
          </template>
          <template v-if="channel?.problem">
            <dt>续期</dt>
            <dd>{{ channel.problem }}</dd>
          </template>
        </dl>
        <p class="tp-muted hint">通过平台的官方接口发布，不打开浏览器，也不使用执行节点和代理。</p>
      </section>
      <section v-else class="section">
        <h3>浏览器环境</h3>
        <dl>
          <dt>执行节点</dt>
          <dd>
            <span class="dot" :class="a.environment.runner_online ? 'on' : 'off'" />
            {{ a.environment.runner_name ?? '未分配' }}<span v-if="a.environment.runner_name && !a.environment.runner_online" class="tp-muted">（离线）</span>
          </dd>
          <dt>代理</dt>
          <dd>{{ a.environment.proxy_name ?? '直连' }}</dd>
          <dt>出口</dt>
          <dd>
            <template v-if="a.environment.exit_ip">
              {{ a.environment.exit_ip }}<span v-if="a.environment.exit_location" class="tp-muted"> · {{ a.environment.exit_location }}</span>
              <span v-if="a.environment.exit_checked_at" class="tp-muted"> · {{ formatTime(a.environment.exit_checked_at) }}</span>
            </template>
            <span v-else-if="a.environment.proxy_id" class="tp-muted">还没有记录（检查登录或发布时记下）</span>
            <span v-else class="tp-muted">直连，用执行节点本机的网络</span>
          </dd>
          <dt>语言和时区</dt>
          <dd>{{ a.environment.locale }} · {{ a.environment.timezone }}</dd>
          <dt>窗口</dt>
          <dd>{{ a.environment.viewport_width }} × {{ a.environment.viewport_height }}</dd>
          <dt>出口变化时</dt>
          <dd>{{ a.environment.block_on_exit_change ? '暂停发布，等人确认' : '提醒，照常发布' }}</dd>
        </dl>
      </section>

      <section class="section">
        <h3>
          最近发布
          <RouterLink :to="{ name: 'publish', params: { workspaceId }, query: { account: a.id } }" class="all">全部</RouterLink>
        </h3>
        <NSpin :show="jobs.isPending.value">
          <ul v-if="jobs.data.value?.items.length" class="jobs" data-testid="drawer-jobs">
            <li v-for="j in jobs.data.value.items" :key="j.id">
              <NTag :type="JOB_TONE[j.status]" size="small" round>{{ j.status_label }}</NTag>
              <RouterLink :to="{ name: 'publish', params: { workspaceId }, query: { job: j.id } }" class="title">{{ j.title || j.work_title }}</RouterLink>
              <time class="tp-muted">{{ formatTime(j.finished_at ?? j.scheduled_at ?? j.created_at) }}</time>
            </li>
          </ul>
          <p v-else-if="jobs.isSuccess.value" class="tp-muted small">还没有发布过</p>
        </NSpin>
      </section>

      <section v-if="seesActivity" class="section">
        <h3>动态</h3>
        <NSpin :show="activity.isPending.value">
          <NTimeline v-if="events.length" data-testid="account-activity">
            <NTimelineItem
              v-for="e in events"
              :key="e.id"
              :type="tone(e)"
              :title="`${e.actor_name} · ${e.action_label}`"
              :time="formatDateTime(e.created_at)"
            >
              <div v-if="detailsOf(e)" class="small">{{ detailsOf(e) }}</div>
            </NTimelineItem>
          </NTimeline>
          <NEmpty v-else-if="activity.isSuccess.value" size="small" description="还没有记录" />
        </NSpin>
        <NButton v-if="more" size="small" quaternary block :loading="activity.isFetching.value" @click="limit += PAGE">加载更多</NButton>
      </section>
    </NDrawerContent>
  </NDrawer>
</template>

<style scoped>
.head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.when {
  margin: 8px 0 12px;
  font-size: 13px;
}

.block {
  margin-bottom: 12px;
  font-size: 13px;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.section {
  margin-top: 20px;
}

h3 {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin: 0 0 8px;
  font-size: 14px;
}

.hint {
  margin: 8px 0 0;
  font-size: 12px;
}

h3 .all {
  margin-left: auto;
  font-size: 12px;
  font-weight: normal;
}

dl {
  display: grid;
  grid-template-columns: 84px 1fr;
  gap: 6px 12px;
  margin: 0;
  font-size: 13px;
}

dt {
  color: var(--tp-text-muted);
}

dd {
  margin: 0;
  min-width: 0;
  overflow-wrap: anywhere;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.notes {
  white-space: pre-wrap;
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

.jobs {
  margin: 0;
  padding: 0;
  list-style: none;
}

.jobs li {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
  border-bottom: 1px solid var(--tp-border);
  font-size: 13px;
}

.jobs .title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.jobs time {
  flex: none;
  font-size: 12px;
}

.small {
  font-size: 12px;
}
</style>
