<script setup lang="ts">
import { IconCopy, IconExternalLink } from '@tabler/icons-vue'
import { useQueryClient } from '@tanstack/vue-query'
import { NAlert, NButton, NCard, NForm, NFormItem, NInput, NSpin, NTag, useDialog, useMessage } from 'naive-ui'
import { computed, reactive, ref, watch } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { platformById, usePlatforms } from '@/features/variants/api'
import PlatformBadge from '@/features/variants/components/PlatformBadge.vue'
import { errorText } from '@/shared/api/client'
import { copyText } from '@/shared/lib/clipboard'

import {
  deleteOfficialApp,
  redirectUri,
  saveChannelSettings,
  saveOfficialApp,
  useChannelSettings,
  useOfficialApps,
  type OfficialApp,
} from '../api'

/**
 * Platforms published through their official APIs. Each needs a developer app registered by the
 * workspace (client ID and secret) whose redirect URI is the callback shown here; members then
 * authorize their accounts on 平台账号. Bluesky needs nothing here: accounts use app passwords.
 */
const { workspaceId } = useWorkspace()
const message = useMessage()
const dialog = useDialog()
const queryClient = useQueryClient()
const apps = useOfficialApps(workspaceId)
const settings = useChannelSettings(workspaceId)
const platforms = usePlatforms(workspaceId)

const publicUrl = ref('')
watch(
  () => settings.data.value,
  (s) => (publicUrl.value = s?.public_url ?? ''),
  { immediate: true },
)
const callback = computed(() => redirectUri(settings.data.value))
const savingUrl = ref(false)

async function savePublicUrl() {
  savingUrl.value = true
  try {
    await saveChannelSettings(workspaceId.value, { public_url: publicUrl.value.trim() })
    await queryClient.invalidateQueries({ queryKey: ['channel-settings'] })
    message.success('已保存对外访问地址')
  } catch (error) {
    message.error(errorText(error, '保存失败，地址要以 http:// 或 https:// 开头'))
  } finally {
    savingUrl.value = false
  }
}

const ID_LABEL: Record<string, string> = {
  instagram: 'Instagram 应用编号（App ID）',
  facebook: '应用编号（App ID）',
  threads: 'Threads 应用编号（App ID）',
  tiktok: 'Client Key',
  youtube: 'OAuth 客户端 ID',
}
const SECRET_LABEL: Record<string, string> = {
  instagram: 'Instagram 应用密钥（App Secret）',
  facebook: '应用密钥（App Secret）',
  threads: 'Threads 应用密钥（App Secret）',
  youtube: 'OAuth 客户端密钥',
}

const editing = ref<string | null>(null)
const form = reactive({ client_id: '', client_secret: '' })
const saving = ref(false)

function edit(app: OfficialApp) {
  editing.value = app.platform
  form.client_id = app.client_id
  form.client_secret = ''
}

async function save(app: OfficialApp) {
  saving.value = true
  try {
    await saveOfficialApp(workspaceId.value, app.platform, {
      client_id: form.client_id.trim(),
      client_secret: form.client_secret.trim() || null,
    })
    await queryClient.invalidateQueries({ queryKey: ['official-apps'] })
    editing.value = null
    message.success(`已接入 ${app.name}。现在可以在「平台账号」里授权 ${app.name} 账号了`)
  } catch (error) {
    message.error(errorText(error, '保存失败'))
  } finally {
    saving.value = false
  }
}

function remove(app: OfficialApp) {
  dialog.warning({
    title: `移除 ${app.name} 开发者应用？`,
    content: '已授权的账号暂时还能发布，但授权过期后无法续期，也不能再授权新账号。',
    positiveText: '移除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await deleteOfficialApp(workspaceId.value, app.platform)
        await queryClient.invalidateQueries({ queryKey: ['official-apps'] })
      } catch (error) {
        message.error(errorText(error, '移除失败'))
      }
    },
  })
}

async function copy(text: string) {
  if (await copyText(text)) message.success('已复制')
  else message.error('复制失败，请手动选中文字复制')
}

const statusOf = (app: OfficialApp) =>
  app.auth === 'password'
    ? { label: '无需接入', tone: 'default' as const }
    : app.configured
      ? { label: '已接入', tone: 'success' as const }
      : { label: '未接入', tone: 'warning' as const }
const platformOf = (id: string) => platformById(platforms.data.value, id)
</script>

<template>
  <div class="official">
    <NCard title="对外访问地址" size="small">
      <p class="tp-muted intro">
        平台授权完成后跳回这里；Instagram、Threads 和 TikTok 图文还会从这个地址下载图片，所以它要能从公网访问（建议 https）。只在本机使用时可以留空，授权会回到当前浏览器的地址。
      </p>
      <NForm class="url-row" @submit.prevent="savePublicUrl">
        <NInput v-model:value="publicUrl" placeholder="https://thingprism.example.com" class="grow" data-testid="official-public-url" />
        <NButton type="primary" attr-type="submit" :loading="savingUrl" data-testid="official-public-save">保存</NButton>
      </NForm>
      <div class="endpoint">
        <span class="tp-muted label">回调地址</span>
        <code data-testid="official-callback">{{ callback }}</code>
        <NButton size="small" quaternary @click="copy(callback)">
          <template #icon><IconCopy :size="14" /></template>
          复制
        </NButton>
      </div>
      <p class="tp-muted small">在每个平台的开发者后台，把这个回调地址加入应用的 Redirect URI（回调地址）。</p>
    </NCard>

    <NCard title="平台" size="small">
      <NAlert type="info" :show-icon="false" class="notice">
        这些平台通过官方接口发布：不打开浏览器，也不需要执行节点和代理。每个平台要先注册自己的开发者应用并申请发布权限；未通过平台审核的应用，通常只能发布为仅自己可见或私享。
      </NAlert>
      <NSpin :show="apps.isPending.value">
        <ul class="apps">
          <li v-for="app in apps.data.value ?? []" :key="app.platform" data-testid="official-app" :data-platform="app.platform">
            <div class="head">
              <PlatformBadge :short="platformOf(app.platform)?.short ?? '?'" :name="app.name" />
              <NTag :type="statusOf(app).tone" size="small" round data-testid="official-app-status">{{ statusOf(app).label }}</NTag>
              <span class="spacer" />
              <a :href="app.console" target="_blank" rel="noopener noreferrer" class="console">
                {{ app.auth === 'password' ? '应用密码设置' : '开发者后台' }}
                <IconExternalLink :size="13" />
              </a>
            </div>
            <p class="tp-muted desc">{{ platformOf(app.platform)?.description }}</p>
            <p v-if="app.scopes.length" class="small scopes">
              <span class="tp-muted">需要的权限：</span>
              <code v-for="scope in app.scopes" :key="scope">{{ scope }}</code>
            </p>
            <p v-if="app.pulls_media" class="small tp-muted">需要对外访问地址：{{ app.name }} 从链接下载图片。</p>
            <p v-if="app.targets" class="small tp-muted">授权后，在账号上选择发布到哪个{{ app.targets }}。</p>

            <p v-if="app.auth === 'password'" class="small">
              不需要开发者应用。添加 {{ app.name }} 账号后，用应用密码连接（在 {{ app.name }} 的「设置 → 隐私与安全 → 应用密码」里创建），不要使用登录密码。
            </p>
            <div v-else-if="editing !== app.platform" class="summary">
              <span v-if="app.configured" class="small">
                <span class="tp-muted">{{ ID_LABEL[app.platform] ?? 'Client ID' }}：</span><code>{{ app.client_id }}</code>
                <span class="tp-muted"> · 密钥 {{ app.secret_hint }}</span>
              </span>
              <span class="spacer" />
              <NButton size="small" :type="app.configured ? 'default' : 'primary'" data-testid="official-app-edit" @click="edit(app)">
                {{ app.configured ? '修改' : '接入' }}
              </NButton>
              <NButton v-if="app.configured" size="small" quaternary @click="remove(app)">移除</NButton>
            </div>
            <NForm v-else label-placement="top" class="form" @submit.prevent="save(app)">
              <div class="row">
                <NFormItem :label="ID_LABEL[app.platform] ?? 'Client ID'" class="grow" required>
                  <NInput v-model:value="form.client_id" maxlength="255" data-testid="official-client-id" />
                </NFormItem>
                <NFormItem :label="SECRET_LABEL[app.platform] ?? 'Client Secret'" class="grow" :required="!app.configured">
                  <NInput
                    v-model:value="form.client_secret"
                    type="password"
                    show-password-on="click"
                    maxlength="500"
                    :placeholder="app.configured ? '留空则不修改' : ''"
                    data-testid="official-client-secret"
                  />
                </NFormItem>
              </div>
              <div class="actions">
                <NButton @click="editing = null">取消</NButton>
                <NButton
                  type="primary"
                  attr-type="submit"
                  :loading="saving"
                  :disabled="!form.client_id.trim() || (!app.configured && !form.client_secret.trim())"
                  data-testid="official-app-save"
                >
                  保存
                </NButton>
              </div>
            </NForm>
          </li>
        </ul>
      </NSpin>
    </NCard>
  </div>
</template>

<style scoped>
.official {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
}

.intro {
  margin: 0 0 12px;
  font-size: 13px;
}

.small {
  margin: 4px 0 0;
  font-size: 12px;
}

.url-row,
.summary,
.head,
.actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.grow {
  flex: 1;
  min-width: 220px;
}

.spacer {
  flex: 1;
}

.endpoint {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
}

.endpoint .label {
  flex: none;
  font-size: 13px;
}

.endpoint code {
  flex: 1;
  min-width: 0;
  padding: 6px 10px;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
  word-break: break-all;
}

.notice {
  margin-bottom: 12px;
}

.apps {
  display: grid;
  gap: 12px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.apps li {
  padding: 12px 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
}

.desc {
  margin: 6px 0 0;
  font-size: 13px;
}

.scopes code {
  margin-right: 6px;
}

code {
  font-size: 12px;
}

.console {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  font-size: 12px;
}

.summary {
  margin-top: 10px;
}

.form {
  margin-top: 10px;
}

.row {
  display: flex;
  flex-wrap: wrap;
  gap: 0 16px;
}

.actions {
  justify-content: flex-end;
}
</style>
