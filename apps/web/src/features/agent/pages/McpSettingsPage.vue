<script setup lang="ts">
import { IconCopy, IconKey } from '@tabler/icons-vue'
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
  NRadio,
  NRadioGroup,
  NSelect,
  NTabPane,
  NTabs,
  NTag,
  useDialog,
  useMessage,
} from 'naive-ui'
import { computed, ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { ApiError } from '@/shared/api/client'
import { formatDateTime, formatTime } from '@/shared/lib/format'
import { copyText } from '@/shared/lib/clipboard'

import {
  ACCESS,
  createAccessToken,
  revokeAccessToken,
  useAccessTokens,
  useMcpInfo,
  useTools,
  type Access,
  type AccessToken,
  type AccessTokenCreated,
  type ToolInfo,
} from '../api'

/**
 * MCP: AI clients (Claude Code, Claude Desktop, Cursor…) use ThingPrism's tools with a personal
 * access token. A token never does more than its owner's role, and its access level caps it further.
 */
const { workspaceId, isAdmin } = useWorkspace()
const message = useMessage()
const dialog = useDialog()
const queryClient = useQueryClient()
const info = useMcpInfo(workspaceId)
const tokens = useAccessTokens(workspaceId)
const tools = useTools(workspaceId)

const endpoint = computed(() => (info.data.value ? `${window.location.origin}${info.data.value.path}` : ''))

const name = ref('')
const access = ref<Access>('read')
/** Days; 0 is 永不过期. */
const expires = ref(90)
const EXPIRY = [
  { label: '30 天', value: 30 },
  { label: '90 天', value: 90 },
  { label: '1 年', value: 365 },
  { label: '永不过期', value: 0 },
]
const creating = ref(false)
const created = ref<AccessTokenCreated | null>(null)

async function create() {
  if (!name.value.trim()) {
    message.warning('给令牌起个名字，比如「Claude Desktop」')
    return
  }
  creating.value = true
  try {
    created.value = await createAccessToken(workspaceId.value, {
      name: name.value.trim(),
      access: access.value,
      expires_in_days: expires.value || null,
    })
    name.value = ''
    await queryClient.invalidateQueries({ queryKey: ['access-tokens', workspaceId.value] })
  } catch (error) {
    message.error(error instanceof ApiError ? error.message : '创建失败')
  } finally {
    creating.value = false
  }
}

function revoke(t: AccessToken) {
  dialog.warning({
    title: `撤销「${t.name}」？`,
    content: '使用这个令牌的客户端会立刻失去访问权限。',
    positiveText: '撤销',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await revokeAccessToken(workspaceId.value, t.id)
        await queryClient.invalidateQueries({ queryKey: ['access-tokens', workspaceId.value] })
      } catch (error) {
        message.error(error instanceof ApiError ? error.message : '撤销失败')
      }
    },
  })
}

async function copy(text: string) {
  if (await copyText(text)) message.success('已复制')
  else message.error('复制失败，请手动选中文字复制')
}

/** Ready-to-paste client settings; the token is filled in only right after it is created. */
function snippets(token: string) {
  const url = endpoint.value
  return [
    {
      key: 'claude-code',
      label: 'Claude Code',
      hint: '在终端运行：',
      text: `claude mcp add --transport http thingprism ${url} --header "Authorization: Bearer ${token}"`,
    },
    {
      key: 'cursor',
      label: 'Cursor',
      hint: '写入 ~/.cursor/mcp.json（或项目里的 .cursor/mcp.json）：',
      text: JSON.stringify({ mcpServers: { thingprism: { url, headers: { Authorization: `Bearer ${token}` } } } }, null, 2),
    },
    {
      key: 'claude-desktop',
      label: 'Claude Desktop',
      hint: '写入 claude_desktop_config.json（需要 Node.js，通过 mcp-remote 连接）：',
      text: JSON.stringify(
        {
          mcpServers: {
            thingprism: {
              command: 'npx',
              args: ['-y', 'mcp-remote', url, '--header', 'Authorization:${AUTH}'],
              env: { AUTH: `Bearer ${token}` },
            },
          },
        },
        null,
        2,
      ),
    },
    {
      key: 'other',
      label: '其他客户端',
      hint: '支持 Streamable HTTP 的 MCP 客户端，填写地址和请求头：',
      text: `地址：${url}\n请求头：Authorization: Bearer ${token}`,
    },
  ]
}

const RISK_ORDER: ToolInfo['risk'][] = ['read', 'write', 'publish']
const RISK_TONE = { read: 'success', write: 'info', publish: 'warning' } as const
const toolGroups = computed(() =>
  RISK_ORDER.map((risk) => ({ risk, tools: (tools.data.value ?? []).filter((t) => t.risk === risk) })).filter((g) => g.tools.length),
)
const accessLabel = (value: Access) => ACCESS.find((a) => a.value === value)?.label ?? value
</script>

<template>
  <div class="mcp">
    <NCard title="连接地址" size="small">
      <p class="tp-muted intro">
        ThingPrism 提供 MCP 服务（Streamable HTTP）。AI 客户端用访问令牌连接后，可以查看作品和发布、写平台稿建议、安排发布，权限不超过你在这个工作区的角色。
      </p>
      <div class="endpoint">
        <code data-testid="mcp-endpoint">{{ endpoint }}</code>
        <NButton size="small" quaternary :disabled="!endpoint" @click="copy(endpoint)">
          <template #icon><IconCopy :size="14" /></template>
          复制
        </NButton>
      </div>
    </NCard>

    <NCard title="新建访问令牌" size="small">
      <NForm label-placement="top" @submit.prevent="create">
        <div class="row">
          <NFormItem label="名称" class="grow">
            <NInput v-model:value="name" maxlength="80" placeholder="例如：我的 Claude Desktop" data-testid="token-name" />
          </NFormItem>
          <NFormItem label="有效期">
            <NSelect v-model:value="expires" :options="EXPIRY" class="expiry" />
          </NFormItem>
        </div>
        <NFormItem label="权限">
          <NRadioGroup v-model:value="access" class="access">
            <NRadio v-for="a in ACCESS" :key="a.value" :value="a.value" :data-testid="`token-access-${a.value}`">
              <strong>{{ a.label }}</strong>
              <span class="tp-muted small"> — {{ a.hint }}</span>
            </NRadio>
          </NRadioGroup>
        </NFormItem>
        <NButton type="primary" attr-type="submit" :loading="creating" data-testid="token-create">
          <template #icon><IconKey :size="16" /></template>
          创建令牌
        </NButton>
      </NForm>
    </NCard>

    <NCard :title="isAdmin ? '工作区的访问令牌' : '我的访问令牌'" size="small" :content-style="{ padding: 0 }">
      <ul v-if="tokens.data.value?.length" class="tokens">
        <li v-for="t in tokens.data.value" :key="t.id" data-testid="token-row" :data-active="t.active">
          <div class="main">
            <strong>{{ t.name }}</strong>
            <span class="tp-muted small">
              <code>{{ t.hint }}</code>
              <template v-if="isAdmin"> · {{ t.user_name }}</template>
              · {{ t.last_used_at ? `${formatTime(t.last_used_at)}使用过` : '还没用过' }}
              · {{ t.expires_at ? `${formatDateTime(t.expires_at)} 过期` : '永不过期' }}
            </span>
          </div>
          <NTag size="small" :bordered="false" :type="t.access === 'publish' ? 'warning' : 'default'">{{ t.access_label }}</NTag>
          <NTag v-if="!t.active" size="small" :bordered="false">{{ t.revoked_at ? '已撤销' : '已过期' }}</NTag>
          <NButton v-else size="small" quaternary type="error" data-testid="token-revoke" @click="revoke(t)">撤销</NButton>
        </li>
      </ul>
      <NEmpty v-else-if="!tokens.isLoading.value" description="还没有访问令牌" class="empty" />
    </NCard>

    <NCard title="可用的工具" size="small">
      <p class="tp-muted small intro">
        这些也是「AI 任务」使用的工具。令牌的权限决定客户端能看到哪些；发布类工具会改变线上内容，客户端调用前应向你确认。
      </p>
      <div v-for="g in toolGroups" :key="g.risk" class="group">
        <NTag :type="RISK_TONE[g.risk]" size="small" :bordered="false">{{ g.tools[0]!.risk_label }}</NTag>
        <ul class="tools">
          <li v-for="t in g.tools" :key="t.name">
            <code>{{ t.name }}</code>
            <span>{{ t.title }}</span>
            <span class="tp-muted small">{{ t.description }}</span>
          </li>
        </ul>
      </div>
    </NCard>

    <NModal
      :show="!!created"
      preset="card"
      title="令牌已创建"
      style="width: min(720px, 94vw)"
      :mask-closable="false"
      data-testid="token-created"
      @update:show="(v: boolean) => !v && (created = null)"
    >
      <template v-if="created">
        <NAlert type="warning" :bordered="false" class="block">
          令牌只显示这一次，关闭后无法再查看。请妥善保存，不要发给别人；泄露后立即撤销。
        </NAlert>
        <div class="endpoint">
          <code data-testid="token-value">{{ created.token }}</code>
          <NButton size="small" @click="copy(created.token)">
            <template #icon><IconCopy :size="14" /></template>
            复制令牌
          </NButton>
        </div>
        <p class="tp-muted small">权限：{{ accessLabel(created.access) }}。把下面的配置粘贴到你的客户端：</p>
        <NTabs type="line" size="small">
          <NTabPane v-for="s in snippets(created.token)" :key="s.key" :name="s.key" :tab="s.label">
            <div class="snippet-head">
              <span class="tp-muted small">{{ s.hint }}</span>
              <NButton size="small" quaternary @click="copy(s.text)">
                <template #icon><IconCopy :size="14" /></template>
                复制
              </NButton>
            </div>
            <pre class="snippet">{{ s.text }}</pre>
          </NTabPane>
        </NTabs>
        <div class="footer">
          <NButton type="primary" @click="created = null">我已保存</NButton>
        </div>
      </template>
    </NModal>
  </div>
</template>

<style scoped>
.mcp {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
}

.intro {
  margin: 0 0 12px;
  font-size: 13px;
}

.small {
  font-size: 12px;
}

.endpoint {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.endpoint code {
  flex: 1;
  min-width: 0;
  padding: 8px 12px;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
  word-break: break-all;
}

.row {
  display: flex;
  flex-wrap: wrap;
  gap: 0 16px;
}

.grow {
  flex: 1;
  min-width: 220px;
}

.expiry {
  width: 140px;
}

.access {
  display: grid;
  gap: 8px;
}

.tokens,
.tools {
  list-style: none;
  margin: 0;
  padding: 0;
}

.tokens li {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 16px;
}

.tokens li + li {
  border-top: 1px solid var(--tp-border);
}

.main {
  display: grid;
  flex: 1;
  gap: 2px;
  min-width: 0;
}

.group + .group {
  margin-top: 14px;
}

.tools {
  display: grid;
  gap: 6px;
  margin-top: 8px;
}

.tools li {
  display: grid;
  grid-template-columns: 170px 110px 1fr;
  gap: 8px;
  font-size: 13px;
}

.block {
  margin-bottom: 12px;
}

.snippet-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: 8px 0 6px;
}

.snippet {
  margin: 0;
  padding: 12px 14px;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
  font-size: 12px;
  white-space: pre-wrap;
  word-break: break-all;
}

.footer {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.empty {
  padding: 24px 0;
}
</style>
