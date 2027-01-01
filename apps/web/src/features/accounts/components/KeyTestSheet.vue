<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useGatewayApi, useGatewayModels, type GatewayTestOut } from '@/features/gateway/api'
import ModelPicker from '@/features/gateway/components/ModelPicker.vue'
import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { useLast } from '@/shared/lib/useLast'
import { elapsedText } from '@/shared/lib/time'
import Halo from '@/shared/ui/Halo.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccounts } from '../api'
import { cheapest, useKeyTest } from '../keyTest'
import { useAccountActions } from '../useAccountActions'
import { useAccountRights } from '../useAccountRights'
import EndpointSheet from './drawer/EndpointSheet.vue'

/** 测试: does this key work, and if not, the one thing to do about it. Nothing is asked before the button. */
const flow = useKeyTest()
const api = useGatewayApi()
const accounts = useAccounts()
const models = useGatewayModels()
const actions = useAccountActions()
const rights = useAccountRights()

const open = computed({ get: () => flow.request !== null, set: (is) => is || flow.close() })
/** Stays on the page while the sheet leaves. */
const request = useLast(() => flow.request ?? undefined)
const byAccount = computed(() => request.value?.kind === 'account')

const model = ref('')
const busy = ref(false)
const out = ref<GatewayTestOut | null>(null)
/** It has answered, after so many milliseconds; the rest is still being tried. */
const answers = ref<number | null>(null)
const editing = ref(false)

const accountId = computed(() => (request.value?.kind === 'account' ? request.value.accountId : out.value?.account_id) ?? null)
const account = computed(() => (accountId.value ? accounts.byId.value.get(accountId.value) : undefined))
const mayChange = computed(() => !!account.value && rights.mayChange(account.value))
const choices = computed(() => (models.data.value ?? []).filter((m) => !m.alias_of && (!m.makes || m.makes === 'embeddings') && m.order.some((s) => s.account_id === accountId.value)))
const names = computed(() => choices.value.map((m) => m.name))

let round = 0
watch(
  () => flow.request,
  (next) => {
    round += 1
    if (!next) return
    out.value = null
    busy.value = editing.value = false
    model.value = next.kind === 'model' ? next.name : cheapest(names.value)
  },
)
/** The list may come after the sheet, or with the first test. */
watch(names, (list) => {
  if (byAccount.value && !model.value) model.value = cheapest(list)
})
/** Another key or address: the answer was about the old one. */
watch([() => account.value?.base_url, () => account.value?.key_hint], () => {
  if (!busy.value && byAccount.value) out.value = null
})
/** An answer is about the model that was asked. */
function choose(name: string) {
  model.value = name
  out.value = null
}

async function run() {
  const mine = round
  busy.value = true
  out.value = null
  answers.value = null
  const name = model.value.trim() || null
  const heard = (afterMs: number) => mine === round && (answers.value = afterMs)
  const answer = await attempt(api.testModel({ model: name, account_id: byAccount.value ? accountId.value : null }, heard), t('common.failed'))
  if (mine !== round) return // closed, or opened for another one
  busy.value = false
  out.value = answer?.value ?? null
  if (byAccount.value && !name) model.value = out.value?.model ?? ''
}

async function chooseFormat() {
  const format = out.value?.format
  if (!account.value || !format) return
  if (await actions.change(account.value, { options: { ...(account.value.options ?? {}), speaks: format } })) await run()
}
async function chooseNear() {
  choose(out.value?.near ?? model.value)
  await run()
}
async function changeProxy() {
  if (account.value && (await actions.setProxy([account.value]))) out.value = null
}

/** The one thing that helps, where it can be done from here. */
const way = computed(() => {
  const found = out.value
  if (!found?.fix || !mayChange.value) return null
  if (found.fix === 'format' && found.format) return { label: t('accounts.test.useFormat', { name: String(found.problem?.params?.right ?? '') }), run: chooseFormat }
  if (found.fix === 'model' && found.near && byAccount.value) return { label: t('accounts.test.useModel', { name: found.near }), run: chooseNear }
  if (found.fix === 'address' || found.fix === 'key') return { label: t(`accounts.test.change.${found.fix}`), run: () => (editing.value = true) }
  if (found.fix === 'proxy') return { label: t('accounts.test.change.proxy'), run: changeProxy }
  return null
})
/** Something is to be said, and nothing is broken. */
const partly = computed(() => !!out.value && (out.value.works || out.value.problem?.code === 'try_other_purpose') && !out.value.fix)
const answered = computed(() => out.value && [out.value.model, byAccount.value ? '' : out.value.account_name, elapsedText(out.value.latency_ms ?? 0)].filter(Boolean).join(' · '))
</script>

<template>
  <Sheet v-model:open="open" :title="t('accounts.test.title', { name: request?.name ?? '' })" :description="t('accounts.test.hint')" :width="560">
    <template v-if="byAccount">
      <ModelPicker v-if="names.length" :model-value="model" :label="t('gateway.column.model')" :models="choices" :disabled="busy" free @update:model-value="choose" />
      <TextField v-else :model-value="model" :label="t('accounts.test.model')" :hint="out ? undefined : t('accounts.test.modelHint')" autocomplete="off" mono @update:model-value="choose" />
    </template>
    <Halo v-if="busy && answers !== null" icon="chat" state="running" :title="t('accounts.test.answers')" :description="elapsedText(answers)" />
    <Halo v-else-if="busy" icon="chat" state="running" :title="t('accounts.test.asking')" />
    <Halo v-else-if="out && !out.problem" icon="check" state="good" :title="t(out.makes ? 'accounts.test.worksEmbeddings' : 'accounts.test.works')" :description="answered ?? undefined" />
    <Halo v-else-if="out" :icon="partly ? 'chat' : 'warn'" :state="partly ? undefined : 'bad'" :title="reasonText(out.problem)" :description="reasonText(out.help)">
      <p v-if="out.said" class="said tp-sub" :title="out.said">{{ t('accounts.test.said', { words: out.said }) }}</p>
    </Halo>
    <template #footer>
      <div class="ways">
        <UiButton v-if="way" kind="primary" wide :disabled="busy" @click="way.run">{{ way.label }}</UiButton>
        <UiButton v-if="out && !out.problem" kind="primary" wide @click="open = false">{{ t('common.done') }}</UiButton>
        <UiButton :kind="way || (out && !out.problem) ? 'soft' : 'primary'" wide :loading="busy" @click="run">
          {{ t(out ? 'accounts.test.again' : 'accounts.test.start') }}
        </UiButton>
      </div>
    </template>
  </Sheet>
  <EndpointSheet v-if="account && account.kind === 'api'" v-model:open="editing" :account="account" />
</template>

<style scoped>
.said {
  display: -webkit-box;
  overflow: hidden;
  max-width: 100%;
  margin-top: 6px;
  font-size: 12px;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
}

.ways {
  display: grid;
  gap: 8px;
}
</style>
