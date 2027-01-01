<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'

import { useGatewayApi, type GatewayTestOut } from '@/features/gateway/api'
import ModelPicker from '@/features/gateway/components/ModelPicker.vue'
import { useMakers } from '@/features/gateway/makers'
import { makersOf } from '@/features/gateway/models'
import { attempt } from '@/shared/api/attempt'
import type { Schemas } from '@/shared/api/client'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { elapsedText } from '@/shared/lib/time'
import Icon from '@/shared/ui/Icon.vue'
import TextField from '@/shared/ui/TextField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { cheapest } from '../../keyTest'
import { splitNames } from '../../modelNames'
import { unsavedKey, type SignInForm } from '../../signInForm'
import type { Provider } from '../../vendors'

/**
 * What is behind a key, before it is added: its models, and whether one of them works. Neither adds the key,
 * and neither is done before somebody presses its button, as both send the key.
 */
const props = defineProps<{ provider: Provider; disabled?: boolean }>()
const form = defineModel<SignInForm>({ required: true })

const api = useGatewayApi()
const { nameOf, iconOf } = useMakers()

const found = ref<Schemas['UnsavedKeyOut'] | null>(null)
const out = ref<GatewayTestOut | null>(null)
const busy = ref<'list' | 'test' | null>(null)
/** It has answered, after so many milliseconds; the rest is still being tried. */
const answers = ref<number | null>(null)
const model = ref('')
const typed = ref('')

const models = computed(() => found.value?.models ?? [])
const talking = computed(() => models.value.filter((m) => !m.makes))
const others = computed(() => models.value.length - talking.value.length)
const makers = computed(() => makersOf(talking.value).slice(0, 8))
const noList = computed(() => found.value?.problem?.code === 'try_no_list' || (!!found.value && !found.value.listed && !!typed.value))
/** What is in the way: of the list, or of the model that was asked. */
const wrong = computed(() => out.value ?? (found.value?.problem && !noList.value ? found.value : null))
const works = computed(() => !!out.value && !out.value.problem)

/** Everything that was found is about these settings, and no others. */
const asked = computed(() => JSON.stringify(unsavedKey(form.value, props.provider)))
let round = 0
watch(asked, () => {
  round += 1
  found.value = out.value = busy.value = null
  model.value = typed.value = ''
})
watch(typed, (text) => {
  form.value.models = splitNames(text)
  out.value = null
})
/** An answer is about the model that was asked. */
function choose(name: string) {
  model.value = name
  out.value = null
}

async function load() {
  const mine = ++round
  busy.value = 'list'
  out.value = null
  const answer = await attempt(api.readKey(unsavedKey(form.value, props.provider)), t('common.failed'))
  if (mine !== round) return
  busy.value = null
  found.value = answer?.value ?? null
  if (found.value?.listed && typed.value) typed.value = '' // names typed for a service without a list
  const names = talking.value.map((m) => m.name)
  if (!names.includes(model.value)) model.value = cheapest(names)
}

async function test() {
  const mine = ++round
  busy.value = 'test'
  out.value = answers.value = null
  const name = (noList.value ? splitNames(typed.value)[0] : model.value) || null
  const heard = (afterMs: number) => mine === round && (answers.value = afterMs)
  const answer = await attempt(api.testKey({ ...unsavedKey(form.value, props.provider), model: name }, heard), t('common.failed'))
  if (mine !== round) return
  busy.value = null
  out.value = answer?.value ?? null
}

/** The one thing that helps, where it can be done right here. The other fields are just above. */
const way = computed(() => {
  const { fix, format, near, problem } = out.value ?? {}
  if (fix === 'format' && format) return { label: t('accounts.test.useFormat', { name: String(problem?.params?.right ?? '') }), run: () => chooseFormat(format) }
  if (fix === 'model' && near && !noList.value) return { label: t('accounts.test.useModel', { name: near }), run: () => chooseNear(near) }
  return null
})
async function chooseFormat(format: string) {
  const kept = { found: found.value, model: model.value, typed: typed.value }
  form.value.options = { ...form.value.options, speaks: format }
  await nextTick() // the watcher above: what was found was about the other format
  found.value = kept.found
  model.value = kept.model
  typed.value = kept.typed
  await nextTick() // and the one that hands the names on
  await test()
}
async function chooseNear(name: string) {
  choose(name)
  await test()
}
</script>

<template>
  <section class="check">
    <div class="ways">
      <UiButton :icon="found ? 'refresh' : 'list'" :loading="busy === 'list'" :disabled="disabled || !!busy" @click="load">{{ t(found ? 'signIn.check.reload' : 'signIn.check.load') }}</UiButton>
      <UiButton icon="radar" :loading="busy === 'test'" :disabled="disabled || !!busy" @click="test">{{ t(out ? 'accounts.test.again' : 'signIn.check.test') }}</UiButton>
      <span v-if="!found && !out && !busy" class="tp-sub">{{ t('signIn.check.hint') }}</span>
    </div>
    <div v-if="found || out || busy" class="found" aria-live="polite">
      <template v-if="models.length">
        <p class="makers">
          <b>{{ t('signIn.check.found', { count: talking.length }) }}</b>
          <span v-for="maker in makers" :key="maker.id"><Icon v-if="iconOf(maker.id)" :name="iconOf(maker.id)!" :size="14" />{{ nameOf(maker.id) }} {{ maker.count }}</span>
          <span v-if="others">{{ t('signIn.check.others', { count: others }) }}</span>
        </p>
        <ModelPicker :model-value="model" :label="t('signIn.check.testWith')" :models="models" :disabled="!!busy" free @update:model-value="choose" />
      </template>
      <template v-else-if="noList">
        <p class="tp-sub">{{ reasonText(found?.problem) }}</p>
        <TextField v-model="typed" :label="t('accounts.models.title')" :hint="t('accounts.models.hint')" :placeholder="t('accounts.models.example')" :rows="2" mono />
      </template>

      <p v-if="busy" class="line tp-sub"><Icon name="refresh" :size="15" class="spin" />{{ busy === 'list' ? t('signIn.check.reading') : answers === null ? t('accounts.test.asking') : t('accounts.test.answers') }}</p>
      <div v-else-if="works" class="line good">
        <Icon name="check" :size="16" />
        <p>
          <b>{{ t(out?.makes ? 'accounts.test.worksEmbeddings' : 'accounts.test.works') }}</b>
          <span class="tp-sub">{{ [out?.model, elapsedText(out?.latency_ms ?? 0)].filter(Boolean).join(' · ') }}</span>
          <span class="tp-sub next">{{ t('signIn.check.ready') }}</span>
        </p>
      </div>
      <div v-else-if="wrong?.problem" class="line bad" role="alert">
        <Icon name="warn" :size="16" />
        <p>
          <b>{{ reasonText(wrong.problem) }}</b>
          <span class="tp-sub">{{ reasonText(wrong.help) }}</span>
          <span v-if="wrong.said" class="tp-sub said" :title="wrong.said">{{ t('accounts.test.said', { words: wrong.said }) }}</span>
        </p>
        <UiButton v-if="way" size="s" @click="way.run">{{ way.label }}</UiButton>
      </div>
    </div>
  </section>
</template>

<style scoped>
.check {
  margin-top: 10px;
}

.ways {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.found {
  display: grid;
  gap: 10px;
  margin-top: 10px;
  padding: 12px 14px 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
}

.found :deep(.field) {
  margin-top: 0;
}

.makers {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 14px;
  color: var(--tp-text-muted);
  font-size: 12.5px;
}

.makers b {
  color: var(--tp-text);
  font-size: 13.5px;
  font-weight: 600;
}

.makers span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-variant-numeric: tabular-nums;
}

.line {
  display: flex;
  align-items: flex-start;
  gap: 9px;
}

.line > p {
  display: grid;
  flex: 1;
  gap: 2px;
  min-width: 0;
}

.line b {
  font-weight: 600;
}

.line :deep(svg) {
  flex: none;
  margin-top: 2px;
}

.good > :deep(svg) {
  color: var(--tp-success);
}

.bad > :deep(svg) {
  color: var(--tp-warning);
}

.said {
  display: -webkit-box;
  overflow: hidden;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.spin {
  animation: tp-spin 0.9s linear infinite;
}
</style>
