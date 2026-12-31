<script setup lang="ts">
import { ref } from 'vue'

import { openApp } from '@/features/devices/links'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { formatBytes } from '@/shared/lib/format'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import AsyncState from '@/shared/ui/AsyncState.vue'
import CopyRow from '@/shared/ui/CopyRow.vue'
import { confirm } from '@/shared/ui/dialogs'
import SettingRow from '@/shared/ui/SettingRow.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useVault, useVaultApi } from '../api'

/** On a server: what it keeps for the computers of whoever is signed in, and the way for one of them to it. */
const vault = useVault(() => true)
const api = useVaultApi()
const now = useNow()
const link = ref<string | null>(null)
const busy = ref(false)

async function use() {
  busy.value = true
  const made = await attempt(api.link(), t('common.failed'))
  busy.value = false
  if (!made) return
  link.value = made.value.link
  openApp(made.value.app_link)
}
async function erase() {
  const sure = await confirm({ title: t('sync.vault.eraseTitle'), description: t('sync.vault.eraseText'), action: t('sync.vault.erase') })
  if (!sure || !(await attempt(api.erase(), t('common.failed')))) return
  link.value = null
  toastDone(t('sync.vault.erased'))
}
</script>

<template>
  <AsyncState :query="vault" :what="t('sync.title')">
    <template v-if="vault.data.value">
      <p class="tp-sub what">{{ t(vault.data.value.allowed ? 'sync.vault.what' : 'sync.vault.notOffered') }}</p>
      <template v-if="vault.data.value.allowed">
        <div><UiButton kind="primary" icon="pc" :loading="busy" @click="use">{{ t('sync.vault.use') }}</UiButton></div>
        <template v-if="link">
          <p class="tp-sub opened">{{ t('sync.vault.opened') }}</p>
          <CopyRow :name="t('sync.invite.link')" :value="link" data-testid="sync-link" />
        </template>
      </template>
      <SettingRow
        v-if="vault.data.value.computers || vault.data.value.size"
        class="kept"
        icon="server"
        :title="t('sync.vault.kept', { count: vault.data.value.computers })"
        :description="vault.data.value.size ? t('sync.vault.size', { size: formatBytes(vault.data.value.size), time: sinceText(vault.data.value.changed_at, now) }) : undefined"
        data-testid="vault-kept"
      >
        <UiButton @click="erase">{{ t('sync.vault.erase') }}</UiButton>
      </SettingRow>
    </template>
  </AsyncState>
</template>

<style scoped>
.what {
  margin-bottom: 16px;
  line-height: 1.65;
}

.opened {
  margin-top: 16px;
}

.kept {
  margin-top: 20px;
  border-top: 1px solid var(--tp-border);
}
</style>
