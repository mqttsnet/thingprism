<script setup lang="ts">
import { computed } from 'vue'

import { useWindowActions } from '@/features/instances/useWindowActions'
import { vendor as vendorExtras } from '@/providers/registry'
import { traceLog } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import Halo from '@/shared/ui/Halo.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { SignIn } from '../../api'
import { askModelNames } from '../../modelNames'
import type { Provider } from '../../vendors'

/** It did not work: why, and the way on. Without the official tool trying again is none. */
const props = defineProps<{ signIn: SignIn; provider: Provider | undefined; /** The computer it was tried on. */ deviceId: string | null }>()
const emit = defineEmits<{ again: []; link: []; models: [names: string[]] }>()
const windows = useWindowActions()

const NO_TOOL = ['tool_not_found', 'tool_path_missing', 'tool_path_invalid', 'tool_store_only']
const noTool = computed(() => !!props.signIn.message && NO_TOOL.includes(props.signIn.message.code))
/** A window or a browser of that computer is not the only way: the link can be opened anywhere. */
const takesLink = computed(
  () => ['browser_missing', 'browser_named_missing'].includes(props.signIn.message?.code ?? '') && props.provider?.login_methods.includes('link'),
)
/** A key is not signed in with: what is wrong with it, and what to do. */
const byKey = computed(() => props.provider?.kind === 'api' && !!props.signIn.message)
const guide = computed(() => (props.provider ? vendorExtras(props.provider.id).installGuide : undefined))
const names = computed(() => ({ tool: props.provider?.name ?? '' }))

/** Whoever runs the service may know better than the page at its address. */
async function typeModels() {
  const names = await askModelNames('', [], t('common.add'))
  if (names?.length) emit('models', names)
}

async function locate() {
  if (!props.provider) return
  if (await windows.locate({ device_id: props.deviceId, provider: props.provider.id, open_mode: 'cli' })) emit('again')
}
</script>

<template>
  <Halo
    icon="warn"
    state="bad"
    :title="noTool ? t('signIn.noTool', names) : byKey ? reasonText(signIn.message) : t('signIn.failed')"
    :description="noTool ? t('signIn.noToolHint', names) : byKey ? reasonText(signIn.help) : reasonText(signIn.message) || t('signIn.expired')"
  >
    <div class="ways">
      <template v-if="noTool">
        <UiButton v-if="guide" kind="link" icon="open" @click="openExternal(guide)">{{ t('signIn.install', names) }}</UiButton>
        <UiButton v-if="deviceId" kind="link" icon="folder" @click="locate">{{ t('signIn.locate') }}</UiButton>
      </template>
      <UiButton v-if="byKey && signIn.message?.code === 'try_address_page'" kind="link" icon="edit" @click="typeModels">{{ t('accounts.models.addAnyway') }}</UiButton>
      <UiButton v-if="takesLink" kind="link" icon="copy" @click="emit('link')">{{ t('signIn.useLink') }}</UiButton>
      <UiButton v-if="traceLog(signIn.trace_id)" kind="link" @click="traceLog(signIn.trace_id)?.()">{{ t('common.viewLog') }}</UiButton>
    </div>
  </Halo>
</template>

<style scoped>
.ways {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 6px 18px;
}
</style>
