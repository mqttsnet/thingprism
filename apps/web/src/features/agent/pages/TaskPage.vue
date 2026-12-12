<script setup lang="ts">
import {
  IconAlertTriangle,
  IconCircleCheck,
  IconCircleX,
  IconEye,
  IconHandStop,
  IconPencil,
  IconPlayerStop,
  IconSend,
  IconTrash,
  IconUser,
} from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import { NAlert, NButton, NCard, NCollapse, NCollapseItem, NInput, NSpin, NTag, useDialog, useMessage } from 'naive-ui'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { ApiError } from '@/shared/api/client'
import { formatDateTime, formatTime, formatTokens } from '@/shared/lib/format'
import { renderLight } from '@/shared/lib/markdown'
import PageHeader from '@/shared/ui/PageHeader.vue'

import {
  ACTIVE,
  APPROVALS,
  continueTask,
  decideStep,
  deleteTask,
  STATUS_TONE,
  stopTask,
  useTask,
  type Step,
  type TaskDetail,
} from '../api'

/** One task: what the agent said and did, step by step, with the steps that wait for you. */
const { workspaceId } = useWorkspace()
const route = useRoute()
const router = useRouter()
const message = useMessage()
const dialog = useDialog()
const queryClient = useQueryClient()
const taskId = computed(() => String(route.params.taskId))
const task = useTask(workspaceId, taskId)
const busy = ref<string | null>(null)
const notes = ref<Record<string, string>>({})
const followUp = ref('')

const active = computed(() => !!task.data.value && ACTIVE.includes(task.data.value.status))
const working = computed(() => task.data.value?.status === 'running' || task.data.value?.status === 'queued')
const mcp = computed(() => task.data.value?.source === 'mcp')
const approvalLabel = computed(() => APPROVALS.find((a) => a.value === task.data.value?.approval)?.label)
const usageTitle = computed(() => {
  const usage = task.data.value?.usage
  if (!usage) return ''
  const parts = [`输入 ${usage.input_tokens}（其中缓存 ${usage.cached_input_tokens}）`, `输出 ${usage.output_tokens}`]
  if (usage.reasoning_tokens) parts.push(`其中思考 ${usage.reasoning_tokens}`)
  return parts.join(' · ')
})

const STEP_STATUS: Record<Step['status'], { label: string; tone: 'default' | 'info' | 'warning' | 'success' | 'error' }> = {
  queued: { label: '待执行', tone: 'default' },
  waiting: { label: '等你确认', tone: 'warning' },
  approved: { label: '已批准', tone: 'info' },
  declined: { label: '已拒绝', tone: 'default' },
  done: { label: '完成', tone: 'success' },
  failed: { label: '出错', tone: 'error' },
  rejected: { label: '已拒绝', tone: 'default' },
  cancelled: { label: '未执行', tone: 'default' },
}
const RISK_ICON = { read: IconEye, write: IconPencil, publish: IconSend } as const

function show(updated: TaskDetail) {
  queryClient.setQueryData(['agent-task', workspaceId.value, taskId.value], updated)
  void queryClient.invalidateQueries({ queryKey: ['agent-tasks', workspaceId.value] })
}

// The workbench keeps its 需要处理 lines for a while; a task that starts or stops waiting updates its line.
watch(
  () => task.data.value?.status,
  (now, before) => {
    if (now !== before) void queryClient.invalidateQueries({ queryKey: ['dashboard-attention', 'agent', workspaceId.value] })
  },
)

async function act(key: string, run: () => Promise<TaskDetail | void>) {
  busy.value = key
  try {
    const updated = await run()
    if (updated) show(updated)
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '操作失败，请重试')
  } finally {
    busy.value = null
  }
}

const decide = (step: Step, approve: boolean) =>
  act(`${step.id}:${approve}`, () => decideStep(workspaceId.value, taskId.value, step.id, approve, notes.value[step.id] ?? ''))
const stop = () => act('stop', () => stopTask(workspaceId.value, taskId.value))

async function send() {
  const text = followUp.value.trim()
  if (!text) return
  await act('follow', async () => {
    const updated = await continueTask(workspaceId.value, taskId.value, text)
    followUp.value = ''
    return updated
  })
}

function remove() {
  dialog.warning({
    title: '删除这个任务？',
    content: '只删除任务记录；它已经做过的事（新建的作品、发布任务等）不受影响。',
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: () =>
      act('delete', async () => {
        await deleteTask(workspaceId.value, taskId.value)
        void queryClient.invalidateQueries({ queryKey: ['agent-tasks', workspaceId.value] })
        await router.replace({ name: 'agent', params: { workspaceId: workspaceId.value } })
      }),
  })
}

/** Links in a report point at pages of the app: open them here instead of reloading. */
function follow(event: MouseEvent) {
  const link = (event.target as HTMLElement).closest('a[data-app-link]')
  if (!link) return
  event.preventDefault()
  void router.push(link.getAttribute('href') ?? '/')
}

function brief(step: Step): string {
  if (step.summary && step.summary !== step.tool_title) return step.summary
  const args = step.arguments ?? {}
  const parts = Object.entries(args)
    .filter(([, v]) => v !== '' && v !== null && !(Array.isArray(v) && !v.length))
    .map(([k, v]) => `${k}: ${Array.isArray(v) ? `${v.length} 项` : String(v).slice(0, 40)}`)
  return parts.join('，')
}

const pretty = (value: unknown) => JSON.stringify(value, null, 2)
</script>

<template>
  <div v-if="task.data.value" class="task-page">
    <PageHeader :title="task.data.value.title" :trail="['AI 任务']">
      <template #actions>
        <NButton v-if="active" :loading="busy === 'stop'" :disabled="task.data.value.stop_requested" data-testid="agent-stop" @click="stop">
          <template #icon><IconPlayerStop :size="16" /></template>
          {{ task.data.value.stop_requested ? '正在停止…' : '停止' }}
        </NButton>
        <NButton v-else quaternary :loading="busy === 'delete'" @click="remove">
          <template #icon><IconTrash :size="16" /></template>
          删除
        </NButton>
      </template>
    </PageHeader>

    <div class="meta tp-muted">
      <NTag :type="STATUS_TONE[task.data.value.status]" :bordered="false" round data-testid="agent-status" :data-status="task.data.value.status">
        {{ task.data.value.status_label }}
      </NTag>
      <span>{{ task.data.value.created_by_name }} · {{ formatDateTime(task.data.value.created_at) }}</span>
      <span v-if="mcp">外部 AI 客户端经 MCP 做的修改；发布类操作要在这里确认后才执行</span>
      <template v-else>
        <span>{{ task.data.value.provider_name }} · {{ task.data.value.model }}</span>
        <span>{{ approvalLabel }}</span>
      </template>
      <span v-if="task.data.value.schedule_name">定时：{{ task.data.value.schedule_name }}</span>
      <span v-if="task.data.value.usage" data-testid="agent-usage" :title="usageTitle">
        模型请求 {{ task.data.value.usage.model_calls }} 次 · {{ formatTokens(task.data.value.usage.input_tokens) }} → {{ formatTokens(task.data.value.usage.output_tokens) }} token
      </span>
    </div>

    <NAlert v-if="task.data.value.status === 'failed' && task.data.value.error_message" type="error" :bordered="false" class="block">
      {{ task.data.value.error_message }}
    </NAlert>

    <ol class="steps">
      <li v-for="step in task.data.value.steps" :key="step.id" class="step" :class="`kind-${step.kind}`" data-testid="agent-step" :data-kind="step.kind" :data-status="step.status">
        <template v-if="step.kind === 'user'">
          <IconUser :size="18" class="step-icon" />
          <div class="bubble">{{ step.text }}</div>
        </template>

        <template v-else-if="step.kind === 'thought'">
          <span class="step-icon dot" />
          <p class="thought tp-muted">{{ step.text }}</p>
        </template>

        <template v-else-if="step.kind === 'answer'">
          <IconCircleCheck :size="18" class="step-icon done" />
          <NCard size="small" class="report" data-testid="agent-result">
            <!-- eslint-disable-next-line vue/no-v-html -- renderLight escapes the text first -->
            <div class="tp-doc" @click="follow" v-html="renderLight(step.text)" />
          </NCard>
        </template>

        <template v-else>
          <component :is="RISK_ICON[step.risk ?? 'read']" :size="18" class="step-icon" :class="`risk-${step.risk}`" />
          <div class="tool">
            <NCard
              v-if="step.status === 'waiting'"
              size="small"
              class="approval"
              data-testid="agent-approval"
            >
              <div class="approval-head">
                <IconHandStop :size="18" />
                <strong>{{ step.tool_title }}：等你确认</strong>
              </div>
              <p class="approval-summary">{{ step.summary }}</p>
              <template v-if="task.data.value.can_decide">
                <NInput
                  v-model:value="notes[step.id]"
                  size="small"
                  placeholder="备注（可选），拒绝时 AI 会看到"
                  class="note"
                />
                <div class="approval-actions">
                  <NButton type="primary" size="small" :loading="busy === `${step.id}:true`" data-testid="agent-approve" @click="decide(step, true)">
                    批准执行
                  </NButton>
                  <NButton size="small" :loading="busy === `${step.id}:false`" data-testid="agent-reject" @click="decide(step, false)">
                    拒绝
                  </NButton>
                </div>
              </template>
              <p v-else class="tp-muted small">等发起人或管理员确认。</p>
            </NCard>
            <NCollapse v-else>
              <NCollapseItem :name="step.id">
                <template #header>
                  <span class="tool-line">
                    <strong>{{ step.tool_title }}</strong>
                    <span class="tp-muted">{{ brief(step) }}</span>
                  </span>
                </template>
                <template #header-extra>
                  <NTag :type="STEP_STATUS[step.status].tone" size="small" :bordered="false">
                    {{ STEP_STATUS[step.status].label }}
                  </NTag>
                </template>
                <div class="details">
                  <p v-if="step.decided_by_name" class="tp-muted small">
                    {{ step.status === 'rejected' ? '拒绝' : '批准' }}：{{ step.decided_by_name }} · {{ formatTime(step.decided_at!) }}
                    <template v-if="step.note">（{{ step.note }}）</template>
                  </p>
                  <p v-if="step.error" class="error"><IconCircleX :size="14" /> {{ step.error }}</p>
                  <pre v-if="step.arguments && Object.keys(step.arguments).length">{{ pretty(step.arguments) }}</pre>
                  <pre v-if="step.output" class="output">{{ pretty(step.output) }}</pre>
                </div>
              </NCollapseItem>
            </NCollapse>
          </div>
        </template>
      </li>
      <li v-if="working" class="step working">
        <NSpin :size="16" class="step-icon" />
        <p class="tp-muted">{{ task.data.value.stop_requested ? '做完这一步就停止…' : 'AI 正在处理…' }}</p>
      </li>
    </ol>

    <NAlert v-if="task.data.value.status === 'waiting'" type="warning" :bordered="false" class="block" :show-icon="false">
      <IconAlertTriangle :size="16" />
      {{ mcp ? 'MCP 客户端的操作等你确认，确认后立即执行，客户端可以查到结果。' : '任务停在这里，等你确认上面的操作。' }}
    </NAlert>

    <NCard v-if="!active && !mcp" size="small" class="follow">
      <NInput
        v-model:value="followUp"
        type="textarea"
        :autosize="{ minRows: 1, maxRows: 6 }"
        placeholder="继续追加要求，AI 会接着刚才的结果做"
        data-testid="agent-follow-up"
        @keydown.ctrl.enter="send"
        @keydown.meta.enter="send"
      />
      <NButton type="primary" :loading="busy === 'follow'" :disabled="!followUp.trim()" data-testid="agent-follow-send" @click="send">
        继续
      </NButton>
    </NCard>
  </div>
  <NSpin v-else-if="task.isLoading.value" class="loading" />
  <NAlert v-else type="error" :bordered="false">任务不存在或已删除。</NAlert>
</template>

<style scoped>
.meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 16px;
  margin: -12px 0 20px;
  font-size: 13px;
}

.block {
  margin-bottom: 16px;
}

.steps {
  display: grid;
  gap: 14px;
  list-style: none;
  margin: 0 0 20px;
  padding: 0;
}

.step {
  display: grid;
  grid-template-columns: 24px 1fr;
  gap: 12px;
  align-items: start;
}

.step-icon {
  margin-top: 4px;
  color: var(--tp-text-muted);
}

.step-icon.done,
.step-icon.risk-read {
  color: var(--tp-success);
}

.step-icon.risk-write {
  color: var(--tp-info);
}

.step-icon.risk-publish {
  color: var(--tp-primary);
}

.dot {
  width: 8px;
  height: 8px;
  margin: 9px 0 0 5px;
  border-radius: 50%;
  background: var(--tp-border);
}

.bubble {
  justify-self: start;
  max-width: 760px;
  padding: 10px 14px;
  border-radius: var(--tp-radius);
  background: var(--tp-secondary-soft);
  white-space: pre-wrap;
}

.thought {
  margin: 2px 0 0;
  white-space: pre-wrap;
}

.tool-line {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 13px;
}

.details pre {
  max-height: 320px;
  overflow: auto;
  margin: 8px 0 0;
  padding: 10px 12px;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
  font-size: 12px;
  white-space: pre-wrap;
  word-break: break-all;
}

.error {
  display: flex;
  align-items: center;
  gap: 4px;
  margin: 4px 0;
  color: var(--tp-error);
}

.approval {
  border-color: var(--tp-warning);
  background: var(--tp-warning-soft);
}

.approval-head {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--tp-warning);
}

.approval-summary {
  margin: 8px 0 12px;
  font-size: 15px;
}

.note {
  margin-bottom: 10px;
}

.approval-actions {
  display: flex;
  gap: 8px;
}

.small {
  font-size: 12px;
}

.report {
  max-width: 860px;
}

.follow :deep(.n-card__content) {
  display: flex;
  gap: 12px;
  align-items: flex-end;
}

.loading {
  display: block;
  margin: 80px auto;
}
</style>
