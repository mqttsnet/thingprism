<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { IconBooks, IconCpu, IconPlus, IconSend, IconSparkles, IconTrash, IconX } from '@tabler/icons-vue'
import { NAlert, NButton, NInput, NPopconfirm, NSelect, NSpin, NTag, NTooltip, useMessage } from 'naive-ui'
import { computed, nextTick, ref, watch } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import SourcePicker, { type PickedSource } from '@/features/research/components/SourcePicker.vue'
import { ApiError } from '@/shared/api/client'
import { formatTime } from '@/shared/lib/format'
import { randomId } from '@/shared/lib/ids'
import { renderLight } from '@/shared/lib/markdown'

import {
  acceptSuggestion,
  cancelMessage,
  createConversation,
  deleteConversation,
  discardSuggestion,
  retryMessage,
  revertSuggestion,
  sendMessage,
  TASK_LABELS,
  useAIStatus,
  useConversation,
  useConversations,
  type Conversation,
  type Message,
  type SendResult,
  type Suggestion,
  type Task,
} from '../api'
import type { AssistantBridge, Located } from '../bridge'
import CompareDialog from './CompareDialog.vue'
import SuggestionCard from './SuggestionCard.vue'

/**
 * The assistant: a conversation with the model about a work (with ``bridge``, inside the editor)
 * or on its own. Replies are generated on the server; this panel polls while one is running.
 */
const props = defineProps<{
  workspaceId: string
  workId?: string | null
  bridge?: AssistantBridge
  /** Beside an editor: show a button that puts the panel away (it may cover the page on narrow screens). */
  closable?: boolean
}>()
const emit = defineEmits<{ close: [] }>()

const message = useMessage()
const queryClient = useQueryClient()
const { workspace } = useWorkspace()
const isAdmin = computed(() => ['owner', 'admin'].includes(workspace.value?.role ?? ''))

const status = useAIStatus(() => props.workspaceId)
const available = computed(() => status.data.value?.available ?? false)

// The model to answer with: the workspace default unless the member picked another one. The choice
// is remembered per workspace in this browser.
const MODEL_KEY = computed(() => `thingprism.ai.model.${props.workspaceId}`)
const choices = computed(() => status.data.value?.choices ?? [])
const choiceKey = (c: { provider_id: string; model: string }) => `${c.provider_id}|${c.model}`
const picked = ref<string | null>(globalThis.localStorage?.getItem(MODEL_KEY.value) ?? null)
const chosen = computed(
  () => choices.value.find((c) => choiceKey(c) === picked.value) ?? choices.value.find((c) => c.is_default) ?? null,
)
const modelOptions = computed(() =>
  choices.value.map((c) => ({
    label: `${c.model}${c.is_default ? '（默认）' : ''}`,
    value: choiceKey(c),
    provider: c.provider_name,
  })),
)
const groupedModelOptions = computed(() => {
  const groups = new Map<string, { label: string; value: string }[]>()
  for (const option of modelOptions.value) {
    groups.set(option.provider, [...(groups.get(option.provider) ?? []), { label: option.label, value: option.value }])
  }
  return groups.size > 1
    ? [...groups].map(([label, children]) => ({ type: 'group' as const, label, key: label, children }))
    : modelOptions.value
})

function pickModel(key: string) {
  picked.value = key
  globalThis.localStorage?.setItem(MODEL_KEY.value, key)
}

const chosenModel = computed(() => (chosen.value ? { provider_id: chosen.value.provider_id, model: chosen.value.model } : null))
const conversations = useConversations(
  () => props.workspaceId,
  () => props.workId ?? null,
)
const conversationId = ref<string | null>(null)
const startedFresh = ref(false)
const conversation = useConversation(() => props.workspaceId, conversationId)
const messages = computed(() => conversation.data.value?.messages ?? [])
const running = computed(() => conversation.data.value?.running ?? false)

const input = ref('')
const sources = ref<PickedSource[]>([])
const pickerOpen = ref(false)
const sending = ref(false)
const busySuggestion = ref<string | null>(null)
const comparing = ref<{ suggestion: Suggestion; current: Located | null } | null>(null)
const scroller = ref<HTMLElement>()

// Open the latest conversation (about this work) unless the user started a new one.
watch(
  () => conversations.data.value,
  (list) => {
    if (!conversationId.value && !startedFresh.value && list?.length) conversationId.value = list[0]!.id
  },
  { immediate: true },
)

const conversationOptions = computed(() => {
  const list: { title: string; updated_at: string; id: string }[] = [...(conversations.data.value ?? [])]
  // A conversation just created is shown before the list has been fetched again.
  const current = conversation.data.value
  if (current && !list.some((c) => c.id === current.id)) list.unshift(current)
  return list.map((c) => ({ label: `${c.title || '新对话'} · ${formatTime(c.updated_at)}`, value: c.id }))
})

const selection = computed(() => props.bridge?.selection.value ?? null)
/** Set when the open document is a platform version: the assistant works on the whole post. */
const platformName = computed(() => props.bridge?.platformName?.() ?? null)
const selectionLength = computed(() => selection.value?.text.replace(/\s/g, '').length ?? 0)

function key(conversationIdValue: string) {
  return ['ai-conversation', props.workspaceId, conversationIdValue]
}

function newConversation() {
  conversationId.value = null
  startedFresh.value = true
}

defineExpose({ newConversation, run: send })

async function removeConversation() {
  if (!conversationId.value) return
  try {
    await deleteConversation(props.workspaceId, conversationId.value)
    newConversation()
    await queryClient.invalidateQueries({ queryKey: ['ai-conversations', props.workspaceId] })
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '删除失败，请稍后重试')
  }
}

async function ensureConversation(): Promise<string> {
  if (conversationId.value) return conversationId.value
  const created = await createConversation(props.workspaceId, props.workId ?? null)
  queryClient.setQueryData(key(created.id), created)
  conversationId.value = created.id
  return created.id
}

/** Network failures are retried with the same request ID, so the server answers only once. */
async function withRetry(call: () => Promise<SendResult>): Promise<SendResult> {
  for (let attempt = 0; ; attempt++) {
    try {
      return await call()
    } catch (error) {
      if (error instanceof ApiError || attempt >= 2) throw error
      await new Promise((resolve) => setTimeout(resolve, 600 * (attempt + 1)))
    }
  }
}

function appendResult(id: string, result: SendResult) {
  queryClient.setQueryData<Conversation>(key(id), (old) =>
    old
      ? {
          ...old,
          running: true,
          messages: [...old.messages.filter((m) => m.id !== result.message.id && m.id !== result.reply.id), result.message, result.reply],
        }
      : old,
  )
  void queryClient.invalidateQueries({ queryKey: key(id) })
  void queryClient.invalidateQueries({ queryKey: ['ai-conversations', props.workspaceId] })
}

const EDIT_TASKS: Task[] = ['polish', 'shorten', 'rewrite']

async function send(task: Task) {
  if (!available.value) {
    message.warning(status.data.value?.message ?? 'AI 暂不可用')
    return
  }
  const text = input.value.trim()
  if (task === 'chat' && !text) return
  const picked = EDIT_TASKS.includes(task) ? selection.value : null
  if (EDIT_TASKS.includes(task) && !picked) {
    message.warning('请先在正文中选中要处理的文字')
    return
  }
  sending.value = true
  try {
    let draftVersion: number | null = null
    if (props.bridge) {
      draftVersion = await props.bridge.prepare()
      if (draftVersion === null) {
        message.error('草稿还没有保存成功，请稍后再试')
        return
      }
    }
    const id = await ensureConversation()
    const requestId = randomId()
    const result = await withRetry(() =>
      sendMessage(props.workspaceId, id, {
        request_id: requestId,
        task,
        text,
        document_id: props.bridge?.documentId ?? null,
        draft_version: draftVersion,
        selection: picked,
        source_ids: sources.value.map((s) => s.id),
        ...(chosenModel.value ?? {}),
      }),
    )
    if (picked) props.bridge?.track(result.message.id, picked)
    appendResult(id, result)
    input.value = ''
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '发送失败，请检查网络后重试')
  } finally {
    sending.value = false
  }
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    void send('chat')
  }
}

async function stop(reply: Message) {
  try {
    await cancelMessage(props.workspaceId, reply.id)
  } finally {
    void conversation.refetch()
  }
}

async function retry(reply: Message) {
  if (!available.value) {
    message.warning(status.data.value?.message ?? 'AI 暂不可用')
    return
  }
  const requestId = randomId()
  try {
    const result = await withRetry(() => retryMessage(props.workspaceId, reply.id, requestId, chosenModel.value))
    appendResult(reply.conversation_id, result)
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '重试失败，请检查网络')
  }
}

/** Only the newest reply to a question offers a retry. */
function isLatestReply(reply: Message): boolean {
  const replies = messages.value.filter((m) => m.reply_to_id === reply.reply_to_id)
  return replies[replies.length - 1]?.id === reply.id
}

function questionOf(reply: Message): Message | undefined {
  return messages.value.find((m) => m.id === reply.reply_to_id)
}

async function accept(reply: Message, suggestion: Suggestion) {
  const bridge = props.bridge
  if (!bridge) return
  if (suggestion.kind === 'replace') {
    const at = bridge.locate(suggestion, reply.reply_to_id ?? '')
    if (!at || at.text !== suggestion.original) {
      comparing.value = { suggestion, current: at }
      return
    }
    await apply(suggestion, at)
  } else {
    await apply(suggestion, null)
  }
}

async function apply(suggestion: Suggestion, at: Located | null) {
  const bridge = props.bridge
  if (!bridge) return
  busySuggestion.value = suggestion.id
  try {
    const result = await bridge.apply(suggestion, at)
    if (typeof result === 'string') {
      message.error(result)
      return
    }
    try {
      await acceptSuggestion(props.workspaceId, suggestion.id, result.before, result.after)
      message.success('已采纳，并记为新的修订')
      // The work now carries the 含 AI 生成内容 label.
      if (props.workId) void queryClient.invalidateQueries({ queryKey: ['work', props.workspaceId, props.workId] })
    } catch (error) {
      message.warning(
        `正文已修改并保存，但采纳记录没有写入：${error instanceof ApiError ? error.message : '网络中断'}`,
      )
    }
  } finally {
    busySuggestion.value = null
    void conversation.refetch()
  }
}

async function replaceFromCompare() {
  const current = comparing.value
  comparing.value = null
  if (current?.current) await apply(current.suggestion, current.current)
}

async function discard(suggestion: Suggestion) {
  busySuggestion.value = suggestion.id
  try {
    await discardSuggestion(props.workspaceId, suggestion.id)
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '操作失败，请稍后重试')
  } finally {
    busySuggestion.value = null
    void conversation.refetch()
  }
}

async function revert(suggestion: Suggestion) {
  const bridge = props.bridge
  if (!bridge) return
  busySuggestion.value = suggestion.id
  try {
    const version = await bridge.prepare()
    if (version === null) {
      message.error('草稿还没有保存成功，请稍后再试')
      return
    }
    const result = await revertSuggestion(props.workspaceId, suggestion.id, version)
    if (result.result.draft) bridge.replace(result.result.draft)
    message.success('已撤销采纳，正文恢复为采纳前的内容（记为新的修订）')
  } catch (error) {
    if (error instanceof ApiError && error.code === 'draft_conflict') {
      message.error('草稿刚在别处被修改过，请稍后再试')
    } else {
      message.error(error instanceof ApiError ? error.message : '撤销失败，请检查网络')
    }
  } finally {
    busySuggestion.value = null
    void conversation.refetch()
  }
}

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    message.success('已复制')
  } catch {
    message.error('浏览器不允许复制，请手动选择文字')
  }
}

function citedHref(source: { id: string; url?: string | null }) {
  return source.url ?? undefined
}

// Keep the newest message in view while replies stream in.
watch(
  () => [messages.value.length, messages.value.at(-1)?.content.length],
  async () => {
    await nextTick()
    scroller.value?.scrollTo({ top: scroller.value.scrollHeight })
  },
)
</script>

<template>
  <div class="assistant" data-testid="assistant">
    <header class="head">
      <IconSparkles :size="18" stroke="1.7" class="spark" />
      <NSelect
        :value="conversationId"
        size="small"
        class="picker"
        :options="conversationOptions"
        placeholder="新对话"
        aria-label="对话"
        @update:value="(id: string) => (conversationId = id)"
      />
      <NTooltip>
        <template #trigger>
          <NButton size="small" quaternary aria-label="新对话" @click="newConversation">
            <template #icon><IconPlus :size="16" /></template>
          </NButton>
        </template>
        新对话
      </NTooltip>
      <NPopconfirm v-if="conversationId" @positive-click="removeConversation">
        <template #trigger>
          <NButton size="small" quaternary aria-label="删除对话">
            <template #icon><IconTrash :size="16" /></template>
          </NButton>
        </template>
        删除这个对话？对话里的建议也会一起删除，已采纳的修改不受影响。
      </NPopconfirm>
      <NTooltip v-if="closable">
        <template #trigger>
          <NButton size="small" quaternary aria-label="收起 AI 助手" @click="emit('close')">
            <template #icon><IconX :size="16" /></template>
          </NButton>
        </template>
        收起
      </NTooltip>
    </header>

    <NAlert v-if="status.data.value && !available" type="info" :bordered="false" class="notice" data-testid="ai-unavailable">
      {{ status.data.value.message }}
      <RouterLink v-if="isAdmin" :to="{ name: 'settings-models', params: { workspaceId } }">前往设置</RouterLink>
    </NAlert>

    <div ref="scroller" class="messages">
      <div v-if="!messages.length" class="empty tp-muted">
        <template v-if="bridge && platformName">
          <p>这是{{ platformName }}平台稿。可以：</p>
          <ul>
            <li>点「按{{ platformName }}改写」，按平台的字数、语气和话题规则改写标题、正文和话题，确认后再替换；</li>
            <li>写下要求后再点，例如「语气活泼一点，突出价格」；</li>
            <li>直接提问，或点「资料」附上网页、文件或笔记。</li>
          </ul>
        </template>
        <template v-else-if="bridge">
          <p>可以问关于这篇作品的问题，或者：</p>
          <ul>
            <li>写下要求后点「提纲」「初稿」，生成的内容确认后再插入正文；</li>
            <li>在正文中选中一段文字，点「润色」「缩写」或「改写」；</li>
            <li>点「资料」附上网页、文件或笔记，回答会标注出处。</li>
          </ul>
        </template>
        <p v-else>输入问题开始对话。点「资料」可以附上网页、文件或笔记，回答会标注出处。</p>
      </div>
      <template v-for="item in messages" :key="item.id">
        <div v-if="item.role === 'user'" class="bubble user" data-testid="user-message">
          <NTag v-if="item.task !== 'chat'" size="small" :bordered="false" type="info">{{ TASK_LABELS[item.task] }}</NTag>
          <span class="text">{{ item.content }}</span>
          <blockquote v-if="item.context.selection" class="quote">{{ item.context.selection.text }}</blockquote>
        </div>
        <div v-else class="bubble reply" :class="item.status" data-testid="assistant-message" :data-status="item.status">
          <div v-if="item.status === 'running' && !item.content" class="thinking tp-muted">
            <NSpin :size="14" /> 正在生成…
          </div>
          <!-- eslint-disable-next-line vue/no-v-html -- renderLight escapes the text first -->
          <div v-if="item.content" class="content" v-html="renderLight(item.content)" />
          <div v-if="item.status === 'failed' || item.status === 'cancelled'" class="error" role="alert">
            {{ item.error_message }}
          </div>
          <ol v-if="item.context.sources?.length" class="cited">
            <li v-for="source in item.context.sources" :key="source.n">
              [{{ source.n }}]
              <a v-if="citedHref(source)" :href="citedHref(source)" target="_blank" rel="noopener noreferrer">{{ source.title }}</a>
              <span v-else>{{ source.title }}</span>
            </li>
          </ol>
          <SuggestionCard
            v-if="item.suggestion"
            :suggestion="item.suggestion"
            :busy="busySuggestion === item.suggestion.id"
            :can-apply="!!bridge"
            @accept="accept(item, item.suggestion!)"
            @discard="discard(item.suggestion!)"
            @revert="revert(item.suggestion!)"
            @copy="copy(item.suggestion!.replacement)"
          />
          <div class="meta tp-muted">
            <span v-if="item.model">{{ item.provider_name }} · {{ item.model }}</span>
            <NButton v-if="item.status === 'running'" size="tiny" secondary @click="stop(item)">停止</NButton>
            <NButton
              v-if="(item.status === 'failed' || item.status === 'cancelled') && isLatestReply(item)"
              size="tiny"
              secondary
              :disabled="running"
              @click="retry(item)"
            >
              重试
            </NButton>
            <NButton v-if="item.status === 'done' && !item.suggestion && item.content" size="tiny" quaternary @click="copy(item.content)">
              复制
            </NButton>
            <span v-if="questionOf(item)?.task !== 'chat' && item.status === 'done' && !item.suggestion">（未生成修改建议）</span>
          </div>
        </div>
      </template>
    </div>

    <footer class="composer">
      <div v-if="bridge && platformName" class="actions">
        <NButton size="small" type="primary" secondary :disabled="sending || running || !available" @click="send('adapt')">
          按{{ platformName }}改写
        </NButton>
        <span class="tp-muted selection-hint" data-testid="selection-hint">改写建议确认后才会替换平台稿</span>
      </div>
      <div v-else-if="bridge" class="actions">
        <NButton size="small" secondary :disabled="sending || running || !available" @click="send('outline')">提纲</NButton>
        <NButton size="small" secondary :disabled="sending || running || !available" @click="send('draft')">初稿</NButton>
        <span class="divider" />
        <NButton size="small" secondary :disabled="!selection || sending || running || !available" @click="send('polish')">润色</NButton>
        <NButton size="small" secondary :disabled="!selection || sending || running || !available" @click="send('shorten')">缩写</NButton>
        <NButton size="small" secondary :disabled="!selection || sending || running || !available" @click="send('rewrite')">改写</NButton>
        <span class="tp-muted selection-hint" data-testid="selection-hint">
          {{ selection ? `已选中 ${selectionLength} 字` : '选中正文后可润色、缩写、改写' }}
        </span>
      </div>
      <div class="sources">
        <NButton size="tiny" secondary @click="pickerOpen = true">
          <template #icon><IconBooks :size="14" /></template>
          资料{{ sources.length ? `（${sources.length}）` : '' }}
        </NButton>
        <NTag v-for="source in sources" :key="source.id" size="small" closable @close="sources = sources.filter((s) => s.id !== source.id)">
          {{ source.title }}
        </NTag>
        <NSelect
          v-if="choices.length > 1"
          class="model-picker"
          size="tiny"
          :value="chosen ? choiceKey(chosen) : null"
          :options="groupedModelOptions"
          :consistent-menu-width="false"
          aria-label="回答使用的模型"
          @update:value="pickModel"
        >
          <template #arrow><IconCpu :size="14" /></template>
        </NSelect>
        <span v-else-if="chosen" class="tp-muted model-name"><IconCpu :size="14" /> {{ chosen.model }}</span>
      </div>
      <div class="input-row">
        <NInput
          v-model:value="input"
          type="textarea"
          :autosize="{ minRows: 2, maxRows: 6 }"
          maxlength="4000"
          :placeholder="bridge ? '提问，或写下提纲、初稿、改写的要求（Enter 发送，Shift+Enter 换行）' : '输入问题（Enter 发送，Shift+Enter 换行）'"
          :input-props="{ 'aria-label': '给 AI 的消息' }"
          @keydown="onKeydown"
        />
        <NButton
          type="primary"
          :loading="sending"
          :disabled="!input.trim() || running || !available"
          aria-label="发送"
          @click="send('chat')"
        >
          <template #icon><IconSend :size="16" /></template>
        </NButton>
      </div>
      <p v-if="running" class="tp-muted running-hint">正在生成回复{{ bridge ? '，可以继续编辑正文' : '' }}。</p>
    </footer>

    <SourcePicker v-model:show="pickerOpen" :workspace-id="workspaceId" :selected="sources" @pick="(picked) => (sources = picked)" />
    <CompareDialog
      :suggestion="comparing?.suggestion ?? null"
      :current="comparing?.current ?? null"
      @close="comparing = null"
      @copy="comparing && copy(comparing.suggestion.replacement)"
      @replace="replaceFromCompare"
    />
  </div>
</template>

<style scoped>
.model-picker {
  width: auto;
  min-width: 150px;
  max-width: 240px;
  margin-left: auto;
}

.model-name {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-left: auto;
  font-size: 12px;
}

.assistant {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.head {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--tp-border);
}

.spark {
  color: var(--tp-primary);
  flex: none;
}

.picker {
  flex: 1;
  min-width: 0;
}

.notice {
  margin: 10px 12px 0;
}

.messages {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 12px;
}

.empty {
  font-size: 13px;
  line-height: 1.7;
}

.empty ul {
  padding-left: 18px;
}

.bubble {
  margin-bottom: 12px;
  font-size: 14px;
  line-height: 1.7;
  word-break: break-word;
}

.bubble.user {
  margin-left: 24px;
  padding: 8px 12px;
  border-radius: var(--tp-radius);
  background: var(--tp-primary-soft);
}

.bubble.user .text {
  margin-left: 4px;
  white-space: pre-wrap;
}

.quote {
  margin: 6px 0 0;
  padding: 2px 8px;
  border-left: 3px solid var(--tp-border);
  color: var(--tp-text-muted);
  font-size: 13px;
  max-height: 96px;
  overflow: hidden;
  white-space: pre-wrap;
}

.bubble.reply {
  margin-right: 8px;
}

.content :deep(p),
.content :deep(ul),
.content :deep(ol),
.content :deep(blockquote) {
  margin: 0 0 6px;
}

.content :deep(h4) {
  margin: 8px 0 4px;
  font-size: 14px;
}

.content :deep(ul),
.content :deep(ol) {
  padding-left: 20px;
}

.content :deep(blockquote) {
  padding-left: 8px;
  border-left: 3px solid var(--tp-border);
  color: var(--tp-text-muted);
}

.content :deep(.cite) {
  color: var(--tp-secondary);
}

.thinking {
  display: flex;
  align-items: center;
  gap: 6px;
}

.error {
  margin-top: 4px;
  color: var(--tp-warning);
  font-size: 13px;
}

.cited {
  margin: 6px 0 0;
  padding: 0;
  list-style: none;
  font-size: 12px;
  color: var(--tp-text-muted);
}

.cited a {
  color: var(--tp-secondary);
}

.meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
  font-size: 12px;
}

.composer {
  padding: 10px 12px 12px;
  border-top: 1px solid var(--tp-border);
}

.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-bottom: 8px;
}

.divider {
  width: 1px;
  height: 18px;
  background: var(--tp-border);
}

.selection-hint {
  font-size: 12px;
}

.sources {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-bottom: 8px;
}

.input-row {
  display: flex;
  align-items: flex-end;
  gap: 8px;
}

.running-hint {
  margin: 6px 0 0;
  font-size: 12px;
}
</style>
