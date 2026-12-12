<script setup lang="ts">
import { IconFileUpload } from '@tabler/icons-vue'
import { NAlert, NButton, NInput, NModal, NSelect, NTag, useMessage, type SelectOption } from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { platformById, usePlatforms } from '@/features/variants/api'
import { errorText } from '@/shared/api/client'
import { readText } from '@/shared/lib/csv'

import { COLUMNS, LIMIT, parseMetricRows } from '../metricLines'
import {
  importMetrics,
  METRICS,
  shortDateTime,
  useRefreshMetrics,
  type MetricImportResult,
  type MetricImportRow,
  type MetricRowResult,
  type PostBrief,
} from '../metrics'

/**
 * Import platform numbers from a table exported from a creator center (or typed in a spreadsheet).
 * Rows are first matched on the server without writing (by the post's link or ID); a row that fits
 * several publish jobs, or was found by its title only, waits for the member to choose. Nothing is
 * attached by guessing.
 */
const props = defineProps<{ show: boolean; workspaceId: string }>()
const emit = defineEmits<{ 'update:show': [boolean] }>()
const message = useMessage()
const platforms = usePlatforms(() => props.workspaceId)
const refreshMetrics = useRefreshMetrics()

const text = ref('')
const file = ref<HTMLInputElement | null>(null)
const checking = ref(false)
const saving = ref(false)
const preview = ref<MetricImportResult | null>(null)
const choices = ref<Record<number, string | null>>({})
const result = ref<MetricImportResult | null>(null)

watch(
  () => props.show,
  (open) => {
    if (!open) return
    text.value = ''
    preview.value = null
    result.value = null
    choices.value = {}
  },
)
watch(text, () => {
  preview.value = null
  choices.value = {}
})

const parsed = computed(() => parseMetricRows(text.value, { platforms: platforms.data.value ?? [] }))
const sendable = computed(() => parsed.value.rows.filter((r) => r.row).map((r) => r.row!))
const tooMany = computed(() => sendable.value.length > LIMIT)
const byLine = computed(() => new Map((preview.value?.rows ?? []).map((r) => [r.line, r])))

const nameOf = (id: string) => platformById(platforms.data.value, id)?.name ?? id

/** A publish job as a member tells it apart from others with the same title: when it went out
 * first, then where, then what; and the end of its link when it has one. */
function describe(post: PostBrief): string {
  const parts = [
    post.finished_at ? `${shortDateTime(post.finished_at)} 发布` : '',
    post.account_name,
    nameOf(post.platform),
    `「${post.title || '未命名'}」`,
    post.receipt_url ? `链接 …${linkTail(post.receipt_url)}` : '',
  ]
  return parts.filter(Boolean).join(' · ')
}

function linkTail(url: string): string {
  const path = url.replace(/[?#].*$/, '').replace(/\/+$/, '')
  return path.slice(path.lastIndexOf('/'))
}

function candidateOptions(row: MetricRowResult): SelectOption[] {
  return row.candidates.map((c) => ({ label: describe(c), value: c.job_id, disabled: !c.can_act }))
}

const STATUS: Record<MetricRowResult['status'], { label: string; type: 'success' | 'default' | 'warning' | 'error' | 'info' }> = {
  matched: { label: '可以导入', type: 'success' },
  written: { label: '已导入', type: 'success' },
  unchanged: { label: '导入过', type: 'default' },
  ambiguous: { label: '请选择', type: 'warning' },
  unmatched: { label: '找不到', type: 'default' },
  forbidden: { label: '没有权限', type: 'error' },
  invalid: { label: '不能导入', type: 'error' },
}

/** Rows to write: matched ones, and ambiguous ones a member chose a job for. */
const toWrite = computed<MetricImportRow[]>(() =>
  sendable.value.flatMap((row) => {
    const checked = byLine.value.get(row.line)
    if (checked?.status === 'matched') return [row]
    const chosen = choices.value[row.line]
    return checked?.status === 'ambiguous' && chosen ? [{ ...row, job_id: chosen }] : []
  }),
)
const waiting = computed(() => (preview.value?.rows ?? []).filter((r) => r.status === 'ambiguous' && !choices.value[r.line]).length)

async function pick(event: Event) {
  const input = event.target as HTMLInputElement
  const chosen = input.files?.[0]
  input.value = ''
  if (!chosen) return
  if (chosen.size > 5_000_000) {
    message.error(`文件太大了：一次最多导入 ${LIMIT} 行`)
    return
  }
  text.value = await readText(chosen)
}

async function check() {
  checking.value = true
  try {
    preview.value = await importMetrics(props.workspaceId, sendable.value, true)
  } catch (error) {
    message.error(errorText(error, '没有检查成功'))
  } finally {
    checking.value = false
  }
}

async function save() {
  saving.value = true
  try {
    result.value = await importMetrics(props.workspaceId, toWrite.value, false)
    await refreshMetrics()
  } catch (error) {
    message.error(errorText(error, '导入失败'))
  } finally {
    saving.value = false
  }
}

function values(line: number): string {
  const row = parsed.value.rows.find((r) => r.line === line)
  if (!row) return ''
  return METRICS.filter((m) => row.shown.values[m.key] !== undefined)
    .map((m) => `${m.label} ${row.shown.values[m.key]!.toLocaleString('zh-CN')}`)
    .join(' · ')
}
</script>

<template>
  <NModal :show="show" preset="card" title="导入平台数据" style="width: min(980px, 96vw)" @update:show="emit('update:show', $event)">
    <template v-if="!result">
      <p class="tp-muted lead">
        在平台的创作者中心导出作品数据，把表格粘贴进来或选择 CSV 文件。第一行要是标题，认得的列有
        <strong>{{ COLUMNS.map((c) => c.label).join('、') }}</strong>。每行按链接或帖子 ID 找到对应的发布；对应到不止一条、或只能按标题找到的，由你来选。数字按导出时的原样导入，同一份表格导入两次不会重复记录。
      </p>
      <NInput
        v-model:value="text"
        type="textarea"
        :autosize="{ minRows: 5, maxRows: 10 }"
        :placeholder="'链接\t阅读\t点赞\t评论\t收藏\t数据时间\nhttps://www.xiaohongshu.com/explore/…\t1200\t35\t4\t12\t2026-12-08'"
        data-testid="metric-import-text"
      />
      <div class="options">
        <NButton size="small" secondary @click="file?.click()">
          <template #icon><IconFileUpload :size="16" /></template>
          选择 CSV 文件
        </NButton>
        <input ref="file" type="file" accept=".csv,.tsv,.txt,text/csv,text/plain" hidden data-testid="metric-import-file" @change="pick" />
        <span v-if="text && !parsed.titled" class="problem">认不出列：第一行要是标题，至少有一列数据（如 点赞、阅读）。</span>
      </div>

      <div v-if="parsed.rows.length" class="scroll">
        <div class="tp-table-scroll">
          <table class="table" data-testid="metric-import-preview">
            <thead>
              <tr>
                <th>行</th>
                <th>帖子</th>
                <th>数据</th>
                <th>对应的发布</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in parsed.rows" :key="r.line" data-testid="metric-import-row" :data-line="r.line" :class="{ skip: !r.row }">
                <td class="tp-muted">{{ r.line }}</td>
                <td class="what">
                  {{ r.shown.what }}
                  <span v-if="r.shown.platform" class="tp-muted small"> · {{ r.shown.platform }}</span>
                </td>
                <td class="small">
                  {{ values(r.line) }}
                  <span v-if="r.shown.observed" class="tp-muted"> · {{ r.shown.observed }}</span>
                </td>
                <td class="match">
                  <span v-if="r.problem" class="problem">{{ r.problem }}</span>
                  <span v-else-if="!byLine.get(r.line)" class="tp-muted small">待检查</span>
                  <template v-else>
                    <NTag :type="STATUS[byLine.get(r.line)!.status].type" size="small" data-testid="metric-import-status">
                      {{ STATUS[byLine.get(r.line)!.status].label }}
                    </NTag>
                    <span v-if="byLine.get(r.line)!.job" class="small after-tag">{{ describe(byLine.get(r.line)!.job!) }}</span>
                    <span v-else-if="byLine.get(r.line)!.status !== 'ambiguous'" class="tp-muted small after-tag">{{ byLine.get(r.line)!.message }}</span>
                    <NSelect
                      v-if="byLine.get(r.line)!.status === 'ambiguous'"
                      filterable
                      :value="choices[r.line] ?? null"
                      :options="candidateOptions(byLine.get(r.line)!)"
                      size="small"
                      clearable
                      class="choose"
                      :consistent-menu-width="false"
                      :placeholder="`${byLine.get(r.line)!.message}：选一条，或留空跳过`"
                      data-testid="metric-import-choose"
                      @update:value="(v: string | null) => (choices[r.line] = v)"
                    />
                  </template>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      <NAlert v-if="tooMany" type="warning" :show-icon="false" class="notice">一次最多导入 {{ LIMIT }} 行，请分几次粘贴。</NAlert>
      <div class="actions">
        <span class="tp-muted small">
          <template v-if="preview">
            可以导入 {{ toWrite.length }} 行<template v-if="preview.unchanged"> · {{ preview.unchanged }} 行导入过</template><template v-if="waiting">
              · {{ waiting }} 行等你选择</template><template v-if="preview.unmatched"> · {{ preview.unmatched }} 行找不到对应的发布</template>
          </template>
          <template v-else-if="parsed.rows.length">{{ sendable.length }} 行可以检查，{{ parsed.rows.length - sendable.length }} 行不导入</template>
        </span>
        <NButton @click="emit('update:show', false)">取消</NButton>
        <NButton
          v-if="!preview"
          type="primary"
          :disabled="!sendable.length || tooMany"
          :loading="checking"
          data-testid="metric-import-check"
          @click="check"
        >
          检查对应的发布
        </NButton>
        <NButton v-else type="primary" :disabled="!toWrite.length" :loading="saving" data-testid="metric-import-save" @click="save">
          导入 {{ toWrite.length }} 行
        </NButton>
      </div>
    </template>

    <template v-else>
      <NAlert type="success" :show-icon="false" class="notice" data-testid="metric-import-done">
        已导入 {{ result.posts }} 条帖子的 {{ result.written }} 个数字<template v-if="result.unchanged">，{{ result.unchanged }} 行和之前导入的一样，没有重复记录</template>。复盘里这些数字标为「导入」。
      </NAlert>
      <NAlert v-if="result.forbidden || result.ambiguous || result.unmatched" type="warning" :show-icon="false" class="notice">
        {{ result.forbidden + result.ambiguous + result.unmatched }} 行没有导入：
        {{
          result.rows
            .filter((r) => ['forbidden', 'ambiguous', 'unmatched'].includes(r.status))
            .map((r) => `第 ${r.line} 行（${r.message}）`)
            .join('、')
        }}
      </NAlert>
      <div class="actions">
        <NButton type="primary" @click="emit('update:show', false)">完成</NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.lead {
  margin: 0 0 10px;
  font-size: 13px;
  line-height: 1.7;
}

.options {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 10px 0;
  font-size: 13px;
}

.scroll {
  max-height: 380px;
  overflow: auto;
}

.table {
  width: 100%;
  margin: 8px 0;
  border-collapse: collapse;
  font-size: 13px;
}

.table th {
  position: sticky;
  top: 0;
  z-index: 1;
  padding: 4px 8px;
  border-bottom: 1px solid var(--tp-border);
  background: var(--tp-surface);
  color: var(--tp-text-muted);
  font-weight: 500;
  text-align: left;
  white-space: nowrap;
}

.table td {
  padding: 6px 8px;
  border-bottom: 1px solid var(--tp-border);
  vertical-align: top;
}

.what {
  max-width: 260px;
  word-break: break-all;
}

.match {
  min-width: 280px;
}

.choose {
  margin-top: 6px;
}

.after-tag {
  margin-left: 6px;
}

.table tr.skip td {
  opacity: 0.75;
}

.problem {
  color: var(--tp-warning);
  font-size: 12px;
}

.small {
  font-size: 12px;
}

.notice {
  margin-bottom: 10px;
  font-size: 13px;
}

.actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 12px;
}

.actions .small {
  margin-right: auto;
}
</style>
