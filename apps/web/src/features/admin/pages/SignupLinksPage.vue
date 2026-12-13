<script setup lang="ts">
import { IconCopy, IconPlus } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import {
  NAlert,
  NButton,
  NCard,
  NEmpty,
  NForm,
  NFormItem,
  NInput,
  NInputNumber,
  NModal,
  NPopconfirm,
  NResult,
  NSelect,
  NTag,
  useMessage,
} from 'naive-ui'
import { computed, reactive, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import { useSession } from '@/app/auth/session'
import { platformAtLeast } from '@/app/navigation'
import { ApiError } from '@/shared/api/client'
import { formatDateTime } from '@/shared/lib/format'
import { copyText } from '@/shared/lib/clipboard'

import { createSignupLink, revokeSignupLink, signupUrl, useSignupLinks, useSystem, type SignupLink } from '../api'

/**
 * Sign-up links: hand one out (in a channel, at an event, inside an app) and people sign up with it
 * while registration is by link only; while it is open, a link lets them in without waiting for
 * approval. Each link can be limited in uses and time, and revoked.
 */
const session = useSession()
const route = useRoute()
const message = useMessage()
const queryClient = useQueryClient()
const isAdmin = computed(() => platformAtLeast(session.user?.platform_role, 'admin'))
const links = useSignupLinks()
const system = useSystem()
const mode = computed(() => system.data.value?.registration.mode)
const base = computed(() => system.data.value?.public_url ?? globalThis.location.origin)

const STATUS: Record<SignupLink['status'], { label: string; type: 'success' | 'default' | 'warning' | 'error' }> = {
  active: { label: '可用', type: 'success' },
  used_up: { label: '已用完', type: 'default' },
  expired: { label: '已过期', type: 'warning' },
  revoked: { label: '已作废', type: 'error' },
}

const DAYS = [
  { value: 7, label: '7 天' },
  { value: 30, label: '30 天' },
  { value: 90, label: '90 天' },
  { value: 0, label: '不过期' },
]

function fail(error: unknown, fallback: string) {
  message.error(error instanceof ApiError ? error.message : fallback)
}

async function copy(text: string, what: string) {
  if (await copyText(text)) message.success(`已复制${what}`)
  else message.error('复制失败，请手动选择复制')
}

// ---------------------------------------------------------------- new link

const creating = ref(false)
const form = reactive({ note: '', max_uses: null as number | null, days: 30 })
const saving = ref(false)

function openCreate() {
  Object.assign(form, { note: '', max_uses: null, days: 30 })
  creating.value = true
}

async function save() {
  saving.value = true
  try {
    const made = await createSignupLink({ note: form.note.trim(), max_uses: form.max_uses, days: form.days || null })
    creating.value = false
    await queryClient.invalidateQueries({ queryKey: ['admin-signup-links'] })
    if (made.code) await copy(signupUrl(made.code, base.value), '注册链接')
  } catch (error) {
    fail(error, '创建失败')
  } finally {
    saving.value = false
  }
}

const busy = ref<string | null>(null)
async function revoke(link: SignupLink) {
  busy.value = link.id
  try {
    await revokeSignupLink(link.id)
    await queryClient.invalidateQueries({ queryKey: ['admin-signup-links'] })
    message.success('已作废，这个链接和注册码不能再用于注册')
  } catch (error) {
    fail(error, '操作失败')
  } finally {
    busy.value = null
  }
}

function uses(link: SignupLink) {
  return link.max_uses ? `已注册 ${link.used_count} / ${link.max_uses} 人` : `已注册 ${link.used_count} 人`
}
</script>

<template>
  <NResult v-if="!isAdmin" status="403" title="需要平台管理员权限" description="只有平台管理员可以管理注册链接。" />
  <NCard v-else title="注册链接" size="small">
    <template #header-extra>
      <NButton type="primary" size="small" @click="openCreate">
        <template #icon><IconPlus :size="16" /></template>
        新建注册链接
      </NButton>
    </template>
    <NAlert v-if="mode === 'closed'" type="warning" :bordered="false" class="alert">
      当前不开放注册，注册链接暂时不能用。在
      <RouterLink :to="{ name: 'settings-registration', params: route.params }">注册与登录</RouterLink>
      里改为「凭注册链接」或「开放注册」后生效。
    </NAlert>
    <p v-else class="tp-muted intro">
      {{
        mode === 'invite'
          ? '只有拿到注册链接或注册码的人才能注册，注册后直接可用。'
          : '现在任何人都能注册；通过注册链接注册的人不用等待审核。'
      }}
      每个新用户会得到自己的工作区，开通的功能按「工作区与功能」里的默认设置。
    </p>
    <NEmpty v-if="links.isSuccess.value && !links.data.value?.length" description="还没有注册链接" />
    <ul class="links">
      <li v-for="link in links.data.value ?? []" :key="link.id" class="link" data-testid="signup-link-row">
        <div class="info">
          <div class="line">
            <code v-if="link.code" class="code">{{ link.code }}</code>
            <span v-else class="tp-muted" title="服务器密钥更换后无法再读出注册码，可以作废后重新生成">注册码无法显示</span>
            <NTag size="small" :type="STATUS[link.status].type" :bordered="false">{{ STATUS[link.status].label }}</NTag>
            <strong v-if="link.note">{{ link.note }}</strong>
          </div>
          <div class="small tp-muted">
            {{ uses(link) }} ·
            {{ link.expires_at ? `${formatDateTime(link.expires_at)} 过期` : '不过期' }} ·
            {{ link.created_by_name ?? '已删除的用户' }} 创建于 {{ formatDateTime(link.created_at) }}
          </div>
        </div>
        <div v-if="link.status === 'active'" class="ops">
          <template v-if="link.code">
            <NButton size="small" secondary @click="copy(signupUrl(link.code!, base), '注册链接')">
              <template #icon><IconCopy :size="16" /></template>
              复制链接
            </NButton>
            <NButton size="small" quaternary @click="copy(link.code!, '注册码')">复制注册码</NButton>
          </template>
          <NPopconfirm @positive-click="revoke(link)">
            <template #trigger><NButton size="small" quaternary :loading="busy === link.id">作废</NButton></template>
            作废后这个链接和注册码不能再用于注册。已经注册的用户不受影响。
          </NPopconfirm>
        </div>
      </li>
    </ul>
  </NCard>

  <NModal
    :show="creating"
    preset="card"
    title="新建注册链接"
    style="width: min(520px, 94vw)"
    @update:show="(show: boolean) => (creating = show)"
  >
    <NForm label-placement="top">
      <NFormItem label="备注" feedback="发给谁、在哪里发，只有管理员能看到">
        <NInput v-model:value="form.note" maxlength="80" placeholder="例如：内测群、某次活动" :input-props="{ 'aria-label': '备注' }" />
      </NFormItem>
      <div class="pair">
        <NFormItem label="最多注册人数">
          <NInputNumber v-model:value="form.max_uses" :min="1" :max="100000" clearable placeholder="不限" aria-label="最多注册人数" />
        </NFormItem>
        <NFormItem label="有效期">
          <NSelect v-model:value="form.days" :options="DAYS" aria-label="有效期" />
        </NFormItem>
      </div>
    </NForm>
    <template #footer>
      <div class="footer">
        <NButton secondary @click="creating = false">取消</NButton>
        <NButton type="primary" :loading="saving" @click="save">创建并复制链接</NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.intro {
  margin: 0 0 12px;
  font-size: 13px;
  line-height: 1.7;
}

.alert {
  margin-bottom: 12px;
}

.links {
  margin: 0;
  padding: 0;
  list-style: none;
}

.link {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 0;
  border-top: 1px solid var(--tp-border);
}

.link:first-child {
  border-top: 0;
}

.info {
  min-width: 0;
}

.line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.code {
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 0.04em;
}

.small {
  font-size: 12px;
  overflow-wrap: anywhere;
}

.ops {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;
}

.footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
