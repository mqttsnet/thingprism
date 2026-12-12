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
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import type { Role } from '@/app/navigation'
import { useMembers } from '@/features/members/api'
import { errorText } from '@/shared/api/client'
import { formatDateTimeIn } from '@/shared/lib/format'

import {
  ANNOUNCEMENT_TONE,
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
import { audienceText } from '../texts'

/**
 * Publish, edit, end and withdraw announcements: a workspace's (admins), or the whole server's
 * (super admins). Readers see them on the workbench, in the inbox, and as a banner or dialog.
 */
const props = defineProps<{ scope: AnnouncementScope; workspaceId: string }>()
const message = useMessage()
const { t, te, locale } = useI18n()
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

const roleOptions = computed(() =>
  (['owner', 'admin', 'operator', 'editor'] as Role[]).map((r) => ({
    label: t('notifications.manager.audience.role', { role: t(`notifications.roles.${r}`) }),
    value: r,
  })),
)
const memberOptions = computed(() =>
  (members.data.value ?? []).map((m) => ({
    label: t('notifications.manager.form.member', { name: m.display_name, email: m.email }),
    value: m.user_id,
  })),
)
const memberNames = computed(() => Object.fromEntries((members.data.value ?? []).map((m) => [m.user_id, m.display_name])))

/** Who it is for, who wrote it, when it shows, and how many read it. */
function meta(item: ManagedAnnouncement): string {
  const when = formatDateTimeIn(locale.value, item.starts_at)
  const until = item.ends_at ? t('notifications.until', { time: formatDateTimeIn(locale.value, item.ends_at) }) : ''
  return [
    audienceText({ t, te }, item, memberNames.value),
    item.author_name,
    until ? `${when} ${until}` : when,
    t('notifications.manager.readCount', { count: item.read_count }),
  ].join(' · ')
}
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
  if (!form.title.trim()) return message.warning(t('notifications.manager.needTitle'))
  if (!linkValid.value) return message.warning(t('notifications.manager.badLink'))
  if (form.audience === 'members' && !form.user_ids.length) return message.warning(t('notifications.manager.needMembers'))
  saving.value = true
  try {
    await saveAnnouncement(props.scope, props.workspaceId, payload(), editing.value?.id)
    message.success(editing.value ? t('notifications.manager.updated') : t('notifications.manager.published'))
    open.value = false
    await refreshAll()
  } catch (error) {
    message.error(errorText(error, t('notifications.manager.notSaved')))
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
    message.success(t('notifications.manager.ended'))
    await refreshAll()
  } catch (error) {
    message.error(errorText(error, t('notifications.manager.failed')))
  }
}

function withdraw(item: ManagedAnnouncement) {
  dialog.warning({
    title: t('notifications.manager.withdrawTitle'),
    content: t('notifications.manager.withdrawText', { title: item.title }),
    positiveText: t('notifications.manager.withdraw'),
    negativeText: t('notifications.manager.cancel'),
    onPositiveClick: async () => {
      try {
        await deleteAnnouncement(props.scope, props.workspaceId, item.id)
        message.success(t('notifications.manager.withdrawn'))
        await refreshAll()
      } catch (error) {
        message.error(errorText(error, t('notifications.manager.withdrawFailed')))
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
          {{ scope === 'system' ? t('notifications.manager.introSystem') : t('notifications.manager.introWorkspace') }}
        </p>
        <NButton type="primary" data-testid="announcement-new" @click="create">
          <template #icon><IconPlus :size="18" /></template>
          {{ t('notifications.publish') }}
        </NButton>
      </div>
    </NCard>

    <NSkeleton v-if="list.isPending.value" text :repeat="4" />
    <NEmpty v-else-if="!list.data.value?.length" :description="t('notifications.manager.empty')" class="empty">
      <template #icon><IconSpeakerphone /></template>
    </NEmpty>
    <NCard v-for="item in list.data.value ?? []" v-else :key="item.id" size="small" data-testid="managed-announcement">
      <div class="item">
        <div class="main">
          <div class="title">
            <IconPin v-if="item.pinned" :size="15" class="pin" :aria-label="t('notifications.pinned')" />
            <strong>{{ item.title }}</strong>
            <NTag size="small" :type="ANNOUNCEMENT_TONE[item.status]" :bordered="false">
              {{ t(`notifications.status.${item.status}`) }}
            </NTag>
            <NTag size="small" :bordered="false">{{ t(`notifications.displays.${item.display}.label`) }}</NTag>
            <NTag v-if="item.level !== 'info'" size="small" :type="item.level" :bordered="false">
              {{ t(`notifications.levels.${item.level}`) }}
            </NTag>
          </div>
          <p v-if="item.body" class="body">{{ item.body }}</p>
          <p class="tp-muted meta">{{ meta(item) }}</p>
        </div>
        <div class="actions">
          <NButton size="small" secondary @click="edit(item)">{{ t('notifications.manager.edit') }}</NButton>
          <NButton v-if="item.status === 'active'" size="small" secondary @click="endNow(item)">
            {{ t('notifications.manager.endNow') }}
          </NButton>
          <NButton size="small" quaternary type="error" @click="withdraw(item)">
            {{ t('notifications.manager.withdraw') }}
          </NButton>
        </div>
      </div>
    </NCard>

    <NModal
      v-model:show="open"
      preset="card"
      :title="editing ? t('notifications.manager.titleEdit') : scope === 'system' ? t('notifications.manager.titleNewSystem') : t('notifications.publish')"
      style="width: min(640px, 94vw)"
      :mask-closable="false"
      data-testid="announcement-form"
    >
      <NForm label-placement="top" @submit.prevent="save">
        <NFormItem :label="t('notifications.manager.form.title')" required>
          <NInput v-model:value="form.title" maxlength="120" show-count :placeholder="t('notifications.manager.form.titlePlaceholder')" :input-props="{ name: 'title' }" />
        </NFormItem>
        <NFormItem :label="t('notifications.manager.form.body')">
          <NInput
            v-model:value="form.body"
            type="textarea"
            maxlength="5000"
            show-count
            :autosize="{ minRows: 4, maxRows: 12 }"
            :placeholder="t('notifications.manager.form.bodyPlaceholder')"
            :input-props="{ name: 'body' }"
          />
        </NFormItem>
        <NFormItem :label="t('notifications.manager.form.level')">
          <NRadioGroup v-model:value="form.level">
            <NRadioButton v-for="l in LEVELS" :key="l" :value="l">{{ t(`notifications.levels.${l}`) }}</NRadioButton>
          </NRadioGroup>
        </NFormItem>
        <NFormItem :label="t('notifications.manager.form.display')" :feedback="t(`notifications.displays.${form.display}.hint`)">
          <NRadioGroup v-model:value="form.display" name="display">
            <NRadioButton v-for="d in DISPLAYS" :key="d" :value="d">{{ t(`notifications.displays.${d}.label`) }}</NRadioButton>
          </NRadioGroup>
        </NFormItem>
        <NFormItem v-if="scope === 'workspace'" :label="t('notifications.manager.form.audience')">
          <div class="audience">
            <NRadioGroup v-model:value="form.audience">
              <NRadioButton value="all">{{ t('notifications.manager.form.audienceAll') }}</NRadioButton>
              <NRadioButton value="role">{{ t('notifications.manager.form.audienceRole') }}</NRadioButton>
              <NRadioButton value="members">{{ t('notifications.manager.form.audienceMembers') }}</NRadioButton>
            </NRadioGroup>
            <NSelect v-if="form.audience === 'role'" v-model:value="form.min_role" :options="roleOptions" />
            <NSelect
              v-if="form.audience === 'members'"
              v-model:value="form.user_ids"
              :options="memberOptions"
              multiple
              filterable
              :placeholder="t('notifications.manager.form.pickMembers')"
              :loading="members.isPending.value"
            />
          </div>
        </NFormItem>
        <div class="grid">
          <NFormItem
            :label="t('notifications.manager.form.link')"
            :validation-status="linkValid ? undefined : 'error'"
            :feedback="linkValid ? t('notifications.manager.form.linkHint') : t('notifications.manager.form.linkInvalid')"
          >
            <NInput v-model:value="form.link" :placeholder="t('notifications.manager.form.linkPlaceholder')" name="link" />
          </NFormItem>
          <NFormItem :label="t('notifications.manager.form.linkLabel')">
            <NInput v-model:value="form.link_label" maxlength="40" :placeholder="t('notifications.viewDetails')" :disabled="!form.link" />
          </NFormItem>
          <NFormItem :label="t('notifications.manager.form.starts')" :feedback="t('notifications.manager.form.startsHint')">
            <NDatePicker v-model:value="form.starts" type="datetime" clearable :placeholder="t('notifications.manager.form.startsPlaceholder')" style="width: 100%" />
          </NFormItem>
          <NFormItem :label="t('notifications.manager.form.ends')" :feedback="t('notifications.manager.form.endsHint')">
            <NDatePicker v-model:value="form.ends" type="datetime" clearable :placeholder="t('notifications.manager.form.endsPlaceholder')" style="width: 100%" />
          </NFormItem>
        </div>
        <NFormItem :label="t('notifications.manager.form.pinned')" :show-feedback="false">
          <NSwitch v-model:value="form.pinned" />
        </NFormItem>
        <NAlert v-if="form.display === 'popup'" type="info" :bordered="false" class="hint">
          {{ t('notifications.manager.form.popupHint') }}
        </NAlert>
      </NForm>
      <template #footer>
        <div class="footer">
          <NButton @click="open = false">{{ t('notifications.manager.form.cancel') }}</NButton>
          <NButton type="primary" :loading="saving" data-testid="announcement-save" @click="save">
            {{ editing ? t('notifications.manager.form.save') : t('notifications.manager.form.publish') }}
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
