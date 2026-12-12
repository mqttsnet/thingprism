<script setup lang="ts">
import { IconDownload, IconFileUpload } from '@tabler/icons-vue'
import { NAlert, NButton, NCheckbox, NInput, NModal, NSelect, NStep, NSteps, NSwitch, NTag, useMessage, type SelectOption } from 'naive-ui'
import { computed, ref, watch } from 'vue'

import { useMembers } from '@/features/members/api'
import { usePlatforms } from '@/features/variants/api'
import { errorText } from '@/shared/api/client'
import { readText } from '@/shared/lib/csv'
import { saveFile } from '@/shared/lib/download'

import { problemsCsv, problemsFileName } from '../accountExport'
import { COLUMNS, parseAccounts, type Field, type ParsedAccount } from '../accountLines'
import { accountTemplate, COLUMN_HELP, TEMPLATE_FILE } from '../accountTemplate'
import { importAccounts, useProxies, useRunners, type Account, type AccountImportResult } from '../api'

/**
 * Add many accounts at once, in three steps. 准备: download the template, paste rows from a
 * spreadsheet, choose or drop a CSV file. 检查: every row with what will happen to it, the cell a
 * problem is in, columns that are not read, and the problem rows as a file to fix. 结果: what was
 * added and what was not, with row numbers. The new accounts are added logged out.
 */
const props = defineProps<{ show: boolean; workspaceId: string; existing: Account[] }>()
const emit = defineEmits<{ 'update:show': [boolean]; changed: []; login: [] }>()
const message = useMessage()

const LIMIT = 200
const platforms = usePlatforms(() => props.workspaceId)
const proxies = useProxies(() => props.workspaceId)
const runners = useRunners(() => props.workspaceId)
const members = useMembers(() => props.workspaceId)

const step = ref<1 | 2 | 3>(1)
const text = ref('')
/** The chosen file's name; empty for pasted rows. */
const source = ref('')
const proxyId = ref<string | null>(null)
const runnerId = ref<string | null>(null)
const ignoreUnknown = ref(false)
const onlyProblems = ref(false)
const dragging = ref(false)
const saving = ref(false)
const file = ref<HTMLInputElement | null>(null)
/** What was sent and what the server answered, kept apart from the live preview: once the accounts
 * are added, the same rows would read as 已经有同名的账号. */
const done = ref<{ head: string[] | null; sent: ParsedAccount[]; problems: ParsedAccount[]; result: AccountImportResult } | null>(null)

/** The built-in runner when there is one: accounts on it need no other computer running. */
function defaultRunner() {
  const list = runners.data.value ?? []
  return (list.find((r) => r.kind === 'embedded') ?? list.find((r) => r.online) ?? list[0])?.id ?? null
}

watch(
  () => props.show,
  (open) => {
    if (!open) return
    step.value = 1
    text.value = ''
    source.value = ''
    proxyId.value = null
    runnerId.value = defaultRunner()
    ignoreUnknown.value = false
    onlyProblems.value = false
    done.value = null
  },
)
watch(
  () => runners.data.value,
  () => (runnerId.value ??= defaultRunner()),
)

const proxyOptions = computed<SelectOption[]>(() => [
  { label: '直连（不用代理）', value: '' },
  ...(proxies.data.value ?? []).map((p) => ({ label: `${p.name} · ${p.host}:${p.port}`, value: p.id })),
])
const runnerOptions = computed<SelectOption[]>(() =>
  (runners.data.value ?? []).map((r) => ({ label: `${r.name}${r.online ? '' : '（离线）'}`, value: r.id })),
)

const parsed = computed(() =>
  parseAccounts(text.value, {
    platforms: platforms.data.value ?? [],
    proxies: proxies.data.value ?? [],
    members: members.data.value ?? [],
    runners: runners.data.value ?? [],
    existing: props.existing,
    proxyId: proxyId.value || null,
    runnerId: runnerId.value,
  }),
)
const ready = computed(() => parsed.value.rows.filter((r) => r.account))
const problems = computed(() => parsed.value.rows.filter((r) => !r.account))
const listed = computed(() => (onlyProblems.value ? problems.value : parsed.value.rows))
const tooMany = computed(() => ready.value.length > LIMIT)
/** Columns that are not read must be looked at before anything is added. */
const blocked = computed(() => parsed.value.unknown.length > 0 && !ignoreUnknown.value)
watch(
  () => parsed.value.unknown.map((u) => `${u.column}|${u.title}`).join(','),
  () => (ignoreUnknown.value = false),
)
watch(problems, (list) => {
  if (!list.length) onlyProblems.value = false
})

const PREVIEW: { field: Field; label: string; value: (r: ParsedAccount) => string }[] = [
  { field: 'platform', label: '平台', value: (r) => r.shown.platform },
  { field: 'name', label: '名称', value: (r) => r.shown.name },
  { field: 'platform_uid', label: '平台 ID', value: (r) => r.shown.uid },
  { field: 'tags', label: '标签', value: (r) => r.shown.tags.join('、') },
  { field: 'notes', label: '备注', value: (r) => r.shown.notes },
  { field: 'proxy', label: '代理', value: (r) => r.shown.proxy || (r.account ? (r.account.proxy_id ? '（默认代理）' : '（直连）') : '') },
  { field: 'owner', label: '负责人', value: (r) => r.shown.owner },
  { field: 'runner', label: '执行节点', value: (r) => r.shown.runner || (r.account?.runner_id ? '（默认节点）' : '') },
]

function downloadTemplate() {
  saveFile(TEMPLATE_FILE, accountTemplate(platforms.data.value ?? []))
}

function check() {
  if (!text.value.trim()) return
  onlyProblems.value = false
  step.value = 2
}

async function load(chosen: File) {
  if (chosen.size > 2_000_000) {
    message.error('文件太大了：一次最多导入 200 个账号')
    return
  }
  text.value = await readText(chosen)
  source.value = chosen.name
  check()
}

async function pick(event: Event) {
  const input = event.target as HTMLInputElement
  const chosen = input.files?.[0]
  input.value = ''
  if (chosen) await load(chosen)
}

async function drop(event: DragEvent) {
  dragging.value = false
  const chosen = event.dataTransfer?.files?.[0]
  if (chosen) return load(chosen)
  const dropped = event.dataTransfer?.getData('text/plain')
  if (dropped) text.value = text.value ? `${text.value}\n${dropped}` : dropped
}

function edit(value: string) {
  text.value = value
  source.value = ''
}

const notRead = (u: { column: number; title: string }) => (u.title ? `「${u.title}」` : `第 ${u.column} 列`)

function downloadProblems() {
  const rows = problems.value.map((r) => ({ row: r.row, cells: r.cells, problem: r.problem ?? '' }))
  saveFile(problemsFileName('有问题的行'), problemsCsv(parsed.value.head, rows))
}

async function save() {
  const sent = ready.value
  saving.value = true
  try {
    const result = await importAccounts(
      props.workspaceId,
      sent.map((r) => ({ ...r.account!, row: r.row })),
    )
    done.value = { head: parsed.value.head, sent, problems: problems.value, result }
    step.value = 3
    emit('changed')
  } catch (error) {
    message.error(errorText(error, '添加失败'))
  } finally {
    saving.value = false
  }
}

/** Every row of the table: added, or not added with the reason (from the check or the server). */
const outcome = computed(() => {
  if (!done.value) return null
  const { sent, problems: unsent, result } = done.value
  const refused = new Map(result.skipped.filter((s) => s.row != null).map((s) => [s.row!, s.reason]))
  const added = sent.filter((r) => !refused.has(r.row))
  const notAdded = [
    ...unsent.map((r) => ({ ...r, reason: r.problem ?? '' })),
    ...sent.filter((r) => refused.has(r.row)).map((r) => ({ ...r, reason: refused.get(r.row)! })),
  ].sort((a, b) => a.row - b.row)
  return { added, notAdded }
})

function downloadNotAdded() {
  if (!done.value || !outcome.value) return
  const rows = outcome.value.notAdded.map((r) => ({ row: r.row, cells: r.cells, problem: r.reason }))
  saveFile(problemsFileName('没有添加的行'), problemsCsv(done.value.head, rows))
}

function toLogin() {
  emit('login')
  emit('update:show', false)
}
</script>

<template>
  <NModal :show="show" preset="card" title="批量添加平台账号" style="width: min(1080px, 96vw)" @update:show="emit('update:show', $event)">
    <NSteps :current="step" size="small" class="steps">
      <NStep title="准备" description="模板、粘贴或选择文件" />
      <NStep title="检查" description="逐行确认，改掉有问题的" />
      <NStep title="结果" description="添加了哪些，哪些没有" />
    </NSteps>

    <!-- ① 准备 -->
    <template v-if="step === 1">
      <div class="prepare">
        <section>
          <p class="tp-muted lead">
            下载模板按说明填好，选择文件或者拖到下面；也可以从表格里复制几行粘贴进来。第一行是标题时按标题认列，所以「导出」的文件也可以直接导入。
          </p>
          <div class="buttons">
            <NButton size="small" secondary data-testid="account-import-template" @click="downloadTemplate">
              <template #icon><IconDownload :size="16" /></template>
              下载模板
            </NButton>
            <NButton size="small" secondary @click="file?.click()">
              <template #icon><IconFileUpload :size="16" /></template>
              选择 CSV 文件
            </NButton>
            <input ref="file" type="file" accept=".csv,.tsv,.txt,text/csv,text/plain" hidden data-testid="account-import-file" @change="pick" />
          </div>
          <div
            class="drop"
            :class="{ dragging }"
            data-testid="account-import-drop"
            @dragover.prevent="dragging = true"
            @dragleave.self="dragging = false"
            @drop.prevent="drop"
          >
            <NInput
              :value="text"
              type="textarea"
              :autosize="{ minRows: 8, maxRows: 14 }"
              :placeholder="'把 CSV 文件拖到这里，或者粘贴表格里的几行，例如：\n平台\t名称\t平台 ID\t标签\n抖音\t示例-美食号\texample_001\t美食、重点'"
              data-testid="account-import-text"
              @update:value="edit"
            />
            <div v-if="dragging" class="drop-hint">松开鼠标读取文件</div>
          </div>
        </section>
        <section>
          <table class="help" data-testid="account-import-columns">
            <thead>
              <tr>
                <th>列</th>
                <th>怎么写</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in COLUMNS" :key="c.field">
                <td class="column">
                  {{ c.label }}
                  <NTag v-if="COLUMN_HELP[c.field].required" size="tiny" type="warning" :bordered="false">必填</NTag>
                </td>
                <td class="tp-muted">{{ COLUMN_HELP[c.field].help }}</td>
              </tr>
            </tbody>
          </table>
          <p class="tp-muted small">以 # 开头的行是说明，不会导入。表格里不要填密码或 Cookie：账号添加后在列表里逐个登录。</p>
        </section>
      </div>
      <div class="actions">
        <NButton @click="emit('update:show', false)">取消</NButton>
        <NButton type="primary" :disabled="!text.trim()" data-testid="account-import-check" @click="check">下一步：检查</NButton>
      </div>
    </template>

    <!-- ② 检查 -->
    <template v-else-if="step === 2">
      <p class="tp-muted small source">
        {{ source ? `文件「${source}」` : '粘贴的内容' }}，{{
          parsed.titled ? '按第一行的标题认列' : `没有标题行，按 ${COLUMNS.map((c) => c.label).join('、')} 的顺序认列`
        }}。
      </p>

      <NAlert v-if="parsed.unknown.length" type="warning" class="notice" data-testid="account-import-unknown">
        <template #header>有 {{ parsed.unknown.length }} 列不认识，这些列的内容不会导入</template>
        <ul class="unknown">
          <li v-for="u in parsed.unknown" :key="u.column">
            <strong>{{ notRead(u) }}</strong>
            <span v-if="u.hint">：{{ u.hint }}</span>
          </li>
        </ul>
        <p class="small">本该是代理、负责人或执行节点的列没被读到时，这些账号会用默认设置：本该走代理的账号可能直连登录。把标题改成模板里的列名后重新选择文件，或者确认这些列确实不用。</p>
        <NCheckbox v-model:checked="ignoreUnknown" data-testid="account-import-ignore">忽略这些列，照样添加</NCheckbox>
      </NAlert>

      <div class="summary" data-testid="account-import-summary">
        <span><strong class="good">{{ ready.length }}</strong> 行可以添加</span>
        <span class="dot">·</span>
        <span><strong :class="{ bad: problems.length }">{{ problems.length }}</strong> 行有问题</span>
        <template v-if="parsed.comments">
          <span class="dot">·</span>
          <span class="tp-muted">{{ parsed.comments }} 行说明和示例已跳过</span>
        </template>
        <span class="spacer" />
        <label class="toggle">
          <NSwitch v-model:value="onlyProblems" size="small" :disabled="!problems.length" data-testid="account-import-only-problems" />
          只看有问题的行
        </label>
        <NButton v-if="problems.length" size="small" secondary data-testid="account-import-download-problems" @click="downloadProblems">
          <template #icon><IconDownload :size="16" /></template>
          下载有问题的行
        </NButton>
      </div>

      <div class="options">
        <span class="tp-muted">没写执行节点的</span>
        <NSelect v-model:value="runnerId" filterable :options="runnerOptions" size="small" class="pick" placeholder="默认节点" />
        <span class="tp-muted">没写代理的</span>
        <NSelect
          filterable
          :value="proxyId ?? ''"
          :options="proxyOptions"
          size="small"
          class="pick wide"
          @update:value="(v: string) => (proxyId = v || null)"
        />
      </div>

      <NAlert v-if="!parsed.rows.length" type="info" :show-icon="false" class="notice">
        {{
          parsed.comments
            ? '没有读到账号：以 # 开头的说明和示例行不会导入。在标题下面另起一行填写账号，或者去掉示例行开头的 #。'
            : `没有读到账号：确认第一行是标题，或者按 ${COLUMNS.map((c) => c.label).join('、')} 的顺序粘贴。`
        }}
      </NAlert>
      <div v-else class="scroll">
        <table class="table preview" data-testid="account-import-preview">
          <thead>
            <tr>
              <th>行</th>
              <th v-for="c in PREVIEW" :key="c.field">{{ c.label }}</th>
              <th>结果</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in listed" :key="r.row" :class="{ skip: !r.account }" :data-row="r.row">
              <td class="tp-muted">{{ r.row }}</td>
              <td v-for="c in PREVIEW" :key="c.field" :class="{ bad: r.field === c.field, [c.field]: true }" :title="r.field === c.field ? r.problem ?? '' : c.value(r)">
                <template v-if="r.field === c.field && !c.value(r)">（空）</template>
                <template v-else>{{ c.value(r) }}</template>
              </td>
              <td class="verdict">
                <NTag v-if="r.account" type="success" size="small" :bordered="false">可以添加</NTag>
                <span v-else class="problem">{{ r.problem }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <NAlert v-if="tooMany" type="warning" :show-icon="false" class="notice">一次最多添加 {{ LIMIT }} 个账号，请分几次导入。</NAlert>
      <div class="actions">
        <span v-if="blocked" class="tp-muted small hint">先看一下不认识的列</span>
        <NButton @click="step = 1">上一步</NButton>
        <NButton @click="emit('update:show', false)">取消</NButton>
        <NButton type="primary" :disabled="!ready.length || tooMany || blocked" :loading="saving" data-testid="account-import-save" @click="save">
          添加 {{ ready.length }} 个账号
        </NButton>
      </div>
    </template>

    <!-- ③ 结果 -->
    <template v-else-if="outcome">
      <NAlert :type="outcome.added.length ? 'success' : 'warning'" :show-icon="false" class="notice" data-testid="account-import-done">
        已添加 {{ outcome.added.length }} 个账号<template v-if="outcome.notAdded.length">，{{ outcome.notAdded.length }} 行没有添加</template>。
        <template v-if="outcome.added.length">新账号还没有登录：在列表里逐个点「登录」，用平台 App 扫码或输入验证码。</template>
      </NAlert>
      <div class="results">
        <section v-if="outcome.added.length">
          <h4>已添加 {{ outcome.added.length }} 个</h4>
          <div class="scroll short">
            <table class="table" data-testid="account-import-added">
              <thead>
                <tr>
                  <th>行</th>
                  <th>平台</th>
                  <th>名称</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in outcome.added" :key="r.row" :data-row="r.row">
                  <td class="tp-muted">{{ r.row }}</td>
                  <td>{{ r.shown.platform }}</td>
                  <td>{{ r.shown.name }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
        <section v-if="outcome.notAdded.length">
          <h4>
            没有添加 {{ outcome.notAdded.length }} 行
            <NButton size="tiny" secondary data-testid="account-import-download-skipped" @click="downloadNotAdded">
              <template #icon><IconDownload :size="14" /></template>
              下载这些行
            </NButton>
          </h4>
          <div class="scroll short">
            <table class="table" data-testid="account-import-not-added">
              <thead>
                <tr>
                  <th>行</th>
                  <th>平台</th>
                  <th>名称</th>
                  <th>原因</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in outcome.notAdded" :key="r.row" :data-row="r.row">
                  <td class="tp-muted">{{ r.row }}</td>
                  <td>{{ r.shown.platform }}</td>
                  <td>{{ r.shown.name }}</td>
                  <td class="problem">{{ r.reason }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>
      <div class="actions">
        <NButton @click="emit('update:show', false)">完成</NButton>
        <NButton v-if="outcome.added.length" type="primary" data-testid="account-import-login" @click="toLogin">去登录这些账号</NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.steps {
  margin-bottom: 16px;
}

.prepare {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr);
  gap: 20px;
}

@media (max-width: 760px) {
  .prepare {
    grid-template-columns: minmax(0, 1fr);
  }
}

.lead {
  margin: 0 0 10px;
  font-size: 13px;
  line-height: 1.7;
}

.buttons {
  display: flex;
  gap: 8px;
  margin-bottom: 10px;
}

.drop {
  position: relative;
  border: 1px dashed transparent;
  border-radius: var(--tp-radius);
}

.drop.dragging {
  border-color: var(--tp-primary);
  background: var(--tp-primary-soft);
}

.drop-hint {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  border-radius: var(--tp-radius);
  background: var(--tp-primary-soft);
  color: var(--tp-primary);
  font-weight: 500;
  pointer-events: none;
}

.help {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.help th {
  padding: 4px 6px;
  border-bottom: 1px solid var(--tp-border);
  color: var(--tp-text-muted);
  font-weight: 500;
  text-align: left;
}

.help td {
  padding: 5px 6px;
  border-bottom: 1px solid var(--tp-border);
  line-height: 1.5;
  vertical-align: top;
}

.help .column {
  white-space: nowrap;
  font-weight: 500;
}

.source {
  margin: 0 0 10px;
}

.unknown {
  margin: 4px 0 8px;
  padding-left: 18px;
}

.summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin: 4px 0 8px;
  font-size: 13px;
}

.summary strong {
  font-size: 15px;
}

.summary .good {
  color: var(--tp-success);
}

.summary .bad {
  color: var(--tp-warning);
}

.dot {
  color: var(--tp-text-muted);
}

.spacer {
  flex: 1;
}

.toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-right: 6px;
  cursor: pointer;
}

.options {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 6px 0 4px;
  font-size: 13px;
}

.pick {
  width: 150px;
}

.pick.wide {
  width: 240px;
}

.scroll {
  max-height: 360px;
  overflow: auto;
}

.scroll.short {
  max-height: 260px;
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
  word-break: break-all;
}

/* One line per row, so a narrow window scrolls sideways instead of breaking words; the full value
   or the problem is in the cell's tooltip. Only the verdict wraps. */
.preview td {
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  word-break: normal;
}

.preview td.verdict {
  max-width: none;
  white-space: normal;
}

.table tr.skip td {
  color: var(--tp-text-muted);
}

.table td.bad {
  background: var(--tp-warning-soft);
  box-shadow: inset 0 0 0 1px var(--tp-warning);
  color: var(--tp-text);
  font-weight: 500;
}

.verdict {
  min-width: 220px;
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

.results {
  display: grid;
  gap: 12px;
}

.results h4 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 4px 0 0;
  font-size: 14px;
  font-weight: 500;
}

.actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 12px;
}

.actions .hint {
  margin-right: auto;
}
</style>
