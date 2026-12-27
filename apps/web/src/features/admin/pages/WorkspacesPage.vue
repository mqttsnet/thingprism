<script setup lang="ts">
import { IconSearch, IconX } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import {
  NButton,
  NCard,
  NCheckbox,
  NEmpty,
  NForm,
  NFormItem,
  NInput,
  NInputNumber,
  NModal,
  NPagination,
  NResult,
  NTag,
  useMessage,
} from 'naive-ui'
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useSession } from '@/app/auth/session'
import { platformAtLeast } from '@/app/navigation'
import { completeFeatures, FEATURES, type Feature } from '@/app/workspaceFeatures'
import { ApiError } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import { formatDateTime } from '@/shared/lib/format'

import {
  putWorkspaceDefaults,
  putWorkspacePlan,
  useAdminWorkspaces,
  useWorkspaceDefaults,
  WORKSPACES_PER_PAGE,
  type AdminWorkspace,
  type WorkspacePlan,
} from '../api'

/**
 * Workspaces are how the platform's data is divided: each holds its own works, accounts and tasks,
 * visible only to its members. Platform admins decide here what each workspace may use (功能开通) and
 * how big it may grow; they see who owns a workspace and its size, never its content.
 */
const session = useSession()
const route = useRoute()
const router = useRouter()
const message = useMessage()
const queryClient = useQueryClient()
const isAdmin = computed(() => platformAtLeast(session.user?.platform_role, 'admin'))
const isSuperadmin = computed(() => session.user?.platform_role === 'superadmin')

const search = ref('')
const page = ref(1)
const userId = computed(() => (typeof route.query.user === 'string' ? route.query.user : undefined))
const userName = computed(() => (typeof route.query.name === 'string' ? route.query.name : '这个用户'))
watch([search, userId], () => (page.value = 1))
const workspaces = useAdminWorkspaces(() => ({ q: search.value, user: userId.value, page: page.value }))
const defaults = useWorkspaceDefaults()

function clearUser() {
  void router.replace({ query: {} })
}

function fail(error: unknown, fallback: string) {
  message.error(error instanceof ApiError ? error.message : fallback)
}

function limitText(count: number, max: number | null | undefined) {
  return max ? `${count} / ${max}` : `${count}`
}

// ---------------------------------------------------------------- plan editor (one workspace or the defaults)

interface PlanForm {
  features: Feature[]
  max_members: number | null
  max_accounts: number | null
}

const editing = ref<AdminWorkspace | 'defaults' | null>(null)
const plan = reactive<PlanForm>({ features: [], max_members: null, max_accounts: null })
const saving = ref(false)

function open(target: AdminWorkspace | 'defaults', current: WorkspacePlan) {
  Object.assign(plan, {
    features: [...current.features],
    max_members: current.max_members ?? null,
    max_accounts: current.max_accounts ?? null,
  })
  editing.value = target
}

function toggle(feature: Feature, on: boolean) {
  plan.features = completeFeatures(plan.features, feature, on)
}

/** Features that would switch off with `feature`, for the hint under a checkbox. */
function neededBy(feature: Feature) {
  return FEATURES.filter((f) => f.requires.includes(feature)).map((f) => f.label)
}

const title = computed(() =>
  editing.value === 'defaults' ? '新工作区的默认设置' : `调整「${editing.value?.name ?? ''}」`,
)

async function save() {
  const target = editing.value
  if (!target) return
  saving.value = true
  const body: WorkspacePlan = { features: plan.features, max_members: plan.max_members, max_accounts: plan.max_accounts }
  try {
    if (target === 'defaults') {
      queryClient.setQueryData(['admin-workspace-defaults'], await putWorkspaceDefaults(body))
      message.success('已保存，之后新建的工作区按这个设置开通')
    } else {
      await putWorkspacePlan(target.id, body)
      await queryClient.invalidateQueries({ queryKey: ['admin-workspaces'] })
      message.success(`已更新「${target.name}」，成员刷新页面后生效`)
    }
    editing.value = null
  } catch (error) {
    fail(error, '保存失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <NResult v-if="!isAdmin" status="403" title="需要平台管理员权限" description="只有平台管理员可以管理工作区。" />
  <div v-else class="sections">
    <NCard title="新工作区的默认设置" size="small" data-testid="workspace-defaults">
      <template #header-extra>
        <NButton v-if="isSuperadmin && defaults.data.value" size="small" secondary @click="open('defaults', defaults.data.value)">
          修改
        </NButton>
      </template>
      <p class="tp-muted intro">注册、审核通过或由管理员新建的工作区，按这里开通功能和设置上限。已有工作区不受影响。</p>
      <div v-if="defaults.data.value" class="plan">
        <NTag v-for="feature in defaults.data.value.features" :key="feature" size="small" :bordered="false" type="info">
          {{ t(`features.${feature}`) }}
        </NTag>
        <span v-if="!defaults.data.value.features.length" class="tp-muted small">不开通任何功能</span>
        <span class="tp-muted small">
          成员 {{ defaults.data.value.max_members ?? '不限' }} · 平台账号 {{ defaults.data.value.max_accounts ?? '不限' }}
        </span>
      </div>
    </NCard>

    <NCard title="全部工作区" size="small">
      <p class="tp-muted intro">
        每个工作区的作品、账号和任务只有它的成员能看到。这里只显示归属和规模，不显示内容。关闭某项功能后，成员看不到对应页面，接口也会拒绝；已经排队的发布任务会继续执行。
      </p>
      <div class="filters">
        <NInput v-model:value="search" clearable placeholder="按工作区或所有者搜索" class="search" :input-props="{ 'aria-label': '搜索工作区' }">
          <template #prefix><IconSearch :size="16" /></template>
        </NInput>
        <NTag v-if="userId" closable :bordered="false" @close="clearUser">
          只看 {{ userName }} 所在的工作区
          <template #icon><IconX :size="12" /></template>
        </NTag>
      </div>
      <NEmpty v-if="workspaces.isSuccess.value && !workspaces.data.value?.items.length" description="没有找到工作区" />
      <ul class="spaces">
        <li v-for="space in workspaces.data.value?.items ?? []" :key="space.id" class="space" data-testid="workspace-row">
          <div class="info">
            <div class="line">
              <strong>{{ space.name }}</strong>
              <span class="tp-muted small">{{ space.owners.map((o) => o.display_name).join('、') || '没有所有者' }}</span>
            </div>
            <div class="plan">
              <NTag
                v-for="feature in FEATURES"
                :key="feature.key"
                size="small"
                :bordered="false"
                :type="space.features.includes(feature.key) ? 'info' : 'default'"
                :class="{ off: !space.features.includes(feature.key) }"
              >
                {{ t(feature.label) }}
              </NTag>
            </div>
            <div class="small tp-muted">
              成员 {{ limitText(space.member_count, space.max_members) }} · 平台账号
              {{ limitText(space.account_count, space.max_accounts) }} · 创建于 {{ formatDateTime(space.created_at) }}
            </div>
          </div>
          <NButton size="small" secondary @click="open(space, space)">调整</NButton>
        </li>
      </ul>
      <NPagination
        v-if="(workspaces.data.value?.total ?? 0) > WORKSPACES_PER_PAGE"
        v-model:page="page"
        :page-size="WORKSPACES_PER_PAGE"
        :item-count="workspaces.data.value?.total ?? 0"
        class="pages"
      />
    </NCard>
  </div>

  <NModal
    :show="editing !== null"
    preset="card"
    :title="title"
    style="width: min(560px, 94vw)"
    @update:show="(show: boolean) => !show && (editing = null)"
  >
    <NForm label-placement="top">
      <NFormItem label="开通的功能">
        <div class="features">
          <div v-for="feature in FEATURES" :key="feature.key" class="feature">
            <NCheckbox
              :checked="plan.features.includes(feature.key)"
              @update:checked="(on: boolean) => toggle(feature.key, on)"
            >
              <strong>{{ t(feature.label) }}</strong>
            </NCheckbox>
            <span class="tp-muted small">
              {{ t(feature.description) }}
              <template v-if="feature.requires.length">需要{{ feature.requires.map((r) => t(`features.${r}`)).join('、') }}。</template>
              <template v-if="neededBy(feature.key).length">关闭会同时关闭{{ neededBy(feature.key).join('、') }}。</template>
            </span>
          </div>
        </div>
      </NFormItem>
      <div class="pair">
        <NFormItem label="最多成员" feedback="留空表示不限">
          <NInputNumber v-model:value="plan.max_members" :min="1" :max="100000" clearable placeholder="不限" aria-label="最多成员" />
        </NFormItem>
        <NFormItem label="最多平台账号" feedback="留空表示不限">
          <NInputNumber v-model:value="plan.max_accounts" :min="0" :max="1000000" clearable placeholder="不限" aria-label="最多平台账号" />
        </NFormItem>
      </div>
      <p class="tp-muted small">上限只限制新增：已经超出的成员和账号不会被删除。</p>
    </NForm>
    <template #footer>
      <div class="footer">
        <NButton secondary @click="editing = null">取消</NButton>
        <NButton type="primary" :loading="saving" @click="save">保存</NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.sections {
  display: grid;
  gap: 16px;
}

.intro {
  margin: 0 0 12px;
  font-size: 13px;
  line-height: 1.7;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-bottom: 8px;
}

.search {
  max-width: 320px;
}

.spaces {
  margin: 0;
  padding: 0;
  list-style: none;
}

.space {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 0;
  border-top: 1px solid var(--tp-border);
}

.space:first-child {
  border-top: 0;
}

.info {
  display: grid;
  gap: 6px;
  min-width: 0;
}

.line,
.plan {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
}

.off {
  opacity: 0.5;
  text-decoration: line-through;
}

.small {
  font-size: 12px;
  overflow-wrap: anywhere;
}

.features {
  display: grid;
  gap: 10px;
  width: 100%;
}

.feature {
  display: grid;
  gap: 2px;
}

.feature .small {
  padding-left: 24px;
}

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;
}

.pages {
  justify-content: flex-end;
  margin-top: 12px;
}

.footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
