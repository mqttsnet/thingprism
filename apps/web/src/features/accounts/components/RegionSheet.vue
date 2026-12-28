<script setup lang="ts">
import { computed, reactive, watch } from 'vue'

import { useProxies } from '@/features/proxies/api'
import { attempt } from '@/shared/api/attempt'
import { countryName } from '@/shared/icons/flags'
import { t } from '@/shared/i18n/text'
import { computerLanguage, computerZone, languageText, LANGUAGES, TIME_ZONES, zoneClock, zoneText } from '@/shared/lib/region'
import { useLast } from '@/shared/lib/useLast'
import { useNow } from '@/shared/lib/useNow'
import Flag from '@/shared/ui/Flag.vue'
import Icon from '@/shared/ui/Icon.vue'
import SelectField, { type SelectOption } from '@/shared/ui/SelectField.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useAccountApi, type Account } from '../api'
import { COMPUTER, timezoneOf, zoneGap } from '../region'

/** Time zone and language of one account's windows: automatic, like the computer, or chosen. */
const props = defineProps<{ account: Account | null }>()
const open = defineModel<boolean>('open', { required: true })

const proxies = useProxies()
const api = useAccountApi()
const now = useNow()
const shown = useLast(() => props.account)

/** Empty stands for automatic: a select has no null. */
const form = reactive({ timezone: '', locale: '', cli: false })
watch(open, (is) => {
  const { account } = props
  if (is && account) Object.assign(form, { timezone: account.timezone ?? '', locale: account.locale ?? '', cli: account.cli_timezone })
})

const exit = computed(() => (shown.value?.proxy_id ? proxies.byId.value.get(shown.value.proxy_id)?.exit : null))
const place = computed(() => [exit.value?.country && countryName(exit.value.country), exit.value?.city].filter(Boolean).join(' · '))
const zone = computed(() => timezoneOf({ timezone: form.timezone || null }, exit.value).value)
const gap = computed(() => (form.timezone ? zoneGap(zone.value, exit.value, now.value) : 0))

/** Automatic and the computer's own first, then the list, and whatever was chosen before. */
function choices(values: readonly string[], chosen: string, automatic: string, computer: string, text: (value: string) => string): SelectOption[] {
  const known = !chosen || chosen === COMPUTER || values.includes(chosen)
  return [
    { value: '', label: t('accounts.region.automatic', { value: text(automatic) }) },
    { value: COMPUTER, label: `${t('accounts.region.computer')} · ${text(computer)}` },
    ...[...values, ...(known ? [] : [chosen])].map((value) => ({ value, label: text(value) })),
  ]
}
const zones = computed(() =>
  choices(TIME_ZONES, form.timezone, exit.value?.timezone ?? computerZone(), computerZone(), (value) => zoneText(value, now.value)),
)
const languages = computed(() =>
  choices(LANGUAGES, form.locale, exit.value?.locale ?? computerLanguage(), computerLanguage(), languageText),
)

async function save() {
  if (!shown.value) return
  const body = { timezone: form.timezone || null, locale: form.locale || null, cli_timezone: form.cli }
  if (!(await attempt(api.update(shown.value.id, body), t('common.failed')))) return
  open.value = false
  toastDone(t('accounts.region.saved'))
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('accounts.region.title')" :description="t('accounts.region.description', { name: shown?.name ?? '' })">
    <div class="place">
      <Flag v-if="exit?.country" :country="exit.country" size="l" />
      <Icon v-else name="laptop" />
      <span class="words">
        <b>{{ place || t('accounts.region.noProxy') }}</b>
        <span class="tp-sub">{{ exit ? t('accounts.region.fromExit', { ip: exit.ip ?? '' }) : t('accounts.region.fromComputer') }}</span>
      </span>
      <span class="tp-sub tp-number">{{ zoneClock(zone, now) }}</span>
    </div>
    <SelectField v-model="form.timezone" :label="t('accounts.drawer.timezone')" :options="zones" />
    <p v-if="gap" class="tp-sub tp-warn gap">{{ t('accounts.region.differs', { count: gap }) }}</p>
    <SelectField v-model="form.locale" :label="t('accounts.drawer.locale')" :options="languages" />
    <SettingRow v-if="shown?.kind === 'tool'" :title="t('accounts.region.cli')" :description="t('accounts.region.cliHint')" class="cli">
      <UiSwitch v-model="form.cli" :label="t('accounts.region.cli')" />
    </SettingRow>
    <template #footer><UiButton kind="primary" wide @click="save">{{ t('common.save') }}</UiButton></template>
  </Sheet>
</template>

<style scoped>
.place {
  display: flex;
  align-items: center;
  gap: 14px;
  min-height: 54px;
  margin-top: 14px;
  padding: 0 14px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

b {
  font-weight: 600;
}

.gap {
  margin-top: 8px;
}

.cli {
  margin-top: 10px;
}
</style>
