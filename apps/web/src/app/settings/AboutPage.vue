<script setup lang="ts">
import {
  IconBrandDocker,
  IconBrandGithub,
  IconBrandWechat,
  IconDownload,
  IconExternalLink,
  IconMail,
  IconMessageReport,
  IconNews,
  IconRefresh,
  IconWorld,
} from '@tabler/icons-vue'
import { useQuery } from '@tanstack/vue-query'
import {
  NAlert,
  NButton,
  NCard,
  NDescriptions,
  NDescriptionsItem,
  NRadio,
  NRadioGroup,
  NSelect,
  NSkeleton,
  NTag,
  useMessage,
} from 'naive-ui'
import { computed, type Component } from 'vue'

import { BUILD_VERSION, COMMUNITY, COPYRIGHT, LICENSE_NAME, LINKS, REPOSITORY } from '@/app/about'
import BrandLogo from '@/app/BrandLogo.vue'
import {
  DEPLOYMENT_LABELS,
  INTERVAL_LABELS,
  useUpdateDialog,
  useUpdates,
  type UpdateSettings,
} from '@/app/updates/useUpdates'
import { useWorkspace } from '@/app/useWorkspace'
import { api, errorText, unwrap } from '@/shared/api/client'
import { download } from '@/shared/lib/download'
import { formatDateTime, formatTime } from '@/shared/lib/format'

const { workspaceId, isAdmin } = useWorkspace()
const message = useMessage()
const health = useQuery({ queryKey: ['health'], queryFn: () => unwrap(api.GET('/api/health')) })
const pending = computed(() => health.data.value?.status === 'migration_pending')
const version = computed(() => health.data.value?.version ?? BUILD_VERSION)

const updates = useUpdates()
const dialog = useUpdateDialog()
const status = updates.status

const intervalOptions = (['daily', 'weekly', 'off'] as const).map((value) => ({
  value,
  label: value === 'off' ? '不自动检查（只用「检查更新」按钮）' : `${INTERVAL_LABELS[value]}自动检查`,
}))

/** One line under the version: what the last check found. */
const summary = computed(() => {
  const s = status.value
  if (!s) return null
  if (!s.enabled) return { type: 'default' as const, text: '部署者关闭了更新检查' }
  if (s.update_available && s.latest) return { type: 'warning' as const, text: `发现新版本 v${s.latest.version}` }
  if (s.error) return { type: 'error' as const, text: s.error.message }
  if (s.skipped && s.latest) return { type: 'default' as const, text: `已跳过 v${s.latest.version}` }
  if (s.checked_at) return { type: 'success' as const, text: '已是最新版本' }
  return { type: 'default' as const, text: '还没有检查过更新' }
})

async function checkNow() {
  try {
    const result = await updates.check.mutateAsync()
    if (result.error) message.error(result.error.message)
    else if (result.update_available && result.latest) dialog.show()
    else if (result.skipped && result.latest) message.info(`最新的 v${result.latest.version} 已被跳过`)
    else message.success(`已是最新版本 v${result.current_version}`)
  } catch (error) {
    message.error(errorText(error, '检查更新失败，请稍后重试'))
  }
}

async function change(patch: Partial<UpdateSettings>) {
  const body = updates.settingsWith(patch)
  if (!body) return
  try {
    await updates.save.mutateAsync(body)
    message.success('已保存')
  } catch (error) {
    message.error(errorText(error, '没有保存，请重试'))
  }
}

interface LinkCard {
  icon: Component
  title: string
  text: string
  href: string
}

const links: LinkCard[] = [
  { icon: IconBrandGithub, title: '开源仓库', text: REPOSITORY, href: LINKS.repository },
  { icon: IconMessageReport, title: '问题反馈', text: '报告问题或提交建议', href: LINKS.issues },
  { icon: IconNews, title: '更新记录', text: '每个版本的发行说明和安装包', href: LINKS.releases },
  { icon: IconBrandDocker, title: 'Docker 镜像', text: REPOSITORY, href: LINKS.dockerHub },
]

function exportDiagnostics() {
  download(`/api/workspaces/${workspaceId.value}/diagnostics`)
}
</script>

<template>
  <div class="about">
    <NCard class="hero" data-testid="about-hero">
      <div class="hero-main">
        <BrandLogo :height="40" />
        <div class="hero-text">
          <p class="slogan">可自托管的内容运营工作台：作品与修订 · 一稿多平台 · 账号隔离 · 防重复发布</p>
          <div class="hero-tags">
            <NTag round :bordered="false" type="info" data-testid="about-version">v{{ version }}</NTag>
            <NTag v-if="status" round :bordered="false">{{ DEPLOYMENT_LABELS[status.deployment] }}</NTag>
            <NTag v-if="summary" round :bordered="false" :type="summary.type" data-testid="update-summary">
              {{ summary.text }}
            </NTag>
          </div>
          <p v-if="status?.checked_at" class="tp-muted checked">上次检查：{{ formatTime(status.checked_at) }}</p>
        </div>
      </div>
      <div class="hero-actions">
        <template v-if="updates.allowed.value">
          <NButton
            v-if="status?.update_available || status?.skipped"
            type="primary"
            data-testid="show-update"
            @click="dialog.show()"
          >
            <template #icon><IconDownload :size="16" /></template>
            查看新版本
          </NButton>
          <NButton
            :type="status?.update_available ? 'default' : 'primary'"
            secondary
            :loading="updates.check.isPending.value"
            :disabled="status ? !status.enabled : false"
            @click="checkNow"
          >
            <template #icon><IconRefresh :size="16" /></template>
            {{ updates.check.isPending.value ? '检查中…' : '检查更新' }}
          </NButton>
        </template>
        <NButton tag="a" :href="LINKS.releases" target="_blank" rel="noopener noreferrer" quaternary>
          <template #icon><IconExternalLink :size="16" /></template>
          更新记录
        </NButton>
      </div>
    </NCard>

    <div class="links">
      <a
        v-for="link in links"
        :key="link.title"
        class="link-card"
        :href="link.href"
        target="_blank"
        rel="noopener noreferrer"
      >
        <span class="tp-badge link-badge"><component :is="link.icon" :size="22" stroke="1.6" /></span>
        <span class="link-text">
          <strong>{{ link.title }}</strong>
          <span class="tp-muted">{{ link.text }}</span>
        </span>
      </a>
    </div>

    <NCard v-if="updates.allowed.value" title="更新设置" data-testid="update-settings">
      <NAlert v-if="status && !status.enabled" type="default" :bordered="false" class="block">
        部署者设置了 THINGPRISM_UPDATE_CHECK=false，这台服务器不会联系 GitHub。新版本请到更新记录页面查看。
      </NAlert>
      <NSkeleton v-if="!status" text :repeat="3" />
      <div v-else class="settings-grid">
        <label class="setting-label" for="update-interval">检查新版本</label>
        <div>
          <NSelect
            id="update-interval"
            class="interval"
            :value="status.interval"
            :options="intervalOptions"
            :disabled="!status.enabled || updates.save.isPending.value"
            @update:value="(interval: UpdateSettings['interval']) => change({ interval })"
          />
          <p class="tp-muted hint">
            <template v-if="status.next_check_at">下次自动检查：{{ formatDateTime(status.next_check_at) }}。</template>
            发现新版本时，超级管理员会在侧边栏看到「有新版本」，并弹出一次更新说明。
          </p>
        </div>

        <span class="setting-label">更新渠道</span>
        <div>
          <NRadioGroup
            :value="status.channel"
            :disabled="!status.enabled || updates.save.isPending.value"
            @update:value="(channel: UpdateSettings['channel']) => change({ channel })"
          >
            <NRadio value="stable">正式版</NRadio>
            <NRadio value="preview">预览版</NRadio>
          </NRadioGroup>
          <p class="tp-muted hint">预览版包含 rc 候选版本，可以先体验新功能；正式版经过完整的升级演练，适合日常使用。</p>
        </div>

        <template v-if="status.skipped_version">
          <span class="setting-label">跳过的版本</span>
          <div class="skipped">
            <span>v{{ status.skipped_version }}</span>
            <NButton size="small" quaternary type="primary" @click="change({ skipped_version: null })">恢复提醒</NButton>
          </div>
        </template>
      </div>
      <p class="tp-muted note">
        检查只读取 GitHub 上公开的版本列表，不发送这台服务器上的任何数据。ThingPrism 不会自己安装更新：Docker 部署由你执行更新命令，桌面版下载新的安装包；数据在新版本启动时自动迁移，迁移前先备份。
      </p>
    </NCard>

    <NCard title="运行状态">
      <NSkeleton v-if="health.isPending.value" text :repeat="4" />
      <NDescriptions v-else-if="health.data.value" :column="1" label-placement="left" bordered>
        <NDescriptionsItem label="版本">{{ health.data.value.version }}</NDescriptionsItem>
        <NDescriptionsItem label="提交">{{ health.data.value.commit }}</NDescriptionsItem>
        <NDescriptionsItem v-if="status" label="运行方式">
          {{ DEPLOYMENT_LABELS[status.deployment] }} · {{ status.platform }}
        </NDescriptionsItem>
        <NDescriptionsItem label="数据库">{{ health.data.value.database }}</NDescriptionsItem>
        <NDescriptionsItem label="数据结构版本">
          {{ health.data.value.schema_revision }}
          <NTag v-if="pending" size="small" type="warning" round>待升级到 {{ health.data.value.schema_head }}</NTag>
        </NDescriptionsItem>
      </NDescriptions>
    </NCard>

    <NCard v-if="isAdmin" title="诊断包" data-testid="diagnostics">
      <p>遇到问题需要求助时，导出诊断包发给维护者。它是一个 zip，里面都是可以直接打开查看的文本：</p>
      <ul>
        <li>版本、运行环境和影响行为的设置</li>
        <li>本工作区各类数据的条数，执行节点、平台账号和近 30 天发布结果的统计</li>
        <li>服务最近的警告和错误</li>
      </ul>
      <p class="tp-muted">
        不包含 Cookie 和登录状态、API Key、代理密码、令牌，也不包含作品内容、账号名称、成员信息；日志里的网址、邮箱和 IP 会被隐去。
      </p>
      <NButton type="primary" secondary @click="exportDiagnostics">
        <template #icon><IconDownload :size="16" /></template>
        导出诊断包
      </NButton>
    </NCard>

    <NCard title="MqttsNet 社区" data-testid="community">
      <p>ThingPrism 是 MqttsNet 社区的开源项目，代码在 GitHub 上公开，欢迎反馈问题、提交改进。</p>
      <div class="community">
        <a :href="LINKS.community" target="_blank" rel="noopener noreferrer">
          <IconWorld :size="18" stroke="1.6" />官网 {{ COMMUNITY.site }}
        </a>
        <span><IconBrandWechat :size="18" stroke="1.6" />微信公众号：微信搜一搜 {{ COMMUNITY.wechat }}</span>
        <a :href="`mailto:${COMMUNITY.email}`"><IconMail :size="18" stroke="1.6" />商务合作 {{ COMMUNITY.email }}</a>
        <a :href="LINKS.thinglinks" target="_blank" rel="noopener noreferrer">
          <IconBrandGithub :size="18" stroke="1.6" />相关项目 thinglinks：多租户云物联网平台
        </a>
      </div>
    </NCard>

    <footer class="copyright" data-testid="copyright">
      {{ COPYRIGHT }} ·
      <a :href="LINKS.license" target="_blank" rel="noopener noreferrer">基于 {{ LICENSE_NAME }} 发布</a>
      ·
      <a :href="LINKS.repository" target="_blank" rel="noopener noreferrer">github.com/{{ REPOSITORY }}</a>
    </footer>
  </div>
</template>

<style scoped>
.about {
  display: grid;
  gap: 16px;
}

p {
  margin: 0 0 8px;
}

ul {
  margin: 0 0 8px;
  padding-left: 20px;
}

li {
  margin: 2px 0;
}

.hero :deep(.n-card__content) {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  padding: 24px;
  background:
    radial-gradient(420px circle at 0% 0%, var(--tp-primary-soft), transparent 70%),
    radial-gradient(420px circle at 100% 100%, var(--tp-secondary-soft), transparent 70%);
  border-radius: inherit;
}

.hero-main {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}

.slogan {
  margin: 0;
  color: var(--tp-text-muted);
  font-size: 14px;
}

.hero-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.checked {
  margin: 0;
  font-size: 13px;
}

.hero-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.links {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 12px;
}

.link-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  color: var(--tp-text);
  text-decoration: none;
  transition: border-color 0.15s;
}

.link-card:hover {
  border-color: var(--tp-secondary);
}

.link-card:focus-visible {
  outline: 2px solid var(--tp-primary);
  outline-offset: 2px;
}

.link-badge {
  width: 40px;
  height: 40px;
  background: var(--tp-secondary-soft);
  color: var(--tp-secondary);
}

.link-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.link-text .tp-muted {
  overflow: hidden;
  font-size: 13px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.block {
  margin-bottom: 16px;
}

.settings-grid {
  display: grid;
  grid-template-columns: 120px minmax(0, 1fr);
  gap: 16px 20px;
  align-items: start;
}

.setting-label {
  padding-top: 6px;
  font-weight: 500;
}

.interval {
  max-width: 320px;
}

.hint {
  margin: 6px 0 0;
  font-size: 13px;
}

.skipped {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-top: 4px;
}

.note {
  margin: 20px 0 0;
  font-size: 13px;
  line-height: 1.6;
}

.community {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 24px;
}

.community a,
.community span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--tp-text);
  text-decoration: none;
}

.community a:hover {
  color: var(--tp-primary);
}

.copyright {
  padding: 8px 0 16px;
  color: var(--tp-text-muted);
  font-size: 13px;
  text-align: center;
}

.copyright a {
  color: inherit;
}

.copyright a:hover {
  color: var(--tp-primary);
}

@media (max-width: 640px) {
  .settings-grid {
    grid-template-columns: 1fr;
    gap: 8px;
  }
}
</style>
