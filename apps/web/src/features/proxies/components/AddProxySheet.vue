<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import Banner from '@/shared/ui/Banner.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import TextField from '@/shared/ui/TextField.vue'
import { toastDone, toastInfo } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useProxyApi, useProxySettings, type Proxy } from '../api'
import { qualityLevel } from '../state'
import { placeText } from '../texts'
import SourceField from './SourceField.vue'

/** 添加代理: one address. It is checked on the way in; the answer says where it leads. */
const emit = defineEmits<{ added: [proxy: Proxy] }>()
const open = defineModel<boolean>('open', { required: true })
const api = useProxyApi()
const settings = useProxySettings()

const address = ref('')
const name = ref('')
const source = ref('')
const expiresOn = ref('')
const asDefault = ref(false)
const tried = ref(false)
const busy = ref(false)

const local = useQuery({ queryKey: ['local-proxies'], queryFn: api.localProxies, enabled: open, retry: false })
const locals = computed(() => (address.value ? [] : (local.data.value ?? []).filter((p) => !p.added)))

watch(open, (is) => {
  if (!is) return
  address.value = name.value = source.value = expiresOn.value = ''
  asDefault.value = false
  tried.value = false
})

function useLocal(p: NonNullable<typeof local.data.value>[number]) {
  address.value = `${p.kind}://${p.host}:${p.port}`
  name.value = p.program || t('proxies.localName')
}

/** 「出口在美国 · 洛杉矶，机房 IP，纯净度 71」, as much of it as is known. */
function result(proxy: Proxy): string {
  const place = placeText(proxy.exit)
  if (!place) return t('proxies.added', { name: proxy.name })
  const q = proxy.quality
  return [
    t('proxies.leadsTo', { place }),
    q?.type && t(`proxies.quality.type.${q.type}`),
    q?.score != null && t('proxies.scored', { score: q.score, level: t(`proxies.quality.level.${qualityLevel(q.score)}`) }),
  ]
    .filter(Boolean)
    .join(t('proxies.comma'))
}

async function add() {
  tried.value = true
  if (!address.value.trim()) return
  busy.value = true
  const body = {
    address: address.value.trim(),
    name: name.value.trim() || null,
    quality_source: source.value || null,
    expires_on: expiresOn.value || null,
    on_down: 'pause' as const,
    hold_on_country_change: true,
  }
  const answer = await attempt(api.create(body), t('common.failed'))
  if (answer && asDefault.value && settings.data.value) {
    await attempt(api.saveSettings({ ...settings.data.value, default_proxy_id: answer.value.id }), t('common.failed'))
  }
  busy.value = false
  if (!answer) return
  open.value = false
  if (answer.value.state === 'down') toastInfo(t('proxies.addedDown', { name: answer.value.name }))
  else toastDone(result(answer.value))
  emit('added', answer.value)
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('proxies.add')" :description="t('proxies.addHint')">
    <Banner v-for="found in locals" :key="`${found.kind}:${found.host}:${found.port}`" icon="laptop" class="local">
      <b>{{ found.program ? t('proxies.localFoundNamed', { program: found.program }) : t('proxies.localFound') }}</b>
      <span class="tp-sub tp-number"> {{ found.kind }}://{{ found.host }}:{{ found.port }}</span>
      <template #action><UiButton size="s" @click="useLocal(found)">{{ t('proxies.useIt') }}</UiButton></template>
    </Banner>
    <form id="tp-add-proxy" @submit.prevent="add">
      <TextField
        v-model="address"
        :label="t('proxies.address')"
        :placeholder="t('proxies.addressExample')"
        :error="tried && !address.trim() ? t('proxies.addressMissing') : null"
        autocomplete="off"
        mono
        autofocus
      />
      <TextField v-model="name" :label="t('common.name')" :placeholder="t('proxies.nameHint')" autocomplete="off" />
      <TextField v-model="expiresOn" :label="t('proxies.expiry')" :placeholder="t('proxies.expiryHint')" type="date" />
      <SourceField v-model="source" />
      <SettingRow :title="t('proxies.makeDefaultOnAdd')" dense>
        <UiSwitch v-model="asDefault" :label="t('proxies.makeDefaultOnAdd')" />
      </SettingRow>
    </form>
    <template #footer>
      <UiButton kind="primary" type="submit" form="tp-add-proxy" wide :loading="busy">{{ t('proxies.checkAndAdd') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.local {
  margin-top: 14px;
}
</style>
