<script setup lang="ts">
import { IconCopy, IconDownload, IconExternalLink, IconRocket } from '@tabler/icons-vue'
import { NButton, NModal, NTag, useMessage } from 'naive-ui'
import { computed } from 'vue'

import { errorText } from '@/shared/api/client'
import { formatBytes, formatDateTime } from '@/shared/lib/format'
import { renderLight } from '@/shared/lib/markdown'

import { useUpdateDialog, useUpdates } from './useUpdates'

/**
 * 发现新版本: what the release brings, how to install it for the way this server runs, and what
 * happens to the data. ThingPrism never installs an update by itself: Docker deployments pull the
 * new image, the desktop app installs the new package, a source checkout runs `make update`
 * (scripts/update-source.sh), and remote runners are recreated on the new image.
 */
const dialog = useUpdateDialog()
const { status, skip, save } = useUpdates()
const message = useMessage()

const latest = computed(() => status.value?.latest ?? null)
const newer = computed(() => Boolean(status.value?.update_available || status.value?.skipped))
const show = computed(() => dialog.open && latest.value !== null)
const backups = computed(() => {
  const s = status.value
  if (!s || s.database !== 'sqlite') return null
  if (s.deployment === 'docker') return '数据卷的 /data/backups'
  if (s.deployment === 'source') return '数据目录的 backups 文件夹（用 Docker 运行时是数据卷的 /data/backups）'
  return '数据目录的 backups 文件夹'
})
/** The command that applies the update, for the deployments that have one. */
const command = computed(() => {
  const s = status.value
  if (s?.deployment === 'docker') return 'docker compose pull && docker compose up -d'
  if (s?.deployment === 'source' && latest.value) return `make update TAG=v${latest.value.version}`
  return null
})

function close(open: boolean) {
  if (!open) dialog.hide()
}

async function copyCommand() {
  if (!command.value) return
  try {
    await navigator.clipboard.writeText(command.value)
    message.success('已复制更新命令')
  } catch {
    message.warning('浏览器不允许复制，请手动选中命令')
  }
}

async function toggleSkip() {
  const version = latest.value?.version
  if (!version) return
  const skipping = status.value?.skipped_version !== version
  try {
    await skip(skipping ? version : null)
    if (skipping) {
      message.info(`不再提醒 v${version}，有更新的版本时再提醒`)
      dialog.hide()
    }
  } catch (error) {
    message.error(errorText(error, '没有保存，请重试'))
  }
}
</script>

<template>
  <NModal
    :show="show"
    preset="card"
    class="update-dialog"
    :title="newer ? '发现新版本' : '更新内容'"
    :bordered="false"
    :segmented="{ content: true, footer: 'soft' }"
    data-testid="update-dialog"
    @update:show="close"
  >
    <template v-if="status && latest">
      <div class="hero">
        <span class="tp-badge hero-badge"><IconRocket :size="26" stroke="1.6" /></span>
        <div>
          <div class="hero-version">
            <strong>v{{ latest.version }}</strong>
            <NTag v-if="latest.prerelease" size="small" type="warning" round>预览版</NTag>
          </div>
          <p class="tp-muted">
            当前版本 v{{ status.current_version }}<template v-if="newer">，新版本已可用</template>。
            <template v-if="latest.published_at">发布于 {{ formatDateTime(latest.published_at) }}。</template>
          </p>
        </div>
      </div>

      <section>
        <h3>更新内容</h3>
        <!-- eslint-disable-next-line vue/no-v-html -- renderLight escapes the text first -->
        <div v-if="latest.notes.trim()" class="notes tp-doc" v-html="renderLight(latest.notes)" />
        <p v-else class="tp-muted">这个版本没有写发行说明，可以到发行页面查看改动。</p>
      </section>

      <section v-if="newer">
        <h3>如何更新</h3>
        <p v-if="status.deployment === 'docker'">
          在 compose 文件所在的目录执行下面的命令。用 <code>docker run</code> 启动的，拉取新镜像后用原来的参数重建容器，数据卷保持不变。
        </p>
        <p v-else-if="status.deployment === 'source'">
          这台服务是从源码构建的。在代码目录执行下面的命令：它切换到 v{{ latest.version }}、重新构建镜像并重启个人模式。本地有改动或提交时它会停下，不会覆盖。
        </p>
        <div v-if="command" class="command">
          <pre>{{ command }}</pre>
          <NButton size="small" secondary @click="copyCommand">
            <template #icon><IconCopy :size="16" /></template>
            复制
          </NButton>
        </div>
        <p v-if="status.deployment === 'docker'" class="tp-muted">
          如果用 THINGPRISM_IMAGE 固定了版本，先把它改成 mqttsnet/thingprism:{{ latest.version }}。
        </p>
        <p v-else-if="status.deployment === 'source'" class="tp-muted">
          不用 Docker、直接运行 <code>thingprism all</code> 的，改用 <code>scripts/update-source.sh --native v{{ latest.version }}</code>，完成后按提示重启。
        </p>
        <template v-else-if="status.deployment === 'desktop'">
          <p>下载安装包，退出 ThingPrism 后安装，覆盖当前版本再打开。</p>
          <div v-if="status.downloads.length" class="downloads">
            <NButton
              v-for="(d, i) in status.downloads"
              :key="d.name"
              tag="a"
              :href="d.url"
              target="_blank"
              rel="noopener noreferrer"
              :type="i === 0 ? 'primary' : 'default'"
              :secondary="i > 0"
            >
              <template #icon><IconDownload :size="16" /></template>
              {{ d.label }} · {{ formatBytes(d.size) }}
            </NButton>
          </div>
          <p v-else class="tp-muted">没有找到适合 {{ status.platform }} 的安装包，请到发行页面选择。</p>
        </template>
      </section>

      <ul v-if="newer" class="safety">
        <li>
          数据会保留。新版本启动时自动把数据库迁移到新结构<template v-if="backups">，迁移前先备份到{{ backups }}</template>。
        </li>
        <li v-if="status.database === 'postgresql'">团队模式（PostgreSQL）不会自动备份数据库，更新前请先用 pg_dump 备份。</li>
        <li>不支持降级：更新后要回到旧版本，需要恢复更新前的备份。</li>
        <li v-if="status.remote_runners">
          有 {{ status.remote_runners }} 个执行节点在其他电脑上运行，要升级到同一版本：在那台电脑上执行
          <code>docker pull mqttsnet/thingprism:latest</code>，再用添加时的命令重建容器（令牌和数据卷不变）。「执行节点」页会标出版本不一致的节点。
        </li>
        <li>更新完成后，已经打开的页面会提示刷新。</li>
      </ul>
    </template>

    <template #footer>
      <div class="footer">
        <NButton v-if="newer && latest" quaternary :loading="save.isPending.value" @click="toggleSkip">
          {{ status?.skipped_version === latest.version ? '恢复提醒这个版本' : '跳过此版本' }}
        </NButton>
        <span class="spacer" />
        <NButton @click="dialog.hide()">{{ newer ? '稍后' : '关闭' }}</NButton>
        <NButton
          v-if="latest?.url"
          tag="a"
          :href="latest.url"
          target="_blank"
          rel="noopener noreferrer"
          :type="newer && command ? 'default' : 'primary'"
          secondary
        >
          <template #icon><IconExternalLink :size="16" /></template>
          发行说明
        </NButton>
        <NButton v-if="newer && command" type="primary" @click="copyCommand">
          <template #icon><IconCopy :size="16" /></template>
          复制更新命令
        </NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.hero {
  display: flex;
  align-items: center;
  gap: 16px;
}

.hero-badge {
  background: var(--tp-primary-soft);
  color: var(--tp-primary);
}

.hero-version {
  display: flex;
  align-items: center;
  gap: 8px;
}

.hero-version strong {
  font-size: 26px;
  font-weight: 700;
  color: var(--tp-text);
  letter-spacing: -0.01em;
}

.hero p {
  margin: 2px 0 0;
}

section {
  margin-top: 20px;
}

h3 {
  margin: 0 0 8px;
  font-size: 14px;
  font-weight: 600;
  color: var(--tp-text);
}

section p {
  margin: 0 0 8px;
  line-height: 1.6;
}

.notes {
  max-height: 260px;
  overflow: auto;
  padding: 12px 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  font-size: 14px;
}

.command {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.command pre {
  flex: 1;
  min-width: 0;
  margin: 0;
  padding: 10px 12px;
  overflow-x: auto;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
  font-size: 13px;
}

code {
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--tp-page);
  font-size: 13px;
}

.downloads {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.safety {
  margin: 20px 0 0;
  padding: 12px 14px 12px 32px;
  border-radius: var(--tp-radius);
  background: var(--tp-info-soft);
  font-size: 13px;
  line-height: 1.7;
}

.footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.spacer {
  flex: 1;
}
</style>

<style>
.update-dialog {
  width: min(640px, calc(100vw - 32px));
}
</style>
