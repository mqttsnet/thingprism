<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  oauthErrorMessage,
  PROVIDER_NAMES,
  startOAuth,
  useAuthProviders,
  withoutOAuthParams,
  type Identity,
  type OAuthProvider,
} from '@/app/auth/oauth'
import { useSession } from '@/app/auth/session'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import { confirm } from '@/shared/ui/dialogs'
import SettingRow from '@/shared/ui/SettingRow.vue'
import { toastDone, toastError } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useIdentities, useSecurityApi } from '../api'

/** 登录方式: the password, and Google or GitHub where the administrator offers them. */
const session = useSession()
const route = useRoute()
const router = useRouter()
const providers = useAuthProviders()
const identities = useIdentities()
const api = useSecurityApi()
const now = useNow()

interface Way {
  id: OAuthProvider
  name: string
  identity: Identity | undefined
  /** This server still offers it; one that is linked can be unlinked either way. */
  offered: boolean
}
const ways = computed<Way[]>(() => {
  const linked = new Map((identities.data.value ?? []).map((identity) => [identity.provider, identity]))
  const offered = (providers.data.value ?? []).map((p) => p.id)
  return [...new Set([...offered, ...linked.keys()])].map((id) => ({
    id,
    name: PROVIDER_NAMES[id],
    identity: linked.get(id),
    offered: offered.includes(id),
  }))
})
const factsOf = ({ identity, offered }: Way) =>
  [
    identity ? identity.label : t('account.ways.notLinked'),
    identity?.last_used_at && t('account.ways.lastUsed', { when: sinceText(identity.last_used_at, now.value) }),
    !offered && t('account.ways.turnedOff'),
  ]
    .filter(Boolean)
    .join(' · ')

// Back from Google or GitHub after linking.
const { oauth_linked: linked, oauth_error: failed } = route.query
if (typeof linked === 'string') toastDone(t('account.ways.linked', { name: PROVIDER_NAMES[linked as OAuthProvider] ?? linked }))
if (typeof failed === 'string') toastError(oauthErrorMessage(failed))
if (linked || failed) void router.replace({ query: withoutOAuthParams(route.query) })

const leaving = ref<OAuthProvider | null>(null)
async function link(way: Way) {
  leaving.value = way.id
  if (!(await attempt(startOAuth(way.id, { link: true, redirect: route.path }), t('common.failed')))) leaving.value = null
}
async function unlink(way: Way) {
  const names = { name: way.name }
  const sure = await confirm({ title: t('account.ways.unlinkTitle', names), description: t('account.ways.unlinkText', names), action: t('account.ways.unlink') })
  if (sure && (await attempt(api.unlink(way.id), t('common.failed')))) toastDone(t('account.ways.unlinked', names))
}
</script>

<template>
  <div class="page" data-testid="sign-in-methods">
    <p class="tp-sub">{{ t('account.ways.hint') }}</p>
    <SettingRow icon="mail" :title="t('account.ways.password')" :description="session.user?.has_password === false ? t('account.password.none') : session.user?.email" />
    <SettingRow v-for="way in ways" :key="way.id" :icon="way.id" :title="way.name" :description="factsOf(way)" :data-testid="`method-${way.id}`">
      <UiButton v-if="way.identity" @click="unlink(way)">{{ t('account.ways.unlink') }}</UiButton>
      <UiButton v-else :loading="leaving === way.id" :disabled="leaving !== null" @click="link(way)">{{ t('account.ways.link') }}</UiButton>
    </SettingRow>
    <p v-if="providers.isSuccess.value && identities.isSuccess.value && !ways.length" class="tp-sub none">{{ t('account.ways.none') }}</p>
  </div>
</template>

<style scoped>
.page {
  max-width: 760px;
}

.none {
  margin-top: 12px;
}
</style>
