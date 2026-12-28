<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { api, ApiError, errorText, unwrap, type Schemas } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import { dateTimeText } from '@/shared/lib/time'
import EmptyState from '@/shared/ui/EmptyState.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import AuthLayout from './AuthLayout.vue'
import AuthNote from './AuthNote.vue'
import { newPasswordProblem } from './newPassword'
import { useSession } from './session'

/**
 * Where the link from an administrator leads (/new-password#<token>): the person chooses the password, and
 * nobody else sees it. The token stands behind the # so that no server logs it; it leaves the address bar
 * at once and is kept only here.
 */
const token = window.location.hash.slice(1)
const session = useSession()
const router = useRouter()
// By the router and not by history.replaceState: it keeps the whole address in history.state as well.
if (token) void router.replace({ hash: '' })

type State = 'looking' | 'form' | 'gone' | 'unknown' | 'done'
const state = ref<State>(token ? 'looking' : 'gone')
const whose = ref<Schemas['PasswordLinkOut'] | null>(null)
const form = reactive({ next: '', repeat: '' })
const busy = ref(false)
const refused = ref('')

const problem = computed(() => newPasswordProblem(form.next, form.repeat))
const ready = computed(() => !!form.next && !!form.repeat && !problem.value)
const isOver = (error: unknown) => error instanceof ApiError && error.status === 410

async function look() {
  state.value = 'looking'
  try {
    whose.value = await unwrap(api.POST('/api/auth/password-link/look', { body: { token } }))
    state.value = 'form'
  } catch (error) {
    state.value = isOver(error) ? 'gone' : 'unknown'
  }
}
if (token) void look()

async function save() {
  if (!ready.value) return
  busy.value = true
  refused.value = ''
  try {
    await unwrap(api.PUT('/api/auth/password-link', { body: { token, new_password: form.next } }))
    // Whoever was signed in here with the old password is not any more.
    await session.load().catch(() => undefined)
    state.value = 'done'
  } catch (error) {
    if (isOver(error)) state.value = 'gone'
    else refused.value = errorText(error, t('newPassword.failed'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AuthLayout :title="t('newPassword.title')" :subtitle="state === 'form' ? whose?.email : undefined">
    <EmptyState v-if="state === 'done'" icon="check" good :title="t('newPassword.done')" :description="t('newPassword.doneHint')">
      <UiButton kind="primary" @click="router.replace({ name: 'login' })">{{ t('newPassword.signIn') }}</UiButton>
    </EmptyState>
    <EmptyState v-else-if="state === 'gone'" icon="clock" :title="t('newPassword.gone')" :description="t('newPassword.goneHint')" />
    <EmptyState v-else-if="state === 'unknown'" icon="cloudoff" :title="t('newPassword.unknown')">
      <UiButton @click="look">{{ t('common.retry') }}</UiButton>
    </EmptyState>
    <p v-else-if="state === 'looking'" class="tp-sub" role="status">{{ t('newPassword.looking') }}</p>
    <form v-else @submit.prevent="save">
      <!-- For password managers: whose password it is. -->
      <input type="text" name="username" autocomplete="username" :value="whose?.email" readonly hidden />
      <TextField v-model="form.next" type="password" :label="t('account.password.next')" autocomplete="new-password" reveal autofocus />
      <TextField v-model="form.repeat" type="password" :label="t('account.password.repeat')" autocomplete="new-password" reveal />
      <AuthNote v-if="refused || problem">{{ refused || problem }}</AuthNote>
      <UiButton kind="primary" wide type="submit" class="go" :loading="busy" :disabled="!ready">{{ t('newPassword.save') }}</UiButton>
      <p v-if="whose" class="tp-sub until">{{ t('newPassword.until', { time: dateTimeText(whose.expires_at) }) }}</p>
    </form>
  </AuthLayout>
</template>

<style scoped>
.go {
  margin-top: 18px;
}

.until {
  margin-top: 12px;
  text-align: center;
}
</style>
