<script setup lang="ts">
import { IconCopy, IconDownload, IconExternalLink, IconRefresh, IconRocket } from '@tabler/icons-vue'
import { NAlert, NButton, NModal, NProgress, NTag, useMessage } from 'naive-ui'
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { errorText } from '@/shared/api/client'
import { joinSentences, pickLanguage } from '@/shared/i18n'
import { formatBytes, formatDateTimeIn } from '@/shared/lib/format'
import { renderLight } from '@/shared/lib/markdown'
import { copyText } from '@/shared/lib/clipboard'

import { inDesktopShell, useDesktopUpdater } from './desktopUpdater'
import { useUpdateDialog, useUpdates } from './useUpdates'

/**
 * 发现新版本: what the release brings, how to install it for the way this server runs, and what
 * happens to the data. The server never installs an update by itself: Docker deployments pull the
 * new image, a source checkout runs `make update` (scripts/update-source.sh), and remote runners are
 * recreated on the new image. The desktop app offers 立即更新 when it can update in place (see
 * desktopUpdater.ts): it downloads in the background, asks the user to save their work, then
 * restarts into the new version. Otherwise, and when that fails, it offers the installers. The
 * release notes are shown in the reader's language when the release has a part in it.
 */
const dialog = useUpdateDialog()
const { status, skip, save } = useUpdates()
const message = useMessage()
const { t, te, locale } = useI18n()

const latest = computed(() => status.value?.latest ?? null)
const newer = computed(() => Boolean(status.value?.update_available || status.value?.skipped))
const show = computed(() => dialog.open && latest.value !== null)
const notes = computed(() => {
  const release = latest.value
  return release ? (pickLanguage(release.notes_by_language, locale.value) ?? release.notes) : ''
})
const backups = computed(() => {
  const s = status.value
  if (!s || s.database !== 'sqlite') return null
  if (s.deployment === 'docker') return t('updates.dialog.backupDocker')
  if (s.deployment === 'source') return t('updates.dialog.backupSource')
  return t('updates.dialog.backupDesktop')
})
/** 当前版本 … and when the release was published. */
const versionLine = computed(() => {
  const s = status.value
  const release = latest.value
  if (!s || !release) return ''
  return joinSentences(locale.value, [
    t(newer.value ? 'updates.dialog.currentNewer' : 'updates.dialog.current', { version: s.current_version }),
    release.published_at && t('updates.dialog.published', { date: formatDateTimeIn(locale.value, release.published_at) }),
  ])
})
const dataLine = computed(() =>
  joinSentences(locale.value, [
    t('updates.dialog.safeData'),
    backups.value && t('updates.dialog.safeBackup', { place: backups.value }),
  ]),
)
/** The command that applies the update, for the deployments that have one. */
const command = computed(() => {
  const s = status.value
  if (s?.deployment === 'docker') return 'docker compose pull && docker compose up -d'
  if (s?.deployment === 'source' && latest.value) return `make update TAG=v${latest.value.version}`
  return null
})

const desktop = useDesktopUpdater()
const desktopApp = computed(() => status.value?.deployment === 'desktop' && inDesktopShell())
watch(
  () => [show.value, newer.value, latest.value?.version] as const,
  ([open, isNewer, version]) => {
    if (open && isNewer && version && desktopApp.value) void desktop.prepare(version)
  },
  { immediate: true },
)
const phase = computed(() => desktop.state.value?.phase)
/** The desktop app can install exactly the version this dialog describes. */
const inApp = computed(() => Boolean(desktopApp.value && newer.value && desktop.inApp(latest.value?.version)))
/** Still finding out whether it can. */
const checkingInApp = computed(() => desktopApp.value && desktop.supported.value && phase.value === 'checking')
const percent = computed(() => {
  const s = desktop.state.value
  return s?.total ? Math.min(100, Math.round((s.downloaded / s.total) * 100)) : null
})
const progressText = computed(() => {
  const s = desktop.state.value
  if (!s) return ''
  const done = formatBytes(s.downloaded)
  return s.total
    ? t('updates.desktop.progress', { done, total: formatBytes(s.total) })
    : t('updates.desktop.progressUnknown', { done })
})
const failure = computed(() => {
  const error = desktop.state.value?.error
  if (!error || !desktopApp.value || !newer.value) return null
  return t('updates.desktop.failed', { step: t(`updates.desktop.stage.${error.stage}`), message: error.message })
})
const unsupportedText = computed(() => {
  const key = `updates.desktop.unsupported.${desktop.state.value?.unsupported ?? ''}`
  return desktopApp.value && te(key) ? t(key) : null
})
const showInstallers = computed(() => !checkingInApp.value && (!inApp.value || failure.value !== null))

async function installNow() {
  const after = await desktop.install()
  // Only reached when the install failed: the current version runs on.
  if (after?.error && failure.value) message.error(failure.value)
}

function close(open: boolean) {
  if (!open) dialog.hide()
}

async function copyCommand() {
  if (!command.value) return
  if (await copyText(command.value)) message.success(t('updates.dialog.copied'))
  else message.warning(t('updates.dialog.copyBlocked'))
}

async function toggleSkip() {
  const version = latest.value?.version
  if (!version) return
  const skipping = status.value?.skipped_version !== version
  try {
    await skip(skipping ? version : null)
    if (skipping) {
      message.info(t('updates.dialog.skipped', { version }))
      dialog.hide()
    }
  } catch (error) {
    message.error(errorText(error, t('updates.dialog.notSaved')))
  }
}
</script>

<template>
  <NModal
    :show="show"
    preset="card"
    class="update-dialog"
    :title="newer ? t('updates.dialog.titleNew') : t('updates.dialog.titleNotes')"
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
            <NTag v-if="latest.prerelease" size="small" type="warning" round>{{ t('updates.preview') }}</NTag>
          </div>
          <p class="tp-muted">{{ versionLine }}</p>
        </div>
      </div>

      <section>
        <h3>{{ t('updates.dialog.notes') }}</h3>
        <!-- eslint-disable-next-line vue/no-v-html -- renderLight escapes the text first -->
        <div v-if="notes.trim()" class="notes tp-doc" data-testid="update-notes" v-html="renderLight(notes)" />
        <p v-else class="tp-muted">{{ t('updates.dialog.noNotes') }}</p>
      </section>

      <section v-if="newer">
        <h3>{{ t('updates.dialog.how') }}</h3>
        <i18n-t v-if="status.deployment === 'docker'" keypath="updates.dialog.docker" tag="p" scope="global">
          <template #dockerRun><code>docker run</code></template>
        </i18n-t>
        <p v-else-if="status.deployment === 'source'">{{ t('updates.dialog.source', { version: latest.version }) }}</p>
        <div v-if="command" class="command">
          <pre>{{ command }}</pre>
          <NButton size="small" secondary @click="copyCommand">
            <template #icon><IconCopy :size="16" /></template>
            {{ t('updates.copy') }}
          </NButton>
        </div>
        <p v-if="status.deployment === 'docker'" class="tp-muted">
          {{ t('updates.dialog.dockerPinned', { version: latest.version }) }}
        </p>
        <i18n-t
          v-else-if="status.deployment === 'source'"
          keypath="updates.dialog.sourceNative"
          tag="p"
          class="tp-muted"
          scope="global"
        >
          <template #serve><code>thingprism all</code></template>
          <template #script><code>scripts/update-source.sh --native v{{ latest.version }}</code></template>
        </i18n-t>
        <template v-if="status.deployment === 'desktop'">
          <p v-if="checkingInApp" class="tp-muted">{{ t('updates.desktop.checking') }}</p>
          <template v-if="inApp">
            <p v-if="phase === 'available'">{{ t('updates.desktop.inApp') }}</p>
            <div v-else-if="phase === 'downloading'" class="progress" data-testid="update-progress">
              <NProgress
                type="line"
                :percentage="percent ?? 0"
                :processing="percent === null"
                :show-indicator="false"
                :height="6"
              />
              <span class="tp-muted">{{ progressText }}</span>
            </div>
            <NAlert v-else-if="phase === 'ready'" type="warning" :title="t('updates.desktop.ready')" data-testid="update-ready">
              {{ t('updates.desktop.saveFirst') }}
            </NAlert>
            <p v-else-if="phase === 'installing'">{{ t('updates.desktop.installing') }}</p>
          </template>
          <NAlert v-if="failure" type="error" class="failure" data-testid="update-failure">{{ failure }}</NAlert>
          <template v-if="showInstallers">
            <p>{{ inApp ? t('updates.desktop.fallback') : t('updates.dialog.desktop') }}</p>
            <p v-if="unsupportedText" class="tp-muted">{{ unsupportedText }}</p>
          </template>
          <div v-if="showInstallers && status.downloads.length" class="downloads">
            <NButton
              v-for="(d, i) in status.downloads"
              :key="d.name"
              tag="a"
              :href="d.url"
              target="_blank"
              rel="noopener noreferrer"
              :type="i === 0 && !inApp ? 'primary' : 'default'"
              :secondary="i > 0 || inApp"
            >
              <template #icon><IconDownload :size="16" /></template>
              {{ t(`updates.installer.${d.kind}`) }} · {{ formatBytes(d.size) }}
            </NButton>
          </div>
          <p v-else-if="showInstallers" class="tp-muted">{{ t('updates.dialog.noInstaller', { platform: status.platform }) }}</p>
        </template>
      </section>

      <ul v-if="newer" class="safety">
        <li>{{ dataLine }}</li>
        <li v-if="status.database === 'postgresql'">{{ t('updates.dialog.safePostgres') }}</li>
        <li>{{ t('updates.dialog.safeNoDowngrade') }}</li>
        <i18n-t v-if="status.remote_runners" keypath="updates.dialog.safeRunners" tag="li" scope="global">
          <template #count>{{ status.remote_runners }}</template>
          <template #pull><code>docker pull mqttsnet/thingprism:latest</code></template>
        </i18n-t>
        <li>{{ t('updates.dialog.safeRefresh') }}</li>
      </ul>
    </template>

    <template #footer>
      <div class="footer">
        <NButton v-if="newer && latest" quaternary :loading="save.isPending.value" @click="toggleSkip">
          {{ status?.skipped_version === latest.version ? t('updates.dialog.unskip') : t('updates.dialog.skip') }}
        </NButton>
        <span class="spacer" />
        <NButton @click="dialog.hide()">{{ newer ? t('updates.dialog.later') : t('updates.dialog.close') }}</NButton>
        <NButton
          v-if="latest?.url"
          tag="a"
          :href="latest.url"
          target="_blank"
          rel="noopener noreferrer"
          :type="newer && (command || inApp) ? 'default' : 'primary'"
          secondary
        >
          <template #icon><IconExternalLink :size="16" /></template>
          {{ t('updates.dialog.releaseNotes') }}
        </NButton>
        <NButton
          v-if="inApp && (phase === 'available' || phase === 'downloading')"
          type="primary"
          :loading="phase === 'downloading'"
          :disabled="phase === 'downloading'"
          data-testid="update-now"
          @click="desktop.download()"
        >
          <template #icon><IconDownload :size="16" /></template>
          {{ phase === 'downloading' ? t('updates.desktop.downloading') : t('updates.desktop.update') }}
        </NButton>
        <NButton
          v-else-if="inApp && (phase === 'ready' || phase === 'installing')"
          type="primary"
          :loading="phase === 'installing'"
          :disabled="phase === 'installing'"
          data-testid="update-install"
          @click="installNow"
        >
          <template #icon><IconRefresh :size="16" /></template>
          {{ t('updates.desktop.install') }}
        </NButton>
        <NButton v-if="newer && command" type="primary" @click="copyCommand">
          <template #icon><IconCopy :size="16" /></template>
          {{ t('updates.dialog.copyCommand') }}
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

.progress {
  display: grid;
  gap: 6px;
  font-size: 13px;
}

.failure {
  margin-bottom: 8px;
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

/* On a phone the dialog is a bottom sheet: its buttons stack full width, the main one on top. */
@media (max-width: 760px) {
  .update-dialog .footer {
    flex-direction: column-reverse;
    align-items: stretch;
  }

  .update-dialog .footer .spacer {
    display: none;
  }
}
</style>
