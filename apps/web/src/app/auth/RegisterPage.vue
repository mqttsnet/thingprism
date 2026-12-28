<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { api, ApiError, errorText, unwrap } from '@/shared/api/client'
import { listText, t } from '@/shared/i18n/text'
import EmptyState from '@/shared/ui/EmptyState.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import AuthLayout from './AuthLayout.vue'
import AuthNote from './AuthNote.vue'
import { LEAST_PASSWORD } from './newPassword'
import { useRegistration } from './oauth'
import { useSession } from './session'

/**
 * 注册. How it goes depends on what the administrators chose: closed, by sign-up link or code only, or
 * open (possibly waiting for approval; a valid code skips the wait). With a mail server the address is
 * confirmed with an emailed code. A sign-up link opens this page as /register?invite=<code>.
 */
const session = useSession()
const route = useRoute()
const router = useRouter()

const linkCode = typeof route.query.invite === 'string' ? route.query.invite.trim().slice(0, 40) : ''
const registration = useRegistration(linkCode)
const rules = computed(() => registration.data.value)

const form = reactive({ email: '', code: '', invite: linkCode, display_name: '', password: '' })
const sending = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')
/** Signed up and waiting for an administrator: the account cannot sign in yet. */
const waiting = ref<string | null>(null)

const byInvite = computed(() => rules.value?.mode === 'invite')
const verify = computed(() => rules.value?.email_verification ?? false)
/** Where anybody may sign up a code is optional: it shows when one came with the link, or on request. */
const askInvite = ref(false)
const showInvite = computed(() => byInvite.value || !!linkCode || askInvite.value)
const domainHint = computed(() => {
  const domains = rules.value?.domains ?? []
  return domains.length ? t('register.domains', { domains: listText(domains.map((d) => `@${d}`)) }) : undefined
})
const subtitle = computed(() => (byInvite.value ? t('register.byInvite') : t(verify.value ? 'register.byCode' : 'register.hint')))
const linkNote = computed(() => {
  if (linkCode && rules.value?.invite === false) return { kind: 'warning' as const, text: t(byInvite.value ? 'register.linkDeadAsk' : 'register.linkDead') }
  return rules.value?.approval ? { kind: 'info' as const, text: t('register.approval') } : null
})

// ---------------------------------------------------------------- the emailed code

/** Seconds until another code may be requested. */
const wait = ref(0)
let timer: ReturnType<typeof setInterval> | undefined
function countdown(seconds: number) {
  clearInterval(timer)
  wait.value = seconds
  timer = setInterval(() => {
    wait.value -= 1
    if (wait.value <= 0) clearInterval(timer)
  }, 1000)
}
onBeforeUnmount(() => clearInterval(timer))

function fail(e: unknown, fallback: string) {
  error.value = errorText(e, fallback)
  const seconds = e instanceof ApiError ? (e.details as { retry_after?: unknown } | undefined)?.retry_after : undefined
  if (typeof seconds === 'number') countdown(seconds)
}

const invite = () => form.invite.trim() || undefined

async function sendCode() {
  sending.value = true
  error.value = notice.value = ''
  const email = form.email.trim()
  try {
    const sent = await unwrap(api.POST('/api/register/code', { body: { email, invite: invite() } }))
    notice.value = t('register.sent', { email, count: Math.round(sent.expires_in / 60) })
    countdown(sent.resend_after)
  } catch (e) {
    fail(e, t('register.sendFailed'))
  } finally {
    sending.value = false
  }
}

const ready = computed(
  () =>
    !!form.email.trim() &&
    (!verify.value || form.code.trim().length === 6) &&
    (!byInvite.value || !!form.invite.trim()) &&
    !!form.display_name.trim() &&
    form.password.length >= LEAST_PASSWORD,
)

async function submit() {
  if (!ready.value) return
  busy.value = true
  error.value = ''
  try {
    const result = await session.register({
      email: form.email.trim(),
      code: verify.value ? form.code.trim() : undefined,
      invite: invite(),
      display_name: form.display_name.trim(),
      password: form.password,
    })
    if (result.pending) waiting.value = result.user.email
    else await router.replace('/')
  } catch (e) {
    fail(e, t('register.failed'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AuthLayout :title="t('auth.register')" :subtitle="rules?.mode === 'closed' || waiting ? undefined : subtitle">
    <EmptyState v-if="waiting" icon="check" :title="t('register.waiting')" :description="t('register.waitingHint', { email: waiting })" />
    <EmptyState v-else-if="rules?.mode === 'closed'" icon="lock" :title="t('register.closed')" :description="t('register.closedHint')" />
    <EmptyState v-else-if="registration.isError.value" icon="cloudoff" :title="t('register.unknown')">
      <UiButton @click="registration.refetch()">{{ t('common.retry') }}</UiButton>
    </EmptyState>

    <form v-else-if="rules" @submit.prevent="submit">
      <AuthNote v-if="linkNote" :kind="linkNote.kind">{{ linkNote.text }}</AuthNote>
      <TextField v-if="showInvite" v-model="form.invite" name="invite" :label="t('register.invite')" placeholder="ABCDE-FGHJK" maxlength="40" />
      <div class="line">
        <TextField
          v-model="form.email"
          type="email"
          name="email"
          :label="t('auth.email')"
          :hint="domainHint"
          placeholder="you@example.com"
          autocomplete="email"
          autocapitalize="off"
        />
        <UiButton v-if="verify" :loading="sending" :disabled="!form.email.trim() || wait > 0" class="send" @click="sendCode">
          {{ wait > 0 ? t('register.again', { count: wait }) : t('register.send') }}
        </UiButton>
      </div>
      <TextField
        v-if="verify"
        v-model="form.code"
        name="code"
        :label="t('auth.code')"
        :placeholder="t('auth.sixDigits')"
        autocomplete="one-time-code"
        inputmode="numeric"
        maxlength="6"
      />
      <TextField v-model="form.display_name" name="display_name" :label="t('auth.name')" :placeholder="t('register.nameHint')" autocomplete="name" maxlength="80" />
      <TextField v-model="form.password" type="password" name="password" :label="t('auth.newPassword')" autocomplete="new-password" reveal />
      <AuthNote v-if="error">{{ error }}</AuthNote>
      <AuthNote v-else-if="notice" kind="info">{{ notice }}</AuthNote>
      <UiButton kind="primary" type="submit" wide class="submit" :loading="busy" :disabled="!ready">
        {{ t(rules.approval && !form.invite.trim() ? 'register.submit' : 'register.enter') }}
      </UiButton>
    </form>

    <p class="links">
      <UiButton v-if="rules && rules.mode === 'open' && !showInvite && !waiting" kind="link" @click="askInvite = true">{{ t('register.haveCode') }}</UiButton>
      <RouterLink :to="{ name: 'login' }" class="tp-link">{{ t(waiting ? 'register.back' : 'register.haveAccount') }}</RouterLink>
    </p>
  </AuthLayout>
</template>

<style scoped>
.line {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.line > :first-child {
  flex: 1;
}

.send {
  /* Beside the field, below its label. */
  margin-top: 38px;
}

.submit {
  margin-top: 20px;
}

.links {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 6px 20px;
  margin-top: 16px;
}
</style>
