<script setup lang="ts">
import { IconCalendarRepeat, IconPlayerPlay, IconPlus } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import {
  NAlert,
  NButton,
  NCard,
  NEmpty,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NRadioButton,
  NRadioGroup,
  NSelect,
  NSwitch,
  NTag,
  NTimePicker,
  useDialog,
  useMessage,
} from 'naive-ui'
import { computed, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { useAIStatus } from '@/features/ai/api'
import { ApiError } from '@/shared/api/client'
import { formatDateTime } from '@/shared/lib/format'
import PageHeader from '@/shared/ui/PageHeader.vue'

import {
  APPROVALS,
  browserTimezone,
  deleteSchedule,
  REPEATS,
  repeatLabel,
  runSchedule,
  saveSchedule,
  STATUS_TONE,
  useSchedules,
  useTemplates,
  WEEKDAYS,
  type Schedule,
  type ScheduleIn,
  type TaskStatus,
} from '../api'

/**
 * 定时任务: a goal the agent works on every day, every working day or every week, e.g. a morning
 * check of logins and failed publishes. Each run is an ordinary task; its report can be mailed.
 */
const { workspaceId, isAdmin } = useWorkspace()
const router = useRouter()
const message = useMessage()
const dialog = useDialog()
const queryClient = useQueryClient()
const schedules = useSchedules(workspaceId)
const templates = useTemplates(workspaceId)
const status = useAIStatus(workspaceId)

const STATUS_LABELS: Record<TaskStatus, string> = {
  queued: '排队中',
  running: '进行中',
  waiting: '等你确认',
  done: '已完成',
  failed: '失败',
  stopped: '已停止',
}

const choices = computed(() => status.data.value?.choices ?? [])
const choiceKey = (c: { provider_id: string; model: string }) => `${c.provider_id}|${c.model}`
const modelOptions = computed(() => [
  { label: '工作区默认模型', value: '' },
  ...choices.value.map((c) => ({ label: `${c.provider_name} · ${c.model}`, value: choiceKey(c) })),
])

const blank = (): ScheduleIn => ({
  name: '',
  goal: '',
  template: null,
  mentions: [],
  approval: 'publish',
  provider_id: null,
  model: null,
  repeat: 'daily',
  weekday: 0,
  time: '09:00',
  timezone: browserTimezone(),
  enabled: true,
})
const editing = ref<string | null>(null)
const open = ref(false)
const form = reactive<ScheduleIn>(blank())
const saving = ref(false)
const busy = ref<string | null>(null)

const modelKey = computed({
  get: () => (form.provider_id && form.model ? `${form.provider_id}|${form.model}` : ''),
  set: (value: string) => {
    const [provider, ...model] = value.split('|')
    form.provider_id = value ? provider! : null
    form.model = value ? model.join('|') : null
  },
})
const templateOptions = computed(() => (templates.data.value ?? []).map((t) => ({ label: t.name, value: t.key })))

function pickTemplate(key: string | null) {
  form.template = key
  const t = templates.data.value?.find((x) => x.key === key)
  if (!t) return
  form.goal = t.goal
  form.approval = t.approval
  if (!form.name) form.name = t.name
}

function create() {
  editing.value = null
  Object.assign(form, blank())
  const check = templates.data.value?.find((t) => t.key === 'daily_check')
  if (check) pickTemplate(check.key)
  open.value = true
}

function edit(s: Schedule) {
  editing.value = s.id
  Object.assign(form, {
    name: s.name,
    goal: s.goal,
    template: s.template,
    mentions: s.mentions,
    approval: s.approval,
    provider_id: s.provider_id,
    model: s.model,
    repeat: s.repeat,
    weekday: s.weekday,
    time: s.time,
    timezone: s.timezone,
    enabled: s.enabled,
  } satisfies ScheduleIn)
  open.value = true
}

const refresh = () => queryClient.invalidateQueries({ queryKey: ['agent-schedules', workspaceId.value] })

async function save() {
  if (!form.name.trim() || !form.goal.trim()) {
    message.warning('名称和要做的事都要填写')
    return
  }
  saving.value = true
  try {
    await saveSchedule(workspaceId.value, { ...form, name: form.name.trim(), goal: form.goal.trim() }, editing.value ?? undefined)
    open.value = false
    message.success(editing.value ? '已保存' : '已创建，到时间会自动开始')
    await refresh()
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '保存失败')
  } finally {
    saving.value = false
  }
}

async function toggle(s: Schedule, enabled: boolean) {
  busy.value = `toggle:${s.id}`
  try {
    await saveSchedule(workspaceId.value, { ...s, enabled }, s.id)
    await refresh()
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '保存失败')
  } finally {
    busy.value = null
  }
}

async function runNow(s: Schedule) {
  busy.value = `run:${s.id}`
  try {
    const task = await runSchedule(workspaceId.value, s.id)
    await refresh()
    await router.push({ name: 'agent-task', params: { workspaceId: workspaceId.value, taskId: task.id } })
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '没有开始，请重试')
  } finally {
    busy.value = null
  }
}

function remove(s: Schedule) {
  dialog.warning({
    title: `删除「${s.name}」？`,
    content: '之后不再自动运行。已经运行过的任务记录会保留。',
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await deleteSchedule(workspaceId.value, s.id)
        await refresh()
      } catch (error) {
        message.error(error instanceof ApiError ? error.message : '删除失败')
      }
    },
  })
}
</script>

<template>
  <div>
    <PageHeader title="定时任务" :trail="['AI 任务']" description="让 AI 每天、每个工作日或每周做同一件事，比如早上检查登录和失败的发布。每次运行都是一个普通的 AI 任务。">
      <template #actions>
        <NButton type="primary" data-testid="schedule-new" @click="create">
          <template #icon><IconPlus :size="16" /></template>
          新建定时任务
        </NButton>
      </template>
    </PageHeader>

    <NAlert type="info" :bordered="false" class="block">
      定时任务以创建人的身份运行。需要确认的操作（例如发布）会停下来等创建人确认；结果会通知创建人（站内一定收到，实时提醒和邮件按「设置 → 通知」）。
    </NAlert>

    <NCard :content-style="{ padding: 0 }">
      <ul v-if="schedules.data.value?.length" class="schedules">
        <li v-for="s in schedules.data.value" :key="s.id" data-testid="schedule-row" :data-enabled="s.enabled">
          <IconCalendarRepeat :size="20" class="icon" :class="{ off: !s.enabled }" />
          <div class="main">
            <strong>{{ s.name }}</strong>
            <span class="tp-muted small">
              {{ repeatLabel(s) }}（{{ s.timezone }}）
              <template v-if="s.enabled && s.next_run_at"> · 下次 {{ formatDateTime(s.next_run_at) }}</template>
              <template v-if="isAdmin"> · {{ s.created_by_name }}</template>
            </span>
            <span class="goal tp-muted small">{{ s.goal }}</span>
          </div>
          <RouterLink
            v-if="s.last_task_id && s.last_task_status"
            :to="{ name: 'agent-task', params: { workspaceId, taskId: s.last_task_id } }"
            class="last"
          >
            <NTag :type="STATUS_TONE[s.last_task_status]" size="small" :bordered="false" round>
              上次：{{ STATUS_LABELS[s.last_task_status] }}
            </NTag>
          </RouterLink>
          <div class="actions">
            <NSwitch
              :value="s.enabled"
              :loading="busy === `toggle:${s.id}`"
              size="small"
              aria-label="启用"
              @update:value="(v: boolean) => toggle(s, v)"
            />
            <NButton size="small" secondary :loading="busy === `run:${s.id}`" data-testid="schedule-run" @click="runNow(s)">
              <template #icon><IconPlayerPlay :size="14" /></template>
              立即运行
            </NButton>
            <NButton size="small" quaternary @click="edit(s)">编辑</NButton>
            <NButton size="small" quaternary type="error" @click="remove(s)">删除</NButton>
          </div>
        </li>
      </ul>
      <NEmpty v-else-if="!schedules.isLoading.value" description="还没有定时任务" class="empty">
        <template #extra>
          <NButton size="small" @click="create">从「每日巡检」开始</NButton>
        </template>
      </NEmpty>
    </NCard>

    <NModal
      v-model:show="open"
      preset="card"
      :title="editing ? '编辑定时任务' : '新建定时任务'"
      style="width: min(640px, 94vw)"
      data-testid="schedule-form"
    >
      <NForm label-placement="top" @submit.prevent="save">
        <NFormItem label="从模板开始">
          <NSelect :value="form.template" :options="templateOptions" clearable placeholder="（可选）" @update:value="pickTemplate" />
        </NFormItem>
        <NFormItem label="名称" required>
          <NInput v-model:value="form.name" maxlength="80" placeholder="例如：每日巡检" data-testid="schedule-name" />
        </NFormItem>
        <NFormItem label="要做的事" required>
          <NInput
            v-model:value="form.goal"
            type="textarea"
            :autosize="{ minRows: 4, maxRows: 10 }"
            maxlength="4000"
            data-testid="schedule-goal"
          />
        </NFormItem>
        <div class="row">
          <NFormItem label="重复">
            <NRadioGroup v-model:value="form.repeat">
              <NRadioButton v-for="r in REPEATS" :key="r.value" :value="r.value">{{ r.label }}</NRadioButton>
            </NRadioGroup>
          </NFormItem>
          <NFormItem v-if="form.repeat === 'weekly'" label="星期">
            <NSelect v-model:value="form.weekday" :options="WEEKDAYS.map((label, value) => ({ label, value }))" class="weekday" />
          </NFormItem>
          <NFormItem label="时间">
            <NTimePicker
              :formatted-value="form.time"
              value-format="HH:mm"
              format="HH:mm"
              :minutes="5"
              :actions="null"
              class="time"
              @update:formatted-value="(v: string | null) => (form.time = v ?? '09:00')"
            />
          </NFormItem>
        </div>
        <NFormItem label="确认方式">
          <NRadioGroup v-model:value="form.approval">
            <NRadioButton v-for="a in APPROVALS" :key="a.value" :value="a.value">{{ a.label }}</NRadioButton>
          </NRadioGroup>
        </NFormItem>
        <NFormItem v-if="choices.length > 1" label="模型">
          <NSelect v-model:value="modelKey" :options="modelOptions" />
        </NFormItem>
        <div class="footer">
          <span class="tp-muted small">时区：{{ form.timezone }}</span>
          <NButton @click="open = false">取消</NButton>
          <NButton type="primary" attr-type="submit" :loading="saving" data-testid="schedule-save">保存</NButton>
        </div>
      </NForm>
    </NModal>
  </div>
</template>

<style scoped>
.block {
  margin-bottom: 16px;
}

.schedules {
  list-style: none;
  margin: 0;
  padding: 0;
}

.schedules li {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 20px;
}

.schedules li + li {
  border-top: 1px solid var(--tp-border);
}

.icon {
  flex: none;
  color: var(--tp-primary);
}

.icon.off {
  color: var(--tp-text-muted);
}

.main {
  display: grid;
  flex: 1;
  gap: 2px;
  min-width: 0;
}

.goal {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.small {
  font-size: 12px;
}

.actions {
  display: flex;
  flex: none;
  align-items: center;
  gap: 6px;
}

.row {
  display: flex;
  flex-wrap: wrap;
  gap: 0 24px;
}

.weekday {
  width: 110px;
}

.time {
  width: 120px;
}

.footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}

.footer .tp-muted {
  margin-right: auto;
}

.empty {
  padding: 32px 0;
}
</style>
