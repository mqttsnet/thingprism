<script setup lang="ts">
import { IconCopy, IconPlus } from '@tabler/icons-vue'
import { NAlert, NButton, NCard, NEmpty, NInput, NModal, NSpin, NTag, useDialog, useMessage } from 'naive-ui'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { BUILD_VERSION } from '@/app/about'
import { useWorkspace } from '@/app/useWorkspace'
import { usePlatforms } from '@/features/variants/api'
import { errorText } from '@/shared/api/client'
import { server } from '@/shared/api/server'
import { formatTime } from '@/shared/lib/format'
import PageHeader from '@/shared/ui/PageHeader.vue'
import { copyText } from '@/shared/lib/clipboard'

import { createRunner, deleteRunner, renameRunner, resetRunnerToken, useRefreshAccounts, useRunners, type Runner } from '../api'

/**
 * Runners: the machines that run account browsers. Personal mode has one on this computer; a team
 * adds the computers that should run browsers (one token each, shown once).
 */
const { workspaceId, workspace, isAdmin } = useWorkspace()
const message = useMessage()
const dialog = useDialog()
const refresh = useRefreshAccounts()
const runners = useRunners(workspaceId)
const platforms = usePlatforms(workspaceId)
const items = computed(() => runners.data.value ?? [])

const naming = ref<{ runner: Runner | null; name: string } | null>(null)
const token = ref<{ name: string; token: string } | null>(null)
const busy = ref(false)

const serverUrl = location.origin
/** This page was opened at a loopback address, which other computers and containers cannot reach. */
const loopback = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname) || location.hostname.endsWith('.localhost')
const command = computed(() => (token.value ? `thingprism runner --server ${serverUrl} --token ${token.value.token}` : ''))
const dockerCommand = computed(() =>
  token.value
    ? `docker run -d --name thingprism-runner --restart unless-stopped -v thingprism-runner:/data mqttsnet/thingprism:latest thingprism runner --server ${serverUrl} --token ${token.value.token}`
    : '',
)

/** Runners are updated apart from the server and have to run the same version (runner protocol). */
const serverVersion = computed(() => server.version ?? BUILD_VERSION)
const { t } = useI18n()
function outdated(runner: Runner) {
  return runner.kind === 'remote' && !!runner.version && runner.version !== serverVersion.value
}

function platformNames(ids: string[]) {
  return ids.map((id) => platforms.data.value?.find((p) => p.id === id)?.name ?? id).join('、')
}

async function saveName() {
  if (!naming.value) return
  busy.value = true
  try {
    const { runner, name } = naming.value
    if (runner) {
      await renameRunner(workspaceId.value, runner.id, name.trim())
    } else {
      const created = await createRunner(workspaceId.value, name.trim())
      token.value = { name: created.name, token: created.token }
    }
    naming.value = null
    await refresh()
  } catch (error) {
    message.error(errorText(error, '保存失败'))
  } finally {
    busy.value = false
  }
}

function reset(runner: Runner) {
  dialog.warning({
    title: `更换「${runner.name}」的令牌？`,
    content: '旧令牌立即失效，那台电脑上的执行节点需要用新令牌重新启动。',
    positiveText: '更换',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        const created = await resetRunnerToken(workspaceId.value, runner.id)
        token.value = { name: created.name, token: created.token }
      } catch (error) {
        message.error(errorText(error, '更换失败'))
      }
    },
  })
}

function remove(runner: Runner) {
  dialog.warning({
    title: `移除执行节点「${runner.name}」？`,
    content: runner.environments
      ? `上面有 ${runner.environments} 个账号的浏览器。移除后这些账号需要换到别的节点并重新登录。`
      : '移除后它的令牌失效。',
    positiveText: '移除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await deleteRunner(workspaceId.value, runner.id)
        await refresh()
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
</script>

<template>
  <PageHeader
    title="执行节点"
    :trail="[workspace?.name ?? '', '账号与环境']"
    description="执行节点运行账号的浏览器并完成发布。「本机」随服务一起运行；团队可以把浏览器放在办公室或家里的电脑上，用令牌连回来。"
  >
    <template v-if="isAdmin" #actions>
      <NButton type="primary" @click="naming = { runner: null, name: '' }">
        <template #icon><IconPlus :size="16" /></template>
        添加执行节点
      </NButton>
    </template>
  </PageHeader>
  <NCard>
    <NSpin :show="runners.isPending.value">
      <NEmpty v-if="runners.isSuccess.value && !items.length" description="还没有执行节点" />
      <div v-else class="list">
        <div v-for="r in items" :key="r.id" class="runner" data-testid="runner-row">
          <div class="main">
            <span class="dot" :class="r.online ? 'on' : 'off'" />
            <strong>{{ r.name }}</strong>
            <NTag size="tiny" :bordered="false">{{ r.kind === 'embedded' ? '本机' : '远程' }}</NTag>
            <NTag v-if="r.online" type="success" size="tiny" round>在线</NTag>
            <NTag v-else size="tiny" round>离线</NTag>
            <NTag v-if="outdated(r)" type="warning" size="tiny" round data-testid="runner-outdated">{{ t('runners.outdated.tag') }}</NTag>
          </div>
          <div class="tp-muted small">
            {{ r.browser ?? '没有检测到浏览器' }}
            <template v-if="r.version"> · 版本 {{ r.version }}</template>
            · {{ r.environments }} 个账号
            <template v-if="r.last_seen_at"> · {{ formatTime(r.last_seen_at) }}联系过</template>
          </div>
          <div v-if="r.platforms.length" class="tp-muted small">支持：{{ platformNames(r.platforms) }}</div>
          <NAlert v-if="outdated(r)" type="warning" :show-icon="false" class="small">
            <i18n-t keypath="runners.outdated.text" scope="global">
              <template #runner>{{ r.version }}</template>
              <template #server>{{ serverVersion }}</template>
              <template #pull><code>docker pull mqttsnet/thingprism:latest</code></template>
            </i18n-t>
          </NAlert>
          <NAlert v-if="r.online && !r.browser" type="warning" :show-icon="false" class="small">
            这台机器上没有找到浏览器。在它上面运行 <code>playwright install --with-deps --no-shell chromium</code> 后重启执行节点。
          </NAlert>
          <div v-if="isAdmin" class="ops">
            <NButton size="tiny" quaternary @click="naming = { runner: r, name: r.name }">改名</NButton>
            <template v-if="r.kind === 'remote'">
              <NButton size="tiny" quaternary @click="reset(r)">更换令牌</NButton>
              <NButton size="tiny" quaternary type="error" @click="remove(r)">移除</NButton>
            </template>
          </div>
        </div>
      </div>
    </NSpin>
  </NCard>

  <NModal :show="!!naming" preset="card" :title="naming?.runner ? '执行节点改名' : '添加执行节点'" style="width: min(460px, 94vw)" @update:show="!$event && (naming = null)">
    <template v-if="naming">
      <NInput v-model:value="naming.name" maxlength="80" placeholder="例如：办公室 Mac mini" @keydown.enter="saveName" />
      <div class="actions">
        <NButton @click="naming = null">取消</NButton>
        <NButton type="primary" :loading="busy" :disabled="!naming.name.trim()" @click="saveName">{{ naming.runner ? '保存' : '添加' }}</NButton>
      </div>
    </template>
  </NModal>

  <NModal :show="!!token" preset="card" :title="`「${token?.name}」的连接令牌`" style="width: min(720px, 94vw)" :mask-closable="false" @update:show="!$event && (token = null)">
    <template v-if="token">
      <NAlert type="warning" :show-icon="false">令牌只显示这一次。关闭后需要时可以更换一个新的。</NAlert>
      <NAlert v-if="loopback" type="info" :show-icon="false" class="loopback" data-testid="runner-loopback">
        命令里的 <code>{{ serverUrl }}</code> 是这台电脑的本机地址，别的电脑和 Docker 容器连不上。运行前把 <code>--server</code> 换成这台服务器在局域网或公网上的地址，例如 <code>http://192.168.1.5:8736</code>。
      </NAlert>
      <p class="label">在要运行浏览器的电脑上执行（已安装 ThingPrism 服务端）：</p>
      <div class="code">
        <code data-testid="runner-command">{{ command }}</code>
        <NButton size="tiny" quaternary aria-label="复制命令" @click="copy(command)"><IconCopy :size="14" /></NButton>
      </div>
      <p class="label">或用 Docker：</p>
      <div class="code">
        <code>{{ dockerCommand }}</code>
        <NButton size="tiny" quaternary aria-label="复制 Docker 命令" @click="copy(dockerCommand)"><IconCopy :size="14" /></NButton>
      </div>
      <div class="actions">
        <NButton type="primary" @click="token = null">我已保存</NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.list {
  display: grid;
  gap: 10px;
}

.runner {
  display: grid;
  gap: 4px;
  padding: 10px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
}

.main {
  display: flex;
  align-items: center;
  gap: 8px;
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.dot.on {
  background: var(--tp-success);
}

.dot.off {
  background: var(--tp-text-muted);
}

.small {
  font-size: 12px;
}

.ops {
  display: flex;
  gap: 4px;
}

.loopback {
  margin-top: 8px;
}

.label {
  margin: 14px 0 6px;
  font-size: 13px;
}

.code {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 8px 10px;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
}

.code code {
  flex: 1;
  font-size: 12px;
  word-break: break-all;
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 16px;
}
</style>
