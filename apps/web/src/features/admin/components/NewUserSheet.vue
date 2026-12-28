<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed, reactive, ref, watch } from 'vue'

import AuthNote from '@/app/auth/AuthNote.vue'
import { LEAST_PASSWORD } from '@/app/auth/newPassword'
import type { PlatformRole } from '@/app/navigation'
import { errorText } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import Segmented from '@/shared/ui/Segmented.vue'
import SelectField from '@/shared/ui/SelectField.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { createUser } from '../api'
import { PLATFORM_ROLES, useUserActions } from '../useUserActions'

/**
 * A user made by an administrator, with a workspace of their own. They choose the password themselves, by a
 * link they get by mail; the super administrator may also set a first one and pass it on.
 */
const open = defineModel<boolean>('open', { required: true })
const client = useQueryClient()
const { isSuperadmin, canSendLinks } = useUserActions()

const EMPTY = { email: '', display_name: '', password: '', platform_role: 'user' as PlatformRole }
const form = reactive({ ...EMPTY })
/** Whether the person gets the link; what cannot be chosen is not asked. */
const WAYS = ['link', 'set'] as const
const way = ref<(typeof WAYS)[number]>('link')
const byLink = computed(() => !isSuperadmin.value || (canSendLinks.value && way.value === 'link'))
const busy = ref(false)
const refused = ref('')
watch(open, (is) => {
  if (!is) return
  Object.assign(form, EMPTY)
  way.value = 'link'
})
watch(form, () => (refused.value = ''))
const withPassword = computed(() => (byLink.value ? canSendLinks.value : form.password.length >= LEAST_PASSWORD))
const ready = computed(() => !!form.email.trim() && !!form.display_name.trim() && withPassword.value)

async function create() {
  if (!ready.value) return
  busy.value = true
  try {
    const user = await createUser({
      email: form.email.trim(),
      display_name: form.display_name.trim(),
      platform_role: form.platform_role,
      password: byLink.value ? undefined : form.password,
    })
    open.value = false
    toastDone(t(byLink.value ? 'admin.user.madeWithLink' : 'admin.user.made', { name: user.display_name }))
    void client.invalidateQueries({ queryKey: ['admin-users'] })
  } catch (error) {
    refused.value = errorText(error, t('common.failed'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('admin.user.add')" :description="t('admin.user.addHint')">
    <form id="tp-new-user" @submit.prevent="create">
      <TextField v-model="form.email" type="email" :label="t('auth.email')" placeholder="name@example.com" autofocus />
      <TextField v-model="form.display_name" :label="t('auth.name')" maxlength="80" />
      <Segmented
        v-if="isSuperadmin && canSendLinks"
        v-model="way"
        class="way"
        :label="t('auth.password')"
        :options="WAYS.map((value) => ({ value, label: t(`admin.user.passwordWay.${value}`) }))"
        fill
      />
      <AuthNote v-if="byLink" :kind="canSendLinks ? 'info' : 'warning'">{{ t(canSendLinks ? 'admin.user.newByLink' : 'admin.user.noLinks') }}</AuthNote>
      <TextField
        v-else
        v-model="form.password"
        type="password"
        :label="t('auth.newPassword')"
        :hint="t('admin.user.passwordPass')"
        autocomplete="new-password"
        reveal
      />
      <SelectField
        v-if="isSuperadmin"
        v-model="form.platform_role"
        :label="t('admin.user.role')"
        :hint="t(`admin.user.roleHint.${form.platform_role}`)"
        :options="PLATFORM_ROLES.map((value) => ({ value, label: t(`platformRoles.${value}`) }))"
      />
      <AuthNote v-if="refused">{{ refused }}</AuthNote>
    </form>
    <template #footer>
      <UiButton kind="primary" wide type="submit" form="tp-new-user" :loading="busy" :disabled="!ready">{{ t('admin.user.create') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.way {
  margin-top: 16px;
}
</style>
