<script setup lang="ts">
import { IconPin, IconPlus, IconSpeakerphone } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import {
  NAlert,
  NButton,
  NCard,
  NDatePicker,
  NEmpty,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NRadioButton,
  NRadioGroup,
  NSelect,
  NSkeleton,
  NSwitch,
  NTag,
  useDialog,
  useMessage,
} from 'naive-ui'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ROLE_LABELS, type Role } from '@/app/navigation'
import { useMembers } from '@/features/members/api'
import { errorText } from '@/shared/api/client'
import { formatDateTime } from '@/shared/lib/format'

import {
  ANNOUNCEMENT_STATUS,
  DISPLAYS,
  LEVELS,
  deleteAnnouncement,
  saveAnnouncement,
  useManagedAnnouncements,
  type AnnouncementIn,
  type AnnouncementScope,
  type ManagedAnnouncement,
} from '../api'
import { useLiveNotifications } from '../live'

/**
 * Publish, edit, end and withdraw announcements: a workspace's (admins), or the whole server's
 * (super admins). Readers see them on the workbench, in the inbox, and as a banner or dialog.
 */
const props = defineProps<{ scope: AnnouncementScope; workspaceId: string }>()
const message = useMessage()
const dialog = useDialog()
const queryClient = useQueryClient()
const route = useRoute()
const router = useRouter()
const live = useLiveNotifications()
const list = useManagedAnnouncements(props.scope, () => props.workspaceId)
const members = useMembers(() => props.workspaceId)

type Audience = 'all' | 'role' | 'members'

interface Form {
  title: string
  body: string
  level: AnnouncementIn['level']
  display: AnnouncementIn['display']
  link: string
  link_label: string
  pinned: boolean
  starts: number | null
  ends: number | null
  audience: Audience
  min_role: Role
  user_ids: string[]
}

const blank = (): Form => ({
  title: '',
  body: '',
  level: 'info',
  display: 'panel',
  link: '',
  link_label: '',
  pinned: false,
  starts: null,
  ends: null,
  audience: 'all',
  min_role: 'operator',
  user_ids: [],
})

const form = reactive<Form>(blank())
const editing = ref<ManagedAnnouncement | null>(null)
const open = ref(false)
const saving = ref(false)

const roleOptions = (['owner', 'admin', 'operator', 'editor'] as Role[]).map((r) => ({ label: `${ROLE_LABELS[r]}及以上`, value: r }))
const memberOptions = computed(() => (members.data.value ?? []).map((m) => ({ label: `${m.display_name}（${m.email}）`, value: m.user_id })))
const linkValid = computed(() => !form.link || /^(\/(?!\/)\S*|https?:\/\/\S+)$/.test(form.link.trim()))

function create() {
  Object.assign(form, blank())
  editing.value = null
  open.value = true
}

function edit(item: ManagedAnnouncement) {
  Object.assign(form, {
    title: item.title,
    body: item.body,
    level: item.level,
    display: item.display,
    link: item.link,
    link_label: item.link_label,
    pinned: item.pinned,
    starts: item.status === 'scheduled' ? new Date(item.starts_at).getTime() : null,
    ends: item.ends_at ? new Date(item.ends_at).getTime() : null,
    audience: item.user_ids ? 'members' : item.min_role ? 'role' : 'all',
    min_role: item.min_role ?? 'operator',
    user_ids: item.user_ids ?? [],
  } satisfies Form)
  editing.value = item
  open.value = true
}

function payload(): AnnouncementIn {
  return {
    title: form.title.trim(),
    body: form.body,
    level: form.level,
    display: form.display,
    link: form.link.trim(),
    link_label: form.link_label.trim(),
    pinned: form.pinned,
    starts_at: form.starts ? new Date(form.starts).toISOString() : null,
    ends_at: form.ends ? new Date(form.ends).toISOString() : null,
    min_role: props.scope === 'workspace' && form.audience === 'role' ? form.min_role : null,
    user_ids: props.scope === 'workspace' && form.audience === 'members' ? form.user_ids : null,
  }
}

async function refreshAll() {
  await queryClient.invalidateQueries({ queryKey: ['managed-announcements', props.scope] })
  await live.refresh()
}

async function save() {
  if (!form.title.trim()) return message.warning('请填写标题')
  if (!linkValid.value) return message.warning('链接要以 / 开头（站内页面）或以 http(s):// 开头')
  if (form.audience === 'members' && !form.user_ids.length) return message.warning('请选择要发给哪些成员')
  saving.value = true
  try {
    await saveAnnouncement(props.scope, props.workspaceId, payload(), editing.value?.id)
    message.success(editing.value ? '公告已更新' : '公告已发布')
    open.value = false
    await refreshAll()
  } catch (error) {
    message.error(errorText(error, '保存失败'))
  } finally {
    saving.value = false
  }
}

async function endNow(item: ManagedAnnouncement) {
  try {
    await saveAnnouncement(
      props.scope,
      props.workspaceId,
      {
        title: item.title,
        body: item.body,
        level: item.level,
        display: item.display,
        link: item.link,
        link_label: item.link_label,
        pinned: item.pinned,
        starts_at: item.starts_at,
        ends_at: new Date().toISOString(),
        min_role: item.min_role,
        user_ids: item.user_ids,
      },
      item.id,
    )
    message.success('公告已结束，不再显示')
    await refreshAll()
  } catch (error) {
    message.error(errorText(error, '操作失败'))
  }
}

function withdraw(item: ManagedAnnouncement) {
  dialog.warning({
    title: '撤回公告',
    content: `撤回「${item.title}」后，所有人都看不到它，已读记录一并删除。`,
    positiveText: '撤回',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await deleteAnnouncement(props.scope, props.workspaceId, item.id)
        message.success('公告已撤回')
        await refreshAll()
      } catch (error) {
        message.error(errorText(error, '撤回失败'))
      }
    },
  })
}

onMounted(() => {
  if (route.query.new) {
    create()
    void router.replace({ query: { ...route.query, new: undefined } })
  }
})
</script>

<template>
  <div class="manager">
    <NCard size="small">
      <div class="head">
        <p class="tp-muted intro">
          <template v-if="scope === 'system'">系统公告发给这台服务器上的所有用户，在每个工作区都能看到。适合停机维护、版本更新、使用规范。</template>
          <template v-else>公告发给这个工作区的成员：全体、某个角色以上，或者指定的几个人。可以预约开始时间、设置到期自动结束。</template>
        </p>
        <NButton type="primary" data-testid="announcement-new" @click="create">
          <template #icon><IconPlus :size="18" /></template>
          发布公告
        </NButton>
      </div>
    </NCard>

    <NSkeleton v-if="list.isPending.value" text :repeat="4" />
    <NEmpty v-else-if="!list.data.value?.length" description="还没有发布过公告" class="empty">
      <template #icon><IconSpeakerphone /></template>
    </NEmpty>
    <NCard v-for="item in list.data.value ?? []" v-else :key="item.id" size="small" data-testid="managed-announcement">
      <div class="item">
        <div class="main">
          <div class="title">
            <IconPin v-if="item.pinned" :size="15" class="pin" aria-label="置顶" />
            <strong>{{ item.title }}</strong>
            <NTag size="small" :type="ANNOUNCEMENT_STATUS[item.status].tone" :bordered="false">
              {{ ANNOUNCEMENT_STATUS[item.status].label }}
            </NTag>
            <NTag size="small" :bordered="false">{{ DISPLAYS[item.display].label }}</NTag>
            <NTag v-if="item.level !== 'info'" size="small" :type="LEVELS[item.level].tone" :bordered="false">
              {{ LEVELS[item.level].label }}
            </NTag>
          </div>
          <p v-if="item.body" class="body">{{ item.body }}</p>
          <p class="tp-muted meta">
            {{ item.audience_label }} · {{ item.author_name }} · {{ formatDateTime(item.starts_at) }}
            <template v-if="item.ends_at"> 至 {{ formatDateTime(item.ends_at) }}</template>
            · 已读 {{ item.read_count }} 人
          </p>
        </div>
        <div class="actions">
          <NButton size="small" secondary @click="edit(item)">编辑</NButton>
          <NButton v-if="item.status === 'active'" size="small" secondary @click="endNow(item)">立即结束</NButton>
          <NButton size="small" quaternary type="error" @click="withdraw(item)">撤回</NButton>
        </div>
      </div>
    </NCard>

    <NModal
      v-model:show="open"
      preset="card"
      :title="editing ? '编辑公告' : scope === 'system' ? '发布系统公告' : '发布公告'"
      style="width: min(640px, 94vw)"
      :mask-closable="false"
      data-testid="announcement-form"
    >
      <NForm label-placement="top" @submit.prevent="save">
        <NFormItem label="标题" required>
          <NInput v-model:value="form.title" maxlength="120" show-count placeholder="例如：周五 22:00 停机维护" :input-props="{ name: 'title' }" />
        </NFormItem>
        <NFormItem label="内容">
          <NInput
            v-model:value="form.body"
            type="textarea"
            maxlength="5000"
            show-count
            :autosize="{ minRows: 4, maxRows: 12 }"
            placeholder="纯文本，保留换行。"
            :input-props="{ name: 'body' }"
          />
        </NFormItem>
        <NFormItem label="级别">
          <NRadioGroup v-model:value="form.level">
            <NRadioButton v-for="(l, key) in LEVELS" :key="key" :value="key">{{ l.label }}</NRadioButton>
          </NRadioGroup>
        </NFormItem>
        <NFormItem label="展示方式" :feedback="DISPLAYS[form.display].hint">
          <NRadioGroup v-model:value="form.display" name="display">
            <NRadioButton v-for="(d, key) in DISPLAYS" :key="key" :value="key">{{ d.label }}</NRadioButton>
          </NRadioGroup>
        </NFormItem>
        <NFormItem v-if="scope === 'workspace'" label="发给">
          <div class="audience">
            <NRadioGroup v-model:value="form.audience">
              <NRadioButton value="all">全体成员</NRadioButton>
              <NRadioButton value="role">某个角色以上</NRadioButton>
              <NRadioButton value="members">指定成员</NRadioButton>
            </NRadioGroup>
            <NSelect v-if="form.audience === 'role'" v-model:value="form.min_role" :options="roleOptions" />
            <NSelect
              v-if="form.audience === 'members'"
              v-model:value="form.user_ids"
              :options="memberOptions"
              multiple
              filterable
              placeholder="选择成员"
              :loading="members.isPending.value"
            />
          </div>
        </NFormItem>
        <div class="grid">
          <NFormItem label="链接（可选）" :validation-status="linkValid ? undefined : 'error'" :feedback="linkValid ? '站内页面以 / 开头，外部网页以 https:// 开头' : '链接格式不对'">
            <NInput v-model:value="form.link" placeholder="/w/…/publish 或 https://…" name="link" />
          </NFormItem>
          <NFormItem label="链接文字">
            <NInput v-model:value="form.link_label" maxlength="40" placeholder="查看详情" :disabled="!form.link" />
          </NFormItem>
          <NFormItem label="开始时间" feedback="不填就是立即发布">
            <NDatePicker v-model:value="form.starts" type="datetime" clearable placeholder="立即" style="width: 100%" />
          </NFormItem>
          <NFormItem label="结束时间" feedback="不填就一直显示，直到手动结束">
            <NDatePicker v-model:value="form.ends" type="datetime" clearable placeholder="不结束" style="width: 100%" />
          </NFormItem>
        </div>
        <NFormItem label="置顶" :show-feedback="false">
          <NSwitch v-model:value="form.pinned" />
        </NFormItem>
        <NAlert v-if="form.display === 'popup'" type="info" :bordered="false" class="hint">
          每个人打开 ThingPrism 时都会弹出这条公告，点「知道了」才会关闭。只用于必须知道的事。
        </NAlert>
      </NForm>
      <template #footer>
        <div class="footer">
          <NButton @click="open = false">取消</NButton>
          <NButton type="primary" :loading="saving" data-testid="announcement-save" @click="save">
            {{ editing ? '保存' : '发布' }}
          </NButton>
        </div>
      </template>
    </NModal>
  </div>
</template>

<style scoped>
.manager {
  display: grid;
  gap: 12px;
  max-width: 860px;
}

.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.intro {
  margin: 0;
  font-size: 13px;
}

.empty {
  padding: 40px 0;
}

.item {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.main {
  display: grid;
  gap: 6px;
  min-width: 0;
}

.title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.pin {
  color: var(--tp-primary);
}

.body {
  margin: 0;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  white-space: pre-line;
  font-size: 13px;
}

.meta {
  margin: 0;
  font-size: 12px;
}

.actions {
  display: flex;
  flex: none;
  gap: 6px;
}

.audience {
  display: grid;
  gap: 8px;
  width: 100%;
}

.grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: 16px;
}

.hint {
  margin-top: 4px;
}

.footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

@media (max-width: 640px) {
  .item {
    flex-direction: column;
  }

  .grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
