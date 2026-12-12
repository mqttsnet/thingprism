<script setup lang="ts">
import { IconAlertTriangle, IconX } from '@tabler/icons-vue'
import {
  NAlert,
  NButton,
  NCheckbox,
  NDatePicker,
  NInputNumber,
  NModal,
  NRadioButton,
  NRadioGroup,
  NSelect,
  NTag,
  useMessage,
} from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { useAccounts, type Account } from '@/features/accounts/api'
import { platformById, usePlatforms, useVariants, type VariantSummary } from '@/features/variants/api'
import PlatformBadge from '@/features/variants/components/PlatformBadge.vue'
import { ApiError, errorText } from '@/shared/api/client'
import { formatDateTime } from '@/shared/lib/format'
import { randomId } from '@/shared/lib/ids'

import { checkPublish, publish, useRefreshJobs, type Confirmation, type Job, type PublishMode } from '../api'

/**
 * Publish platform versions with accounts, now or at a time, spread out if wanted. What is sent
 * is frozen when the jobs are created: later edits do not change queued posts.
 *
 * Semi-automatic (the default) fills each post in on the platform and stops before its publish
 * button; the member checks the page and publishes it. Accounts published through an official API
 * have no such page, so they publish automatically or not at all. Each browser platform says what
 * its rules mean for publishing through a tool.
 *
 * Compliance warnings (absolute wording, contacts, unlabelled ads, one post on several accounts)
 * are listed before sending; the member confirms them, and the server refuses a submission with a
 * warning that was not confirmed.
 */
const props = defineProps<{ workspaceId: string; show: boolean; variantIds?: string[] }>()
const emit = defineEmits<{ 'update:show': [boolean]; published: [Job[]] }>()
const message = useMessage()
const refresh = useRefreshJobs()

const platforms = usePlatforms(() => props.workspaceId)
const variants = useVariants(() => props.workspaceId, {})
const accounts = useAccounts(() => props.workspaceId, { usable: true })

const chosen = ref<string[]>([])
const picks = ref<Record<string, string[]>>({})
const mode = ref<PublishMode>('semi')
const timing = ref<'now' | 'later'>('now')
const startAt = ref<number | null>(null)
const interval = ref(0)
const key = ref(randomId())
const sending = ref(false)
const confirmations = ref<Confirmation[]>([])
const acknowledged = ref(false)

watch(
  () => props.show,
  (open) => {
    if (!open) return
    chosen.value = [...(props.variantIds ?? [])]
    picks.value = {}
    mode.value = 'semi'
    acknowledged.value = false
    timing.value = 'now'
    startAt.value = Date.now() + 3600_000
    interval.value = 0
    key.value = randomId()
    preselect()
  },
)

/** A changed form is a new request; an unchanged one sent again is the same request. */
watch([chosen, picks, mode, timing, startAt, interval, acknowledged], () => (key.value = randomId()), { deep: true })

watch(() => accounts.data.value, preselect)

const byId = computed(() => new Map((variants.data.value?.items ?? []).map((v) => [v.document_id, v])))
const selected = computed(() => chosen.value.map((id) => byId.value.get(id)).filter((v): v is VariantSummary => !!v))
const options = computed(() =>
  (variants.data.value?.items ?? [])
    .filter((v) => !chosen.value.includes(v.document_id))
    .map((v) => ({
      label: `${platformById(platforms.data.value, v.platform)?.name ?? v.platform} · ${v.title || v.work_title || '无标题'}`,
      value: v.document_id,
    })),
)

function accountsFor(platform: string): Account[] {
  return (accounts.data.value ?? []).filter((a) => a.platform === platform && a.status !== 'disabled')
}

function official(platform: string): boolean {
  return platformById(platforms.data.value, platform)?.channel === 'official'
}

/** Semi-automatic needs a platform page to fill in: only versions for browser platforms have one. */
const semiPossible = computed(() => selected.value.some((v) => !official(v.platform)))
const effectiveMode = computed<PublishMode>(() => (semiPossible.value ? mode.value : 'auto'))

/** What each chosen browser platform's rules say about publishing through a tool. */
const ruleNotes = computed(() => {
  const seen = new Set<string>()
  const notes: { platform: string; name: string; text: string; semi: boolean }[] = []
  for (const v of selected.value) {
    const p = platformById(platforms.data.value, v.platform)
    if (!p?.automation_note || seen.has(p.id)) continue
    seen.add(p.id)
    notes.push({ platform: p.id, name: p.name, text: p.automation_note, semi: p.semi_recommended })
  }
  return notes
})
const autoAgainstAdvice = computed(() => effectiveMode.value === 'auto' && ruleNotes.value.some((n) => n.semi))

/** In semi-automatic mode, official-API accounts cannot be used: they would publish by themselves. */
function unavailable(platform: string): boolean {
  return effectiveMode.value === 'semi' && official(platform)
}

/** One account on a platform is the obvious choice: tick it. */
function preselect() {
  for (const v of selected.value) {
    if (picks.value[v.document_id]?.length) continue
    const list = accountsFor(v.platform)
    if (list.length === 1) picks.value = { ...picks.value, [v.document_id]: [list[0]!.id] }
  }
}

function toggle(variantId: string, accountId: string, on: boolean) {
  const current = new Set(picks.value[variantId] ?? [])
  if (on) current.add(accountId)
  else current.delete(accountId)
  picks.value = { ...picks.value, [variantId]: [...current] }
}

function add(variantId: string | null) {
  if (variantId && !chosen.value.includes(variantId)) {
    chosen.value = [...chosen.value, variantId]
    preselect()
  }
}

function drop(variantId: string) {
  chosen.value = chosen.value.filter((id) => id !== variantId)
  const rest = { ...picks.value }
  delete rest[variantId]
  picks.value = rest
}

const plan = computed(() => {
  const rows: { variant: VariantSummary; account: Account; at: Date | null }[] = []
  const base = timing.value === 'later' && startAt.value ? startAt.value : Date.now()
  for (const v of selected.value) {
    if (unavailable(v.platform)) continue
    for (const id of picks.value[v.document_id] ?? []) {
      const account = accountsFor(v.platform).find((a) => a.id === id)
      if (account) rows.push({ variant: v, account, at: null })
    }
  }
  rows.forEach((row, i) => {
    const offset = interval.value * i * 60_000
    row.at = timing.value === 'later' || offset ? new Date(base + offset) : null
  })
  return rows
})

const items = computed(() =>
  selected.value
    .filter((v) => !unavailable(v.platform))
    .map((v) => ({ variant_id: v.document_id, account_ids: picks.value[v.document_id] ?? [] }))
    .filter((item) => item.account_ids.length),
)

/** Ask the server which warnings these versions and accounts need confirmed. */
let checking = 0
watch(
  items,
  async (list) => {
    const run = ++checking
    acknowledged.value = false
    if (!list.length) {
      confirmations.value = []
      return
    }
    try {
      const found = await checkPublish(props.workspaceId, { items: list })
      if (run === checking) confirmations.value = found.confirmations
    } catch {
      // Sending still asks the server; its answer lists the warnings if any.
      if (run === checking) confirmations.value = []
    }
  },
  { deep: true },
)

const blocked = computed(() => selected.value.filter((v) => v.errors > 0))
const pastStart = computed(() => timing.value === 'later' && (!startAt.value || startAt.value < Date.now()))
const needsAck = computed(() => confirmations.value.length > 0 && !acknowledged.value)
const canSend = computed(() => plan.value.length > 0 && !blocked.value.length && !pastStart.value && !needsAck.value)

function warningFor(a: Account): string | null {
  if (a.status === 'logged_out') return a.official ? '未授权，授权后才会开始' : '未登录，登录后才会开始'
  if (a.status === 'needs_verification') return '平台要求验证，处理后才会开始'
  if (a.paused) return '队列已暂停'
  if (!a.official && !a.environment.runner_online) return '执行节点离线'
  return null
}

async function send() {
  sending.value = true
  try {
    const result = await publish(props.workspaceId, {
      request_key: key.value,
      items: items.value,
      start_at: timing.value === 'later' && startAt.value ? new Date(startAt.value).toISOString() : null,
      interval_minutes: interval.value,
      mode: effectiveMode.value,
      confirmed: acknowledged.value ? [...new Set(confirmations.value.map((c) => c.code))] : [],
    })
    const added = effectiveMode.value === 'semi' ? `已安排填写：${result.jobs.length} 条，填好后等你发布` : `已加入发布队列：${result.jobs.length} 条`
    message.success(result.replayed ? '这些发布已经创建过了' : added)
    emit('published', result.jobs)
    emit('update:show', false)
    await refresh()
  } catch (error) {
    if (error instanceof ApiError && error.code === 'needs_confirmation') {
      // Something changed since the list was read: show what the server wants confirmed.
      const details = error.details as { confirmations?: Confirmation[] } | undefined
      confirmations.value = details?.confirmations ?? []
      acknowledged.value = false
    }
    message.error(errorText(error, '没有加入发布队列，请稍后重试'))
  } finally {
    sending.value = false
  }
}
</script>

<template>
  <NModal :show="show" preset="card" title="发布" style="width: min(620px, 96vw)" :mask-closable="false" @update:show="emit('update:show', $event)">
    <section>
      <h3>1. 发什么</h3>
      <ul class="variants">
        <li v-for="v in selected" :key="v.document_id" data-testid="publish-variant">
          <PlatformBadge :short="platformById(platforms.data.value, v.platform)?.short ?? '?'" size="small" />
          <span class="title">{{ v.title || v.work_title || '无标题' }}</span>
          <NTag v-if="v.errors" type="error" size="small" round>
            <template #icon><IconAlertTriangle :size="12" /></template>
            {{ v.errors }} 个问题
          </NTag>
          <NButton quaternary circle size="tiny" :aria-label="`移除 ${v.title}`" @click="drop(v.document_id)"><IconX :size="14" /></NButton>
        </li>
      </ul>
      <NSelect :value="null" :options="options" filterable placeholder="添加平台稿…" size="small" @update:value="add" />
      <NAlert v-if="blocked.length" type="error" :show-icon="false" class="notice">
        {{ blocked.map((v) => v.title || v.work_title).join('、') }} 还有不符合平台要求的地方，先在平台稿里改好再发布。
      </NAlert>
    </section>

    <section v-if="selected.length">
      <h3>2. 怎么发</h3>
      <NRadioGroup v-if="semiPossible" v-model:value="mode" size="small" data-testid="publish-mode">
        <NRadioButton value="semi" data-testid="publish-mode-semi">半自动：填好等我发</NRadioButton>
        <NRadioButton value="auto" data-testid="publish-mode-auto">自动发布</NRadioButton>
      </NRadioGroup>
      <p class="tp-muted small hint">
        <template v-if="effectiveMode === 'semi'">
          执行节点用各账号的浏览器打开平台发布页，填好标题、正文和素材后停在发布前。你在「发布」页打开它核对，自己点发布，再回来标记已发布。
        </template>
        <template v-else-if="semiPossible">执行节点填好后直接点发布，看到平台的成功提示才算发出。</template>
        <template v-else>海外平台通过官方接口直接发布，没有半自动模式。</template>
      </p>
      <NAlert
        v-for="note in ruleNotes"
        :key="note.platform"
        :type="effectiveMode === 'auto' && note.semi ? 'warning' : 'info'"
        :show-icon="false"
        class="notice small"
        data-testid="publish-rule-note"
      >
        <strong>{{ note.name }}的平台规则：</strong>{{ note.text }}
      </NAlert>
      <p v-if="autoAgainstAdvice" class="warn small" data-testid="publish-auto-warning">
        你选了自动发布：上面的平台建议半自动，账号被处罚的风险更高。
      </p>
    </section>

    <section v-if="selected.length">
      <h3>3. 用哪些账号</h3>
      <div v-for="v in selected" :key="v.document_id" class="accounts">
        <div class="tp-muted small">{{ platformById(platforms.data.value, v.platform)?.name }} · {{ v.title || v.work_title }}</div>
        <p v-if="unavailable(v.platform)" class="tp-muted small">
          {{ platformById(platforms.data.value, v.platform)?.name }}通过官方接口发布，只能自动发布。需要发这条请选「自动发布」。
        </p>
        <p v-else-if="!accountsFor(v.platform).length" class="tp-muted small">
          没有可以使用的{{ platformById(platforms.data.value, v.platform)?.name }}账号。
          <RouterLink :to="{ name: 'accounts', params: { workspaceId } }">去添加</RouterLink>
        </p>
        <label v-for="a in unavailable(v.platform) ? [] : accountsFor(v.platform)" :key="a.id" class="account">
          <NCheckbox
            :checked="(picks[v.document_id] ?? []).includes(a.id)"
            :data-testid="`pick-${a.name}`"
            @update:checked="(on: boolean) => toggle(v.document_id, a.id, on)"
          />
          <span>{{ a.name }}</span>
          <span v-if="warningFor(a)" class="warn small">{{ warningFor(a) }}</span>
        </label>
      </div>
    </section>

    <section v-if="plan.length">
      <h3>4. 什么时候</h3>
      <NRadioGroup v-model:value="timing" size="small">
        <NRadioButton value="now">现在</NRadioButton>
        <NRadioButton value="later" data-testid="publish-later">定时</NRadioButton>
      </NRadioGroup>
      <div class="timing">
        <NDatePicker
          v-if="timing === 'later'"
          v-model:value="startAt"
          type="datetime"
          size="small"
          :is-date-disabled="(ts: number) => ts < Date.now() - 86400_000"
          data-testid="publish-start"
        />
        <label v-if="plan.length > 1" class="interval small">
          每条间隔
          <NInputNumber v-model:value="interval" size="small" :min="0" :max="1440" :show-button="false" class="minutes" />
          分钟
        </label>
      </div>
      <p v-if="pastStart" class="error small">发布时间已经过去了，请选择以后的时间。</p>
    </section>

    <section v-if="plan.length">
      <h3>确认</h3>
      <ol class="plan">
        <li v-for="(row, i) in plan" :key="i">
          <span class="title">{{ row.variant.title || row.variant.work_title }}</span>
          <span class="tp-muted">→ {{ row.account.name }}</span>
          <span class="tp-muted when">{{ row.at ? formatDateTime(row.at) : '立即' }}{{ effectiveMode === 'semi' ? ' 填写' : '' }}</span>
        </li>
      </ol>
      <p class="tp-muted small">
        {{ effectiveMode === 'semi' ? '填进平台的' : '发出去的' }}是平台稿此刻的内容，会记为一次「提交发布」修订。加入队列后再修改平台稿，不会改变已排队的内容。
      </p>
      <div v-if="confirmations.length" class="confirmations" data-testid="publish-confirmations">
        <p class="small"><strong>发布前请确认这些提醒：</strong></p>
        <ul>
          <li v-for="(c, i) in confirmations" :key="i" data-testid="publish-confirmation" :data-code="c.code">
            <IconAlertTriangle :size="14" />
            <span><span class="tp-muted">{{ platformById(platforms.data.value, c.platform)?.name }} · {{ c.title }}：</span>{{ c.message }}</span>
          </li>
        </ul>
        <NCheckbox v-model:checked="acknowledged" data-testid="publish-acknowledge">我已逐条核对，仍然要发布</NCheckbox>
      </div>
    </section>

    <div class="actions">
      <NButton @click="emit('update:show', false)">取消</NButton>
      <NButton type="primary" :disabled="!canSend" :loading="sending" data-testid="publish-submit" @click="send">
        {{ effectiveMode === 'semi' ? '开始填写' : '加入发布队列' }}{{ plan.length ? `（${plan.length} 条）` : '' }}
      </NButton>
    </div>
  </NModal>
</template>

<style scoped>

section {
  margin-bottom: 18px;
}

h3 {
  margin: 0 0 8px;
  font-size: 14px;
}

.variants {
  display: grid;
  gap: 6px;
  margin: 0 0 8px;
  padding: 0;
  list-style: none;
}

.variants li {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}

.title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.notice {
  margin-top: 8px;
}

.hint {
  margin: 6px 0 0;
}

.accounts {
  display: grid;
  gap: 6px;
  margin-bottom: 10px;
}

.account {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  cursor: pointer;
}

.warn {
  color: var(--tp-warning);
}

.small {
  font-size: 12px;
}

.error {
  color: var(--tp-error);
}

.timing {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-top: 8px;
}

.interval {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.minutes {
  width: 72px;
}

.plan {
  display: grid;
  gap: 4px;
  max-height: 200px;
  overflow: auto;
  margin: 0 0 8px;
  padding-left: 20px;
  font-size: 13px;
}

.plan li {
  display: flex;
  gap: 8px;
}

.when {
  margin-left: auto;
  white-space: nowrap;
}

.confirmations {
  display: grid;
  gap: 6px;
  padding: 8px 10px;
  border-radius: var(--tp-radius);
  background: var(--tp-warning-soft);
}

.confirmations p {
  margin: 0;
}

.confirmations ul {
  display: grid;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 13px;
}

.confirmations li {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  color: var(--tp-warning);
}

.confirmations li span {
  color: var(--tp-text);
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
