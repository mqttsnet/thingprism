<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import type { Provider } from '@/features/accounts/vendors'
import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { inDesktopApp, pickFolder } from '@/shared/native/desktop'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import OptionList from '@/shared/ui/OptionList.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useToolkitApi, type Kind, type ToolkitPreview } from '../api'
import EnabledFor from './EnabledFor.vue'

/** 添加: paste where it is, look at what it does, then decide who gets it. Rules are written here. */
const props = defineProps<{ kind: Kind; tools: readonly Provider[] }>()
const open = defineModel<boolean>('open', { required: true })
const api = useToolkitApi()
const { allowed } = useWorkspace()

const text = ref('')
const name = ref('')
const preview = shallowRef<ToolkitPreview | null>(null)
const off = ref(new Set<string>())
const enabledFor = ref<string[]>([])
const share = ref(false)
const busy = ref(false)

watch(open, (is) => {
  if (!is) return
  text.value = name.value = ''
  preview.value = null
  off.value = new Set()
  enabledFor.value = props.tools.map((p) => p.id)
  share.value = false
})

/** Several things in one place: one of them is looked at next. */
const choices = computed(() => (preview.value?.choices ?? []).map((c) => ({ value: c.text, label: c.name, hint: c.description })))
const step = computed(() => (!preview.value ? 'paste' : choices.value.length ? 'choose' : 'decide'))

async function check(what = text.value) {
  busy.value = true
  const answer = await attempt(api.check(props.kind, what.trim()), t('common.failed'))
  busy.value = false
  if (!answer) return
  text.value = what
  preview.value = answer.value
  name.value = answer.value.name
}

async function add() {
  busy.value = true
  const tools = preview.value?.tools.map((tool) => ({ ...tool, enabled: !off.value.has(tool.name) })) ?? null
  const answer = await attempt(
    api.add({ kind: props.kind, text: text.value.trim(), name: name.value.trim() || null, enabled_for: enabledFor.value, tools: tools?.length ? tools : null, share: share.value }),
    t('common.failed'),
  )
  busy.value = false
  if (!answer) return
  open.value = false
  toastDone(t('toolkit.added', { name: answer.value.name }))
}

/** A folder of this computer, chosen in the system's dialog. */
async function pick() {
  const folder = await pickFolder(t('toolkit.pickFolder')).catch(() => null)
  if (folder) await check(folder)
}

const setFor = (id: string, on: boolean) => (enabledFor.value = on ? [...enabledFor.value, id] : enabledFor.value.filter((x) => x !== id))
const description = computed(() => {
  const p = preview.value
  if (!p) return t(`toolkit.add.${props.kind}.hint`)
  if (choices.value.length) return t('toolkit.chooseOne')
  if (p.problem) return reasonText(p.problem)
  if (p.kind === 'mcp') return t('toolkit.answers', { count: p.tools.length, tokens: formatTokens(p.tokens ?? 0) })
  return p.scripts ? t('toolkit.scripts', { count: p.scripts }) : t('toolkit.noScripts')
})
const rule = computed(() => props.kind === 'rule')
</script>

<template>
  <Sheet v-model:open="open" :title="preview && !choices.length ? preview.name : t(`toolkit.add.${kind}.title`)" :description="description">
    <form v-if="step === 'paste'" id="tp-toolkit" @submit.prevent="rule ? add() : check()">
      <TextField v-if="rule" v-model="name" :label="t('common.name')" :placeholder="t('toolkit.add.rule.nameExample')" autofocus />
      <TextField v-model="text" :label="t(rule ? 'toolkit.content' : 'toolkit.where')" :placeholder="t(`toolkit.add.${kind}.example`)" :rows="5" mono :autofocus="!rule" autocomplete="off" />
    </form>
    <UiButton v-if="step === 'paste' && kind === 'skill' && inDesktopApp()" kind="link" icon="folder" @click="pick">{{ t('toolkit.pickFolder') }}</UiButton>
    <OptionList v-else-if="step === 'choose'" :options="choices" :label="t('toolkit.chooseOne')" @choose="check" />
    <template v-else-if="preview">
      <p v-if="preview.problem" class="tp-sub tp-warn gap">{{ t('toolkit.addAnyway') }}</p>
      <TextField v-model="name" :label="t('common.name')" />
      <DrawerSection v-if="preview.tools.length" :title="t('toolkit.canDo')" class="gap">
        <div class="tools">
          <label v-for="tool in preview.tools" :key="tool.name" :title="tool.description">
            <input type="checkbox" class="tp-checkbox" :checked="!off.has(tool.name)" @change="off.delete(tool.name) || off.add(tool.name)" />{{ tool.name }}
          </label>
        </div>
      </DrawerSection>
    </template>
    <template v-if="rule || step === 'decide'">
      <DrawerSection :title="t('toolkit.forWhom')" class="gap"><EnabledFor :tools="tools" :on="enabledFor" @change="setFor" /></DrawerSection>
      <SettingRow v-if="allowed('toolkit.share')" :title="t('toolkit.share')" :description="t('toolkit.shareHint')" dense><UiSwitch v-model="share" :label="t('toolkit.share')" /></SettingRow>
    </template>
    <template v-if="step !== 'choose'" #footer>
      <UiButton v-if="step === 'decide'" kind="primary" wide :loading="busy" @click="add">{{ t('common.add') }}</UiButton>
      <UiButton v-else kind="primary" type="submit" form="tp-toolkit" wide :disabled="!text.trim()" :loading="busy">{{ t(rule ? 'common.add' : 'toolkit.check') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.gap {
  margin-top: 16px;
}

.tools {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.tools label {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 34px;
  padding: 0 12px;
  border-radius: var(--tp-radius-m);
  background: var(--tp-soft);
  font-size: 13px;
  cursor: pointer;
}
</style>
