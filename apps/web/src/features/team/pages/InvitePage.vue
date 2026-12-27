<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AuthLayout from '@/app/auth/AuthLayout.vue'
import { useSession } from '@/app/auth/session'
import { ApiError, errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import EmptyState from '@/shared/ui/EmptyState.vue'
import Icon from '@/shared/ui/Icon.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { acceptInvitation, getInvitation } from '../api'

/** An invitation link: join as the signed-in user, or create an account and join. */
const route = useRoute()
const router = useRouter()
const session = useSession()
const token = computed(() => String(route.params.token))
const info = useQuery({ queryKey: computed(() => ['invitation', token.value]), queryFn: () => getInvitation(token.value), retry: false })
const invitation = computed(() => info.data.value)

const form = reactive({ email: '', display_name: '', password: '' })
const joining = ref(false)
const problem = ref('')
/** The invited address already has an account: sign in, come back here and join. */
const emailTaken = ref(false)

watch(
  () => invitation.value?.email,
  (email) => email && (form.email = email),
  { immediate: true },
)

const loginLink = computed(() => ({ name: 'login', query: { redirect: route.fullPath } }))

async function join() {
  joining.value = true
  problem.value = ''
  emailTaken.value = false
  const body = session.user ? {} : { ...form, email: form.email.trim(), display_name: form.display_name.trim() }
  try {
    const workspace = await acceptInvitation(token.value, body)
    await session.load()
    await router.replace({ name: 'home', params: { workspaceId: workspace.id } })
  } catch (error) {
    if (error instanceof ApiError && error.code === 'email_taken') emailTaken.value = true
    else problem.value = errorText(error, t('team.join.failed'))
  } finally {
    joining.value = false
  }
}
</script>

<template>
  <AuthLayout :title="t('team.join.title')" :subtitle="invitation ? t('team.join.subtitle', { workspace: invitation.workspace_name }) : ''">
    <Icon v-if="info.isPending.value" name="refresh" class="loading" />
    <EmptyState v-else-if="!invitation" icon="x" :title="t('team.join.invalid')" :description="t('team.join.invalidHint')" />
    <template v-else>
      <p class="line">
        {{ t('team.join.offer', { name: invitation.inviter_name ?? t('team.join.someone'), role: t(`roles.${invitation.role}`) }) }}
      </p>
      <p class="tp-sub line">{{ t(`team.roleHint.${invitation.role}`) }}</p>
      <EmptyState
        v-if="invitation.status !== 'pending'"
        :title="t(`team.join.${invitation.status}`)"
        :description="t('team.join.askAgain')"
        data-testid="invite-unusable"
      />
      <form v-else @submit.prevent="join">
        <p v-if="session.user" class="line">{{ t('team.join.signedInAs', { name: session.user.display_name, email: session.user.email }) }}</p>
        <template v-else>
          <TextField v-model="form.email" type="email" name="email" :label="t('team.email')" autocomplete="username" :disabled="!!invitation.email" />
          <TextField v-model="form.display_name" name="name" :label="t('team.join.name')" :placeholder="t('team.join.nameHint')" maxlength="80" />
          <TextField
            v-model="form.password"
            type="password"
            name="password"
            :label="t('team.join.password')"
            :placeholder="t('team.join.passwordHint')"
            autocomplete="new-password"
          />
        </template>
        <p v-if="problem" class="tp-warn note" role="alert">{{ problem }}</p>
        <p v-if="emailTaken" class="note" role="alert" data-testid="invite-email-taken">
          {{ t('team.join.taken', { email: form.email.trim() }) }}
          <RouterLink :to="loginLink">{{ t('team.join.signIn') }}</RouterLink>
        </p>
        <UiButton kind="primary" wide type="submit" :loading="joining" class="submit" data-testid="invite-accept">
          {{ t(session.user ? 'team.join.action' : 'team.join.create') }}
        </UiButton>
        <p v-if="!session.user" class="tp-sub line">
          <RouterLink :to="loginLink">{{ t('team.join.signIn') }}</RouterLink>
        </p>
      </form>
    </template>
  </AuthLayout>
</template>

<style scoped>
.line {
  margin-bottom: 10px;
  text-align: center;
}

.note {
  margin-top: 12px;
}

.submit {
  margin: 18px 0 12px;
}

.loading {
  margin: 20px auto;
  animation: tp-spin 1s linear infinite;
}
</style>
