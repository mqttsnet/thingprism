<script setup lang="ts">
import { IconCopy, IconExternalLink } from '@tabler/icons-vue'
import {
  NAlert,
  NButton,
  NDatePicker,
  NDrawer,
  NDrawerContent,
  NInput,
  NModal,
  NSpin,
  NTag,
  NTimeline,
  NTimelineItem,
  useDialog,
  useMessage,
} from 'naive-ui'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useWorkspace } from '@/app/useWorkspace'
import BrowserViewer from '@/features/accounts/components/BrowserViewer.vue'
import JobMetricsPanel from '@/features/insights/components/JobMetricsPanel.vue'
import { assetUrl } from '@/features/media/api'
import { platformById, usePlatforms } from '@/features/variants/api'
import PlatformBadge from '@/features/variants/components/PlatformBadge.vue'
import { errorText } from '@/shared/api/client'
import { formatDateTime } from '@/shared/lib/format'
import { copyText } from '@/shared/lib/clipboard'

import { cancelJob, confirmJob, finishByHand, rescheduleJob, retryJob, STATUS_TONE, useJob, useRefreshJobs } from '../api'
import PlatformPauses from './PlatformPauses.vue'

/**
 * One publish job: what is being sent (the frozen snapshot), each attempt, and the next step.
 * A job that may have reached the platform is never retried without the member saying they
 * checked (R4).
 */
const props = defineProps<{ jobId: string | null }>()
const emit = defineEmits<{ close: [] }>()
const { workspaceId, can } = useWorkspace()
const { t } = useI18n()
const message = useMessage()
const dialog = useDialog()
const refresh = useRefreshJobs()
const platforms = usePlatforms(workspaceId)
const detail = useJob(workspaceId, () => props.jobId)
const job = computed(() => detail.data.value)
const platform = computed(() => platformById(platforms.data.value, job.value?.platform))
const acting = ref(false)
const viewer = ref<string | null>(null)
const confirming = ref(false)
const url = ref('')
const rescheduling = ref(false)
const when = ref<number | null>(null)

const OUTCOMES: Record<string, string> = {
  succeeded: '成功',
  failed: '失败',
  needs_attention: '需要人工',
  challenge: '平台验证',
  logged_out: '登录失效',
  interrupted: '中断',
  blocked: '代理出口变化，已停止',
}

function outcomeText(outcome: string, step: string | null) {
  if (outcome === 'page_changed') return step ? t('publishing.reason.page_changed', { step }) : t('publishing.outcome.page_changed')
  return OUTCOMES[outcome] ?? outcome
}

const canAct = computed(() => !!job.value?.can_act && can('operator'))
const manual = computed(() => job.value?.status === 'awaiting_confirmation' && job.value.phase === 'manual')
/** A semi-automatic post filled in on the platform, waiting for the member to publish it. */
const ready = computed(() => manual.value && job.value?.mode === 'semi')
const unsure = computed(() => job.value?.status === 'awaiting_confirmation' && job.value.phase !== 'manual')

async function act(task: () => Promise<unknown>, done: string) {
  acting.value = true
  try {
    await task()
    message.success(done)
  } catch (error) {
    message.error(errorText(error, '操作失败，请稍后重试'))
  } finally {
    acting.value = false
    await refresh()
  }
}

function cancel() {
  if (!job.value) return
  const j = job.value
  void act(() => cancelJob(workspaceId.value, j.id), '已取消')
}

function retry() {
  if (!job.value) return
  const j = job.value
  if (!j.needs_review) return void act(() => retryJob(workspaceId.value, j.id), '已重新排队')
  dialog.warning({
    title: '确认平台上没有这条内容？',
    content: `第 ${j.attempts} 次尝试可能已经提交到了平台。请先到平台的作品管理里看一眼：没有这条内容再重试，否则会重复发布。`,
    positiveText: '我看过了，没有发出去，重试',
    negativeText: '先去看看',
    onPositiveClick: () => act(() => retryJob(workspaceId.value, j.id, j.attempts), '已重新排队'),
  })
}

/** Fill a semi-automatic post in again, e.g. after its page was closed. */
function refill() {
  if (!job.value) return
  const j = job.value
  dialog.info({
    title: '重新填写这条？',
    content: '执行节点会重新打开发布页再填一次，填好后同样停在发布前。如果你已经在平台上点过发布，请改点「已在平台发布」，不然会发两次。',
    positiveText: '还没发，重新填写',
    negativeText: '取消',
    onPositiveClick: () => act(() => retryJob(workspaceId.value, j.id, j.attempts), '已重新安排填写'),
  })
}

function confirmPublished() {
  if (!job.value) return
  const j = job.value
  confirming.value = false
  void act(() => confirmJob(workspaceId.value, j.id, true, j.attempts, url.value), '已记为发布成功')
}

function confirmNotPublished() {
  if (!job.value) return
  const j = job.value
  void act(() => confirmJob(workspaceId.value, j.id, false, j.attempts), '已记为未发布，可以重试')
}

async function finish() {
  if (!job.value) return
  try {
    const session = await finishByHand(workspaceId.value, job.value.id)
    viewer.value = session.id
  } catch (error) {
    message.error(errorText(error, '浏览器没有打开'))
  }
}

function openReschedule() {
  when.value = job.value?.scheduled_at ? new Date(job.value.scheduled_at).getTime() : Date.now() + 3600_000
  rescheduling.value = true
}

function reschedule(now: boolean) {
  if (!job.value) return
  const j = job.value
  rescheduling.value = false
  const at = now || !when.value ? null : new Date(when.value).toISOString()
  void act(() => rescheduleJob(workspaceId.value, j.id, at), now ? '已改为立即发布' : '已改时间')
}

async function copy(text: string) {
  if (await copyText(text)) message.success('已复制，可以粘贴到平台')
  else message.error('复制失败，请手动选中文字复制')
}
</script>

<template>
  <NDrawer :show="!!jobId" :width="520" placement="right" @update:show="!$event && emit('close')">
    <NDrawerContent closable :title="job?.title || '发布任务'" :native-scrollbar="false">
      <NSpin :show="detail.isPending.value">
        <template v-if="job">
          <div class="head">
            <NTag :type="STATUS_TONE[job.status]" round data-testid="job-status">{{ job.status_label }}</NTag>
            <PlatformBadge :short="platform?.short ?? '?'" :name="`${platform?.name ?? job.platform} · ${job.account_name}`" size="small" />
          </div>
          <p class="tp-muted when">
            <template v-if="job.status === 'scheduled' && job.scheduled_at">计划 {{ formatDateTime(job.scheduled_at) }} 发布</template>
            <template v-else-if="job.finished_at">{{ formatDateTime(job.finished_at) }} 结束</template>
            <template v-else>{{ formatDateTime(job.created_at) }} 加入队列</template>
            <template v-if="job.created_by_name"> · {{ job.created_by_name }}</template>
          </p>

          <NAlert v-if="job.waiting" type="info" :show-icon="false" class="block">{{ job.waiting }}</NAlert>
          <PlatformPauses v-if="job.status === 'queued' || job.status === 'scheduled'" :platform="job.platform" />
          <NAlert v-if="ready" type="info" title="已填好，等你发布" class="block" data-testid="job-ready">
            {{ job.message }}
            <p class="tip">点「打开页面发布」会打开执行节点填好的发布页。核对内容后在平台上点发布，再回来点「已在平台发布」。页面被关掉了也没关系，点「重新填写」再填一次。</p>
          </NAlert>
          <NAlert v-else-if="manual" type="warning" title="需要你在平台上完成" class="block">
            {{ job.message }}
            <p class="tip">点「打开浏览器完成」会打开已填好内容的页面，按平台要求补完后点发布，再回来确认。</p>
          </NAlert>
          <NAlert v-else-if="unsure" type="warning" title="不确定有没有发出去" class="block">
            {{ job.message }}
            <p class="tip">请到平台的作品管理里看一看，然后告诉 ThingPrism 结果。确认前不会自动重试，避免重复发布。</p>
          </NAlert>
          <NAlert
            v-else-if="job.status === 'failed' && job.reason === 'page_changed'"
            type="error"
            :title="t('publishing.reason.page_changed', { step: job.reason_step ?? '' })"
            class="block"
            data-testid="job-page-changed"
          >
            {{ job.message }}
            <p class="tip">{{ t('publishing.reason.pageChangedHint') }}</p>
          </NAlert>
          <NAlert v-else-if="job.status === 'failed'" type="error" :show-icon="false" class="block">{{ job.message }}</NAlert>
          <NAlert v-else-if="job.status === 'succeeded'" type="success" :show-icon="false" class="block">
            {{ job.message }}
            <a v-if="job.receipt_url" :href="job.receipt_url" target="_blank" rel="noopener noreferrer" class="receipt">
              查看 <IconExternalLink :size="12" />
            </a>
          </NAlert>
          <p v-else-if="job.message" class="tp-muted message">{{ job.message }}</p>

          <div v-if="canAct" class="actions" data-testid="job-actions">
            <template v-if="job.status === 'awaiting_confirmation'">
              <NButton v-if="manual" type="primary" :loading="acting" data-testid="job-finish" @click="finish">
                {{ ready ? '打开页面发布' : '打开浏览器完成' }}
              </NButton>
              <NButton v-else secondary :loading="acting" @click="finish">打开浏览器查看</NButton>
              <NButton :type="manual ? 'default' : 'primary'" :loading="acting" data-testid="job-confirm" @click="confirming = true">已在平台发布</NButton>
              <NButton v-if="ready" :loading="acting" data-testid="job-refill" @click="refill">重新填写</NButton>
              <NButton v-else :loading="acting" data-testid="job-not-published" @click="confirmNotPublished">没有发布</NButton>
            </template>
            <template v-if="job.status === 'scheduled' || job.status === 'queued'">
              <NButton v-if="job.status === 'scheduled'" type="primary" secondary :loading="acting" @click="reschedule(true)">立即发布</NButton>
              <NButton :loading="acting" @click="openReschedule">改时间</NButton>
              <NButton :loading="acting" data-testid="job-cancel" @click="cancel">取消</NButton>
            </template>
            <NButton v-if="job.status === 'failed' || job.status === 'cancelled'" type="primary" :loading="acting" data-testid="job-retry" @click="retry">
              重试
            </NButton>
            <NButton v-if="job.status === 'awaiting_confirmation'" quaternary :loading="acting" @click="cancel">放弃这条</NButton>
          </div>
          <p v-else-if="!job.can_act && can('operator')" class="tp-muted small">这个账号没有授权给你，只能查看。</p>

          <JobMetricsPanel v-if="job.status === 'succeeded'" :workspace-id="workspaceId" :job-id="job.id" />

          <section class="section">
            <h3>
              发送的内容
              <span v-if="job.snapshot.revision_number" class="tp-muted small">（平台稿第 {{ job.snapshot.revision_number }} 版）</span>
            </h3>
            <div v-if="job.snapshot.images.length || job.snapshot.cover" class="media">
              <img v-if="job.snapshot.cover" :src="assetUrl(workspaceId, job.snapshot.cover.asset_id)" alt="封面" class="cover" />
              <img v-for="img in job.snapshot.images" :key="img.asset_id" :src="assetUrl(workspaceId, img.asset_id)" :alt="img.name" />
            </div>
            <p v-if="job.snapshot.video" class="small">视频：{{ job.snapshot.video.name }}</p>
            <pre class="post" data-testid="job-post">{{ job.snapshot.post_text }}</pre>
            <NButton size="small" secondary @click="copy(job.snapshot.post_text)">
              <template #icon><IconCopy :size="14" /></template>
              复制全文
            </NButton>
            <p class="links">
              <RouterLink v-if="job.work_id" :to="{ name: 'work', params: { workspaceId, workId: job.work_id } }">打开作品</RouterLink>
              <RouterLink
                v-if="job.work_id && job.document_id"
                :to="{ name: 'variant-editor', params: { workspaceId, workId: job.work_id, documentId: job.document_id } }"
              >
                打开平台稿
              </RouterLink>
            </p>
          </section>

          <section v-if="job.attempts_detail.length" class="section">
            <h3>执行记录</h3>
            <NTimeline>
              <NTimelineItem
                v-for="a in [...job.attempts_detail].reverse()"
                :key="a.attempt_no"
                :type="a.outcome === 'succeeded' ? 'success' : a.outcome ? 'warning' : 'info'"
                :title="`第 ${a.attempt_no} 次 · ${a.outcome ? outcomeText(a.outcome, a.step) : '进行中'}`"
                :time="formatDateTime(a.started_at)"
              >
                <div class="small">{{ a.message }}</div>
                <div class="tp-muted small">
                  {{ a.runner_name ?? '执行节点已删除' }}<template v-if="a.exit_ip"> · 出口 {{ a.exit_ip }}</template>
                </div>
              </NTimelineItem>
            </NTimeline>
          </section>
        </template>
      </NSpin>
    </NDrawerContent>
  </NDrawer>

  <NModal v-model:show="confirming" preset="card" title="已在平台发布" style="width: min(440px, 94vw)">
    <p class="small">可以填上这条内容在平台上的链接，方便以后复盘（可选）。</p>
    <NInput v-model:value="url" placeholder="https://" data-testid="confirm-url" />
    <div class="dialog-actions">
      <NButton @click="confirming = false">取消</NButton>
      <NButton type="primary" data-testid="confirm-published" @click="confirmPublished">确认已发布</NButton>
    </div>
  </NModal>

  <NModal v-model:show="rescheduling" preset="card" title="修改发布时间" style="width: min(440px, 94vw)">
    <NDatePicker v-model:value="when" type="datetime" :is-date-disabled="(ts: number) => ts < Date.now() - 86400_000" clearable />
    <div class="dialog-actions">
      <NButton @click="rescheduling = false">取消</NButton>
      <NButton type="primary" :disabled="!when" @click="reschedule(false)">保存</NButton>
    </div>
  </NModal>

  <BrowserViewer
    :workspace-id="workspaceId"
    :session-id="viewer"
    :account-name="job?.account_name ?? ''"
    @closed="(viewer = null), refresh()"
  />
</template>

<style scoped>
.head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.when {
  margin: 8px 0 12px;
  font-size: 13px;
}

.block {
  margin-bottom: 12px;
}

.tip {
  margin: 6px 0 0;
  font-size: 12px;
}

.receipt {
  margin-left: 8px;
}

.message {
  font-size: 13px;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}

.section {
  margin-top: 20px;
}

h3 {
  margin: 0 0 8px;
  font-size: 14px;
}

.small {
  font-size: 12px;
}

.media {
  display: flex;
  gap: 6px;
  overflow-x: auto;
  margin-bottom: 8px;
}

.media img {
  flex: none;
  width: 72px;
  height: 96px;
  object-fit: cover;
  border-radius: var(--tp-radius);
}

.media img.cover {
  outline: 2px solid var(--tp-primary);
}

.post {
  margin: 0 0 8px;
  padding: 10px;
  max-height: 260px;
  overflow: auto;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
  font: inherit;
  font-size: 13px;
  white-space: pre-wrap;
}

.links {
  display: flex;
  gap: 16px;
  font-size: 13px;
}


.dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 16px;
}
</style>
