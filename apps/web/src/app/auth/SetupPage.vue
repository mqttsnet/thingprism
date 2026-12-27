<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import RadioList from '@/shared/ui/RadioList.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import AuthLayout from './AuthLayout.vue'
import AuthNote from './AuthNote.vue'
import { useSession, type SetupForm } from './session'

/** 初始化: the first person, who is the super administrator, and the first workspace. */
const session = useSession()
const router = useRouter()

// The desktop app opens /setup#setup_token=… so local users never have to look the token up.
// A fragment is never sent to the server; drop it from the address bar once read.
const tokenFromHash = new URLSearchParams(window.location.hash.slice(1)).get('setup_token') ?? ''
if (tokenFromHash) window.history.replaceState(window.history.state, '', window.location.pathname)

const form = reactive({
  setup_token: tokenFromHash,
  email: '',
  display_name: '',
  password: '',
  workspace_name: t('setup.myWorkspace'),
})
/** Who else will use this server; it can be changed later under 设置 → 管理. */
const AUDIENCES = ['closed', 'invite', 'open'] as const
const registration = ref<NonNullable<SetupForm['registration']>>('closed')
const busy = ref(false)
const error = ref('')

async function submit() {
  busy.value = true
  error.value = ''
  try {
    await session.setup({ ...form, registration: registration.value })
    await router.replace('/')
  } catch (e) {
    error.value = errorText(e, t('setup.failed'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AuthLayout :title="t('setup.title')" :subtitle="t('setup.hint')" :width="480">
    <form @submit.prevent="submit">
      <template v-if="!tokenFromHash">
        <TextField v-model="form.setup_token" name="setup_token" :label="t('setup.token')" mono />
        <p class="tp-sub hint">{{ t('setup.tokenHint') }}</p>
        <code class="tp-sub">docker compose exec thingprism cat /data/setup-token</code>
      </template>
      <div class="pair">
        <TextField v-model="form.email" type="email" name="email" :label="t('auth.email')" autocomplete="username" autocapitalize="off" />
        <TextField v-model="form.display_name" name="display_name" :label="t('auth.name')" autocomplete="name" maxlength="80" />
      </div>
      <TextField v-model="form.password" type="password" name="password" :label="t('auth.newPassword')" autocomplete="new-password" reveal />
      <TextField v-model="form.workspace_name" name="workspace_name" :label="t('setup.workspace')" maxlength="80" />
      <RadioList
        v-model="registration"
        :label="t('setup.audience')"
        :options="AUDIENCES.map((value) => ({ value, label: t(`setup.audiences.${value}.label`), hint: t(`setup.audiences.${value}.hint`) }))"
      />
      <AuthNote v-if="error">{{ error }}</AuthNote>
      <UiButton kind="primary" type="submit" wide class="submit" :loading="busy">{{ t('setup.action') }}</UiButton>
    </form>
  </AuthLayout>
</template>

<style scoped>
.pair {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 0 12px;
}

.hint {
  margin-top: 6px;
}

code {
  overflow-wrap: anywhere;
  font-family: var(--tp-mono);
  user-select: all;
}

.submit {
  margin-top: 20px;
}
</style>
