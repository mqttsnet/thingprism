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
import { useI18n } from 'vue-i18n'

import { BUILD_VERSION, COMMUNITY, COPYRIGHT, LICENSE_NAME, LINKS, REPOSITORY } from '@/app/about'
import BrandLogo from '@/app/BrandLogo.vue'
import { INTERVALS, updateErrorText, useUpdateDialog, useUpdates, type UpdateSettings } from '@/app/updates/useUpdates'
import { useWorkspace } from '@/app/useWorkspace'
import { api, ApiError, errorText, unwrap } from '@/shared/api/client'
import { joinSentences } from '@/shared/i18n'
import { download } from '@/shared/lib/download'
import { formatDateTimeIn, formatTimeIn } from '@/shared/lib/format'

const { workspaceId, isAdmin } = useWorkspace()
const message = useMessage()
const { t, te, locale } = useI18n()
const health = useQuery({ queryKey: ['health'], queryFn: () => unwrap(api.GET('/api/health')) })
const pending = computed(() => health.data.value?.status === 'migration_pending')
const version = computed(() => health.data.value?.version ?? BUILD_VERSION)

const updates = useUpdates()
const dialog = useUpdateDialog()
const status = updates.status

const intervalOptions = computed(() => INTERVALS.map((value) => ({ value, label: t(`updates.interval.${value}`) })))

/** One line under the version: what the last check found. */
const summary = computed(() => {
  const s = status.value
  if (!s) return null
  if (!s.enabled) return { type: 'default' as const, text: t('about.summary.disabled') }
  if (s.update_available && s.latest)
    return { type: 'warning' as const, text: t('about.summary.available', { version: s.latest.version }) }
  if (s.error) return { type: 'error' as const, text: updateErrorText(t, te, s.error) }
  if (s.skipped && s.latest) return { type: 'default' as const, text: t('about.summary.skipped', { version: s.latest.version }) }
  if (s.checked_at) return { type: 'success' as const, text: t('about.summary.upToDate') }
  return { type: 'default' as const, text: t('about.summary.never') }
})

async function checkNow() {
  try {
    const result = await updates.check.mutateAsync()
    if (result.error) message.error(updateErrorText(t, te, result.error))
    else if (result.update_available && result.latest) dialog.show()
    else if (result.skipped && result.latest) message.info(t('about.latestSkipped', { version: result.latest.version }))
    else message.success(t('about.upToDateVersion', { version: result.current_version }))
  } catch (error) {
    message.error(checkError(error))
  }
}

async function change(patch: Partial<UpdateSettings>) {
  const body = updates.settingsWith(patch)
  if (!body) return
  try {
    await updates.save.mutateAsync(body)
    message.success(t('about.saved'))
  } catch (error) {
    message.error(errorText(error, t('about.notSaved')))
  }
}

/** Known failures (the deployer's switch) in the reader's language; anything else as the server says. */
function checkError(error: unknown) {
  const key = error instanceof ApiError ? `updates.error.${error.code}` : ''
  return key && te(key) ? t(key) : errorText(error, t('about.checkFailed'))
}

interface LinkCard {
  icon: Component
  title: string
  text: string
  href: string
}

const links = computed<LinkCard[]>(() => [
  { icon: IconBrandGithub, title: t('about.links.repository'), text: REPOSITORY, href: LINKS.repository },
  { icon: IconMessageReport, title: t('about.links.issues'), text: t('about.links.issuesText'), href: LINKS.issues },
  { icon: IconNews, title: t('about.links.releases'), text: t('about.links.releasesText'), href: LINKS.releases },
  { icon: IconBrandDocker, title: t('about.links.docker'), text: REPOSITORY, href: LINKS.dockerHub },
])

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
          <p class="slogan">{{ t('about.slogan') }}</p>
          <div class="hero-tags">
            <NTag round :bordered="false" type="info" data-testid="about-version">v{{ version }}</NTag>
            <NTag v-if="status" round :bordered="false">{{ t(`updates.deployment.${status.deployment}`) }}</NTag>
            <NTag v-if="summary" round :bordered="false" :type="summary.type" data-testid="update-summary">
              {{ summary.text }}
            </NTag>
          </div>
          <p v-if="status?.checked_at" class="tp-muted checked">
            {{ t('about.lastChecked', { time: formatTimeIn(locale, status.checked_at) }) }}
          </p>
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
            {{ t('about.showUpdate') }}
          </NButton>
          <NButton
            :type="status?.update_available ? 'default' : 'primary'"
            secondary
            :loading="updates.check.isPending.value"
            :disabled="status ? !status.enabled : false"
            @click="checkNow"
          >
            <template #icon><IconRefresh :size="16" /></template>
            {{ updates.check.isPending.value ? t('about.checking') : t('about.check') }}
          </NButton>
        </template>
        <NButton tag="a" :href="LINKS.releases" target="_blank" rel="noopener noreferrer" quaternary>
          <template #icon><IconExternalLink :size="16" /></template>
          {{ t('about.releases') }}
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

    <NCard v-if="updates.allowed.value" :title="t('about.settings.title')" data-testid="update-settings">
      <NAlert v-if="status && !status.enabled" type="default" :bordered="false" class="block">
        {{ t('about.settings.disabled') }}
      </NAlert>
      <NSkeleton v-if="!status" text :repeat="3" />
      <div v-else class="settings-grid">
        <label class="setting-label" for="update-interval">{{ t('about.settings.interval') }}</label>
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
            {{
              joinSentences(locale, [
                status.next_check_at && t('about.settings.nextCheck', { time: formatDateTimeIn(locale, status.next_check_at) }),
                t('about.settings.whereShown'),
              ])
            }}
          </p>
        </div>

        <span class="setting-label">{{ t('about.settings.channel') }}</span>
        <div>
          <NRadioGroup
            :value="status.channel"
            :disabled="!status.enabled || updates.save.isPending.value"
            @update:value="(channel: UpdateSettings['channel']) => change({ channel })"
          >
            <NRadio value="stable">{{ t('about.settings.stable') }}</NRadio>
            <NRadio value="preview">{{ t('about.settings.preview') }}</NRadio>
          </NRadioGroup>
          <p class="tp-muted hint">{{ t('about.settings.channelHint') }}</p>
        </div>

        <template v-if="status.skipped_version">
          <span class="setting-label">{{ t('about.settings.skipped') }}</span>
          <div class="skipped">
            <span>v{{ status.skipped_version }}</span>
            <NButton size="small" quaternary type="primary" @click="change({ skipped_version: null })">{{ t('about.settings.unskip') }}</NButton>
          </div>
        </template>
      </div>
      <p class="tp-muted note">{{ t('about.settings.privacy') }}</p>
    </NCard>

    <NCard :title="t('about.status.title')">
      <NSkeleton v-if="health.isPending.value" text :repeat="4" />
      <NDescriptions v-else-if="health.data.value" :column="1" label-placement="left" bordered>
        <NDescriptionsItem :label="t('about.status.version')">{{ health.data.value.version }}</NDescriptionsItem>
        <NDescriptionsItem :label="t('about.status.commit')">{{ health.data.value.commit }}</NDescriptionsItem>
        <NDescriptionsItem v-if="status" :label="t('about.status.deployment')">
          {{ t(`updates.deployment.${status.deployment}`) }} · {{ status.platform }}
        </NDescriptionsItem>
        <NDescriptionsItem :label="t('about.status.database')">{{ health.data.value.database }}</NDescriptionsItem>
        <NDescriptionsItem :label="t('about.status.schema')">
          {{ health.data.value.schema_revision }}
          <NTag v-if="pending" size="small" type="warning" round>
            {{ t('about.status.pending', { head: health.data.value.schema_head ?? '' }) }}
          </NTag>
        </NDescriptionsItem>
      </NDescriptions>
    </NCard>

    <NCard v-if="isAdmin" :title="t('about.diagnostics.title')" data-testid="diagnostics">
      <p>{{ t('about.diagnostics.intro') }}</p>
      <ul>
        <li>{{ t('about.diagnostics.settings') }}</li>
        <li>{{ t('about.diagnostics.counts') }}</li>
        <li>{{ t('about.diagnostics.logs') }}</li>
      </ul>
      <p class="tp-muted">{{ t('about.diagnostics.privacy') }}</p>
      <NButton type="primary" secondary @click="exportDiagnostics">
        <template #icon><IconDownload :size="16" /></template>
        {{ t('about.diagnostics.export') }}
      </NButton>
    </NCard>

    <NCard :title="t('about.community.title')" data-testid="community">
      <p>{{ t('about.community.intro') }}</p>
      <div class="community">
        <a :href="LINKS.community" target="_blank" rel="noopener noreferrer">
          <IconWorld :size="18" stroke="1.6" />{{ t('about.community.site', { site: COMMUNITY.site }) }}
        </a>
        <span><IconBrandWechat :size="18" stroke="1.6" />{{ t('about.community.wechat', { name: COMMUNITY.wechat }) }}</span>
        <a :href="`mailto:${COMMUNITY.email}`">
          <IconMail :size="18" stroke="1.6" />{{ t('about.community.email', { email: COMMUNITY.email }) }}
        </a>
        <a :href="LINKS.thinglinks" target="_blank" rel="noopener noreferrer">
          <IconBrandGithub :size="18" stroke="1.6" />{{ t('about.community.thinglinks') }}
        </a>
      </div>
    </NCard>

    <footer class="copyright" data-testid="copyright">
      {{ COPYRIGHT }} ·
      <a :href="LINKS.license" target="_blank" rel="noopener noreferrer">{{ t('about.license', { license: LICENSE_NAME }) }}</a>
      ·
      <a :href="LINKS.repository" target="_blank" rel="noopener noreferrer">github.com/{{ REPOSITORY }}</a>
    </footer>
  </div>
</template>

<style scoped>
.about {
  display: grid;
  gap: 16px;
  container-type: inline-size;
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
  /* Four links: one row of four, two rows of two, or a column; never three and a leftover. */
  grid-template-columns: repeat(4, minmax(0, 1fr));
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

@container (max-width: 720px) {
  .links {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@container (max-width: 400px) {
  .links {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
