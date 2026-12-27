<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { copyText } from '@/shared/lib/clipboard'
import { dayText } from '@/shared/lib/time'
import AsyncState from '@/shared/ui/AsyncState.vue'
import { confirm } from '@/shared/ui/dialogs'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import { toastDone, toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { revokeSignupLink, signupUrl, useSignupLinks, type SignupLink, type SystemOut } from '../api'
import NewLinkSheet from './NewLinkSheet.vue'

/** 注册链接: hand one out, and people sign up with it even while everybody else cannot. */
const props = defineProps<{ system: SystemOut }>()
const client = useQueryClient()
const links = useSignupLinks()
const creating = ref(false)

const mode = computed(() => props.system.registration.mode)
const factsOf = (link: SignupLink) =>
  [
    t('securityEvent.joined', { count: link.used_count }),
    link.max_uses ? t('securityEvent.upTo', { count: link.max_uses }) : t('securityEvent.anyNumber'),
    link.expires_at ? t('admin.link.until', { day: dayText(link.expires_at) }) : t('securityEvent.forever'),
    link.status !== 'active' && t(`admin.link.status.${link.status}`),
  ]
    .filter(Boolean)
    .join(' · ')

async function copy(code: string) {
  if (await copyText(signupUrl(code, props.system.public_url ?? undefined))) toastDone(t('ui.copied', { name: t('admin.link.one') }))
  else toastError(t('ui.copyBlocked'))
}
async function revoke(link: SignupLink) {
  const sure = await confirm({ title: t('admin.link.revokeTitle'), description: t('admin.link.revokeText'), action: t('admin.link.revoke') })
  if (!sure) return
  if (await attempt(revokeSignupLink(link.id), t('common.failed'))) toastDone(t('admin.link.revoked'))
  void client.invalidateQueries({ queryKey: ['admin-signup-links'] })
}
</script>

<template>
  <DrawerSection :title="t('admin.link.title')">
    <template #action><UiButton kind="link" icon="plus" @click="creating = true">{{ t('admin.link.add') }}</UiButton></template>
    <p class="tp-sub" :class="{ 'tp-warn': mode === 'closed' }">{{ t(`admin.link.hint.${mode}`) }}</p>
    <AsyncState :query="links" :what="t('admin.link.title')">
      <p v-if="!links.data.value?.length" class="tp-sub none">{{ t('admin.link.none') }}</p>
      <SettingRow
        v-for="link in links.data.value"
        :key="link.id"
        :title="[link.note, link.code ?? t('admin.link.unreadable')].filter(Boolean).join(' · ')"
        :description="factsOf(link)"
        dense
        data-testid="signup-link-row"
      >
        <template v-if="link.status === 'active'">
          <IconButton v-if="link.code" icon="copy" :label="t('admin.link.copy')" @click="copy(link.code)" />
          <IconButton icon="trash" :label="t('admin.link.revoke')" @click="revoke(link)" />
        </template>
      </SettingRow>
    </AsyncState>
    <NewLinkSheet v-model:open="creating" @created="copy" />
  </DrawerSection>
</template>

<style scoped>
.none {
  margin-top: 8px;
}
</style>
