<script setup lang="ts">
import {
  IconArrowRight,
  IconCalendarRepeat,
  IconChecklist,
  IconMessageQuestion,
  IconPlugConnected,
  IconRobot,
  IconSparkles,
  IconTools,
} from '@tabler/icons-vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  NAlert,
  NButton,
  NCard,
  NEmpty,
  NInput,
  NRadioButton,
  NRadioGroup,
  NSelect,
  NSwitch,
  NTag,
  NTooltip,
  useMessage,
  type SelectOption,
} from 'naive-ui'
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { useAIStatus } from '@/features/ai/api'
import ModelPicker from '@/features/ai/components/ModelPicker.vue'
import { choiceKey } from '@/features/ai/modelChoices'
import { api, ApiError, unwrap } from '@/shared/api/client'
import { formatDateTime, formatTime } from '@/shared/lib/format'
import { randomId } from '@/shared/lib/ids'
import PageHeader from '@/shared/ui/PageHeader.vue'

import {
  APPROVALS,
  browserTimezone,
  createTask,
  repeatLabel,
  STATUS_TONE,
  useSchedules,
  useTasks,
  useTemplates,
  type Approval,
  type Mention,
  type TaskStatus,
  type Template,
} from '../api'

/**
 * AI 任务: say what needs doing, the agent does it with ThingPrism's own tools and asks before it
 * publishes. Templates (「/」) fill the box; 「@」 points it at works, platform versions or accounts.
 */
const { workspaceId, isAdmin } = useWorkspace()
const route = useRoute()
const router = useRouter()
const message = useMessage()
const queryClient = useQueryClient()
const status = useAIStatus(workspaceId)
const templates = useTemplates(workspaceId)
const schedules = useSchedules(workspaceId)

/** The side column: the scheduled tasks that run by themselves, soonest first. */
const upcoming = computed(() =>
  (schedules.data.value ?? [])
    .filter((s) => s.enabled && s.next_run_at)
    .sort((a, b) => (a.next_run_at ?? '').localeCompare(b.next_run_at ?? ''))
    .slice(0, 3),
)

/** How a task gets done, for the empty list. */
const STEPS = [
  { icon: IconMessageQuestion, title: '说出要做的事', text: '用一句话描述，或者点模板；@ 可以指定作品和账号。' },
  { icon: IconTools, title: 'AI 用 ThingPrism 去做', text: '查看发布和账号、写稿、生成平台稿、检查登录、排期。' },
  { icon: IconChecklist, title: '关键操作先问你', text: '发布、重试、取消这些会影响平台的操作，等你确认才执行。' },
]

const goal = ref('')
const template = ref<string | null>(null)
const approval = ref<Approval>('publish')
const picked = ref<string | null>(null)
const mentionKeys = ref<string[]>([])
const mentionLabels = ref(new Map<string, Mention>())
const starting = ref(false)
const goalInput = ref<InstanceType<typeof NInput> | null>(null)

const choices = computed(() => status.data.value?.choices ?? [])
const chosen = computed(
  () => choices.value.find((c) => choiceKey(c) === picked.value) ?? choices.value.find((c) => c.is_default) ?? null,
)

// ---------------------------------------------------------------- templates and mentions

function useTemplate(t: Template) {
  template.value = t.key
  goal.value = t.goal
  approval.value = t.approval
  if (t.needs === 'work' && !mentionKeys.value.some((k) => k.startsWith('work:'))) {
    message.info('这个模板需要用 @ 选一篇作品')
  }
  void nextTick(() => goalInput.value?.focus())
}

const accounts = useQuery({
  queryKey: computed(() => ['accounts', workspaceId.value]),
  queryFn: () =>
    unwrap(api.GET('/api/workspaces/{workspace_id}/accounts', { params: { path: { workspace_id: workspaceId.value } } })),
})
const workSearch = ref('')
const works = useQuery({
  queryKey: computed(() => ['agent-mention-works', workspaceId.value, workSearch.value]),
  queryFn: () =>
    unwrap(
      api.GET('/api/workspaces/{workspace_id}/works', {
        params: { path: { workspace_id: workspaceId.value }, query: { q: workSearch.value || undefined, limit: 20 } },
      }),
    ),
})

const mentionOptions = computed<SelectOption[]>(() => {
  const q = workSearch.value.trim().toLowerCase()
  const workOptions = (works.data.value?.items ?? []).map((w) => ({
    label: `作品 · ${w.title || '（无标题）'}`,
    value: `work:${w.id}`,
  }))
  const accountOptions = (accounts.data.value ?? [])
    .filter((a) => !q || a.name.toLowerCase().includes(q))
    .slice(0, 30)
    .map((a) => ({ label: `账号 · ${a.name}（${a.status_label}）`, value: `account:${a.id}` }))
  const kept = mentionKeys.value
    .filter((k) => ![...workOptions, ...accountOptions].some((o) => o.value === k))
    .map((k) => ({ label: describe(k), value: k }))
  return [...kept, ...workOptions, ...accountOptions]
})

function describe(key: string): string {
  const m = mentionLabels.value.get(key)
  return m ? `${m.type === 'work' ? '作品' : m.type === 'account' ? '账号' : '平台稿'} · ${m.label}` : key
}

function onMentions(keys: string[]) {
  mentionKeys.value = keys
  for (const key of keys) {
    if (mentionLabels.value.has(key)) continue
    const [type, id] = key.split(':') as [Mention['type'], string]
    const label =
      type === 'work'
        ? (works.data.value?.items.find((w) => w.id === id)?.title ?? '')
        : (accounts.data.value?.find((a) => a.id === id)?.name ?? '')
    mentionLabels.value.set(key, { type, id, label: label || '（无标题）' })
  }
}

const mentionSelect = ref<InstanceType<typeof NSelect> | null>(null)
function onGoalInput(value: string) {
  // Typing 「@」 opens the picker, 「/」 at the start shows the templates.
  if (value.endsWith('@') && value.length > goal.value.length) {
    goal.value = value.slice(0, -1)
    void nextTick(() => mentionSelect.value?.focus())
    return
  }
  goal.value = value
}

// ---------------------------------------------------------------- start

async function start() {
  if (!goal.value.trim() || starting.value) return
  starting.value = true
  try {
    const task = await createTask(workspaceId.value, {
      goal: goal.value.trim(),
      template: template.value,
      mentions: mentionKeys.value.map((k) => mentionLabels.value.get(k)!).filter(Boolean),
      approval: approval.value,
      provider_id: chosen.value?.provider_id ?? null,
      model: chosen.value?.model ?? null,
      timezone: browserTimezone(),
      request_id: randomId(),
    })
    goal.value = ''
    template.value = null
    mentionKeys.value = []
    await queryClient.invalidateQueries({ queryKey: ['agent-tasks', workspaceId.value] })
    await router.push({ name: 'agent-task', params: { workspaceId: workspaceId.value, taskId: task.id } })
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '没有开始，请重试')
  } finally {
    starting.value = false
  }
}

watch(
  () => route.query.new,
  (fresh) => {
    if (fresh) void nextTick(() => goalInput.value?.focus())
  },
  { immediate: true },
)

// ---------------------------------------------------------------- list

const FILTERS: { key: string; label: string; status?: TaskStatus[] }[] = [
  { key: 'all', label: '全部' },
  { key: 'waiting', label: '等你确认', status: ['waiting'] },
  { key: 'active', label: '进行中', status: ['queued', 'running'] },
  { key: 'ended', label: '已结束', status: ['done', 'failed', 'stopped'] },
]
const filterKey = computed({
  get: () => (FILTERS.some((f) => f.key === route.query.status) ? String(route.query.status) : 'all'),
  set: (key: string) => void router.replace({ query: { ...route.query, status: key === 'all' ? undefined : key } }),
})
const everyone = ref(false)
const tasks = useTasks(workspaceId, () => ({
  mine: !everyone.value,
  status: FILTERS.find((f) => f.key === filterKey.value)?.status,
}))
</script>

<template>
  <div class="agent-page">
    <PageHeader title="AI 任务" description="说出要做的事，AI 用 ThingPrism 的功能去完成：查看、写稿、生成平台稿、检查登录、排期发布。发布前会先问你。">
      <template #actions>
        <RouterLink :to="{ name: 'agent-schedules', params: { workspaceId } }">
          <NButton secondary>
            <template #icon><IconCalendarRepeat :size="16" /></template>
            定时任务
          </NButton>
        </RouterLink>
      </template>
    </PageHeader>

    <NAlert v-if="status.data.value && !status.data.value.available" type="warning" :bordered="false" class="block">
      <template v-if="status.data.value.reason === 'not_configured'">
        AI 任务需要先接入模型。
        <template v-if="!isAdmin">请管理员在「设置 → AI 模型」里接入。</template>
      </template>
      <template v-else>{{ status.data.value.message || 'AI 暂不可用' }}</template>
      <RouterLink v-if="isAdmin" :to="{ name: 'settings-models', params: { workspaceId } }">去接入模型</RouterLink>
    </NAlert>

    <div class="layout">
      <div class="main">
        <NCard class="composer" data-testid="agent-composer">
          <div class="templates" aria-label="模板">
            <span class="tp-muted small">/ 模板</span>
            <NTooltip v-for="t in templates.data.value ?? []" :key="t.key" placement="bottom">
              <template #trigger>
                <NTag
                  :type="template === t.key ? 'primary' : 'default'"
                  :bordered="false"
                  round
                  class="template"
                  data-testid="agent-template"
                  @click="useTemplate(t)"
                >
                  {{ t.name }}
                </NTag>
              </template>
              {{ t.description }}
            </NTooltip>
          </div>
          <NInput
            ref="goalInput"
            :value="goal"
            type="textarea"
            :autosize="{ minRows: 3, maxRows: 10 }"
            placeholder="例如：检查明天要发布的账号登录，有问题的列出来。输入 @ 选择作品或账号"
            data-testid="agent-goal"
            @update:value="onGoalInput"
            @keydown.ctrl.enter="start"
            @keydown.meta.enter="start"
          />
          <NSelect
            ref="mentionSelect"
            :value="mentionKeys"
            multiple
            filterable
            remote
            clearable
            :options="mentionOptions"
            :loading="works.isFetching.value"
            placeholder="@ 提到作品或账号（可选）"
            class="mentions"
            data-testid="agent-mentions"
            @search="(q: string) => (workSearch = q)"
            @update:value="onMentions"
          />
          <div class="controls">
            <NRadioGroup v-model:value="approval" size="small" aria-label="确认方式">
              <NTooltip v-for="a in APPROVALS" :key="a.value">
                <template #trigger>
                  <NRadioButton :value="a.value" :data-testid="`agent-approval-${a.value}`">{{ a.label }}</NRadioButton>
                </template>
                {{ a.hint }}
              </NTooltip>
            </NRadioGroup>
            <ModelPicker
              v-if="choices.length > 1"
              :choices="choices"
              :value="chosen ? choiceKey(chosen) : null"
              size="small"
              class="model"
              aria-label="模型"
              @update:value="(v: string) => (picked = v)"
            />
            <span class="spacer" />
            <span class="tp-muted small">Ctrl / ⌘ + Enter</span>
            <NButton
              type="primary"
              :loading="starting"
              :disabled="!goal.trim() || !status.data.value?.available"
              data-testid="agent-start"
              @click="start"
            >
              <template #icon><IconSparkles :size="16" /></template>
              开始
            </NButton>
          </div>
        </NCard>

        <div class="list-head">
          <NRadioGroup v-model:value="filterKey" size="small">
            <NRadioButton v-for="f in FILTERS" :key="f.key" :value="f.key">{{ f.label }}</NRadioButton>
          </NRadioGroup>
          <label v-if="isAdmin" class="everyone tp-muted small">
            <NSwitch v-model:value="everyone" size="small" />
            所有成员的任务
          </label>
        </div>

        <NCard :content-style="{ padding: 0 }">
          <ul v-if="tasks.data.value?.items.length" class="tasks">
            <li v-for="t in tasks.data.value.items" :key="t.id">
              <RouterLink
                :to="{ name: 'agent-task', params: { workspaceId, taskId: t.id } }"
                class="task"
                data-testid="agent-task-row"
                :data-status="t.status"
              >
                <IconPlugConnected v-if="t.source === 'mcp'" :size="18" class="task-icon" />
                <IconRobot v-else :size="18" class="task-icon" />
                <div class="task-main">
                  <strong>{{ t.title }}</strong>
                  <span class="tp-muted small">
                    {{ formatTime(t.created_at) }}
                    <template v-if="everyone"> · {{ t.created_by_name }}</template>
                    <template v-if="t.schedule_name"> · 定时：{{ t.schedule_name }}</template>
                    · {{ t.tool_calls }} 个操作
                    <template v-if="t.error_message"> · {{ t.error_message }}</template>
                  </span>
                </div>
                <NTag :type="STATUS_TONE[t.status]" size="small" :bordered="false" round>
                  {{ t.waiting ? `${t.waiting} 项等你确认` : t.status_label }}
                </NTag>
              </RouterLink>
            </li>
          </ul>
          <div v-else-if="!tasks.isLoading.value && filterKey !== 'all'" class="empty">
            <NEmpty description="没有符合条件的任务" />
          </div>
          <div v-else-if="!tasks.isLoading.value" class="intro" data-testid="agent-intro">
            <h3>还没有 AI 任务</h3>
            <ol class="steps">
              <li v-for="(step, index) in STEPS" :key="step.title">
                <span class="step-icon"><component :is="step.icon" :size="20" stroke="1.7" /></span>
                <div>
                  <strong>{{ index + 1 }}. {{ step.title }}</strong>
                  <p class="tp-muted">{{ step.text }}</p>
                </div>
              </li>
            </ol>
            <h4>从模板开始</h4>
            <div class="template-cards">
              <button
                v-for="t in templates.data.value ?? []"
                :key="t.key"
                type="button"
                class="template-card"
                :class="{ chosen: template === t.key }"
                @click="useTemplate(t)"
              >
                <strong>{{ t.name }}</strong>
                <span class="tp-muted">{{ t.description }}</span>
              </button>
            </div>
          </div>
        </NCard>
      </div>

      <aside class="side" aria-label="AI 任务说明">
        <NCard size="small" title="定时任务" data-testid="agent-side-schedules">
          <template #header-extra>
            <RouterLink :to="{ name: 'agent-schedules', params: { workspaceId } }" class="more">
              管理 <IconArrowRight :size="14" />
            </RouterLink>
          </template>
          <ul v-if="upcoming.length" class="side-list">
            <li v-for="s in upcoming" :key="s.id">
              <strong>{{ s.name }}</strong>
              <span class="tp-muted small">{{ repeatLabel(s) }} · 下次 {{ formatDateTime(s.next_run_at ?? '') }}</span>
            </li>
          </ul>
          <p v-else class="tp-muted small side-text">
            让 AI 每天或每周自动做同一件事，比如早上检查登录和失败的发布，结果会通知你。
          </p>
        </NCard>

        <NCard size="small" title="确认方式">
          <dl class="side-defs">
            <template v-for="a in APPROVALS" :key="a.value">
              <dt>{{ a.label }}</dt>
              <dd class="tp-muted small">{{ a.hint }}。</dd>
            </template>
          </dl>
        </NCard>

        <NCard size="small" title="在其他 AI 客户端里用">
          <p class="tp-muted small side-text">
            Claude、Cursor 等客户端可以通过 MCP 使用 ThingPrism，权限和你一样；它们发起的任务也会出现在这里。
          </p>
          <RouterLink :to="{ name: 'settings-mcp', params: { workspaceId } }" class="more">
            <IconPlugConnected :size="14" /> 设置 MCP 与令牌
          </RouterLink>
        </NCard>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.agent-page {
  container-type: inline-size;
}

.block {
  margin-bottom: 16px;
}

/* The task list and a side column of what else AI 任务 can do; one column when narrow. */
.layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: 16px;
  align-items: start;
}

.main {
  min-width: 0;
}

.side {
  display: grid;
  gap: 16px;
}

@container (max-width: 1000px) {
  .layout {
    grid-template-columns: minmax(0, 1fr);
  }
}

.composer :deep(.n-card__content) {
  display: grid;
  gap: 12px;
}

.templates {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.template {
  cursor: pointer;
}

.controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.model {
  width: 260px;
}

.spacer {
  flex: 1;
}

.small {
  font-size: 12px;
}

.list-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  margin: 24px 0 12px;
}

.everyone {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.tasks {
  list-style: none;
  margin: 0;
  padding: 0;
}

.tasks li + li {
  border-top: 1px solid var(--tp-border);
}

.task {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 20px;
  color: inherit;
  text-decoration: none;
}

.task:hover {
  background: var(--tp-primary-soft);
}

.task-icon {
  flex: none;
  color: var(--tp-primary);
}

.task-main {
  display: grid;
  flex: 1;
  gap: 2px;
  min-width: 0;
}

.task-main strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.empty {
  padding: 32px 0;
}

.intro {
  padding: 24px;
}

.intro h3 {
  margin: 0 0 16px;
  font-size: 16px;
}

.intro h4 {
  margin: 24px 0 12px;
  font-size: 14px;
}

.steps {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 12px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.steps li {
  display: flex;
  gap: 12px;
  padding: 14px;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
}

.steps p {
  margin: 4px 0 0;
  font-size: 13px;
  line-height: 1.6;
}

.step-icon {
  display: inline-grid;
  flex: none;
  place-items: center;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: var(--tp-primary-soft);
  color: var(--tp-primary);
}

.template-cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
}

.template-card {
  display: grid;
  align-content: start;
  gap: 6px;
  padding: 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  color: var(--tp-text);
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: border-color 0.15s;
}

.template-card span {
  font-size: 13px;
  line-height: 1.6;
}

.template-card:hover,
.template-card.chosen {
  border-color: var(--tp-primary);
}

.template-card.chosen {
  background: var(--tp-primary-soft);
}

.template-card:focus-visible {
  outline: 2px solid var(--tp-primary);
  outline-offset: 2px;
}

.more {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--tp-primary);
  font-size: 13px;
  text-decoration: none;
}

.side-list {
  display: grid;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.side-list li {
  display: grid;
  gap: 2px;
}

.side-text {
  margin: 0 0 8px;
  line-height: 1.6;
}

.side-defs {
  display: grid;
  gap: 4px;
  margin: 0;
}

.side-defs dt {
  font-weight: 600;
}

.side-defs dd {
  margin: 0 0 8px;
  line-height: 1.6;
}

/* On a phone the template chips above the box are enough; the cards would only repeat them. */
@container (max-width: 600px) {
  .intro h4,
  .template-cards {
    display: none;
  }
}
</style>
