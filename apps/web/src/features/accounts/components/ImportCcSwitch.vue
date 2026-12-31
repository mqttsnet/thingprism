<script setup lang="ts">
import { computed, ref } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import Tile from '@/shared/ui/Tile.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccountApi } from '../api'
import { byReason, chosenRows, serviceKey, type LeftOut, type Place, type Service } from '../ccSwitch'
import { useVendors } from '../vendors'

/** The API keys CC Switch has on one's own computers. It keeps its own; the sign-ins of subscriptions are left out. */
const props = defineProps<{ places: readonly Place[] }>()
const emit = defineEmits<{ done: [] }>()
const api = useAccountApi()
const { providerName, providerIcon } = useVendors()

/** All new ones are taken unless somebody says otherwise. */
const left = ref<ReadonlySet<string>>(new Set())
const taken = computed(() => chosenRows(props.places, left.value))
const busy = ref(false)
const skipped = ref<LeftOut[]>([])

function toggle(key: string) {
  const next = new Set(left.value)
  if (!next.delete(key)) next.add(key)
  left.value = next
}

const whereTo = (service: Service) => service.base_url ?? providerName(service.provider)

async function take() {
  busy.value = true
  skipped.value = []
  let count = 0
  let failed = false
  for (const { device, rows } of taken.value) {
    const answer = await attempt(api.takeFromCcSwitch(device, rows), t('common.failed'))
    failed ||= !answer
    count += answer?.value.created.length ?? 0
    skipped.value.push(...(answer?.value.skipped ?? []))
  }
  busy.value = false
  if (count) toastDone(t('accounts.importing.added', { count }))
  if (!failed && !skipped.value.length) emit('done')
}
</script>

<template>
  <div>
    <p class="tp-sub">{{ t('accounts.importing.ccSwitchText') }}</p>
    <section v-for="place in places" :key="place.device.id">
      <h3 v-if="places.length > 1" class="tp-sub">{{ place.device.name }}</h3>
      <ul v-if="place.services.length">
        <li v-for="service in place.services" :key="serviceKey(place, service)">
          <label>
            <input
              type="checkbox"
              :checked="!service.known && !left.has(serviceKey(place, service))"
              :disabled="service.known || busy"
              @change="toggle(serviceKey(place, service))"
            />
            <Tile :icon="providerIcon(service.provider)" />
            <span class="words">
              <b class="tp-strong tp-ellipsis">{{ service.name || providerName(service.provider) }}</b>
              <span class="tp-sub where"><span class="tp-ellipsis">{{ whereTo(service) }}</span><span>{{ service.key_hint }}</span></span>
              <span v-if="service.own_proxy" class="tp-sub">{{ t('accounts.importing.ccSwitchProxy') }}</span>
            </span>
            <span v-if="service.known" class="tp-sub">{{ t('accounts.importing.known') }}</span>
          </label>
        </li>
      </ul>
      <p v-else class="tp-sub none">{{ t('accounts.importing.ccSwitchNone') }}</p>
      <details v-if="place.leftOut.length">
        <summary class="tp-sub">{{ t('accounts.importing.leftOut', { count: place.leftOut.length }) }}</summary>
        <p v-for="each in byReason(place.leftOut)" :key="each.reason" class="tp-sub">
          <b class="tp-strong">{{ each.names.join(t('accounts.importing.between')) }}</b>
          {{ each.reason }}
        </p>
      </details>
    </section>
    <ul v-if="skipped.length" role="alert" class="skipped">
      <li v-for="each in byReason(skipped)" :key="each.reason" class="tp-sub tp-warn">
        {{ [each.names.join(t('accounts.importing.between')), each.reason].filter(Boolean).join(' · ') }}
      </li>
    </ul>
    <UiButton kind="primary" wide :disabled="!taken.length" :loading="busy" class="take" data-testid="take-cc-switch" @click="take">
      {{ t('accounts.importing.take') }}
    </UiButton>
  </div>
</template>

<style scoped>
h3 {
  margin: 14px 0 0;
  font-weight: 600;
}

section ul {
  margin-top: 8px;
}

label {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 56px;
  padding: 6px 0;
  border-bottom: 1px solid var(--tp-border);
  cursor: pointer;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

/* The end of the key tells two of one service apart, so a long address gives way to it. */
.where {
  display: flex;
  gap: 10px;
  min-width: 0;
}

.where > :last-child {
  flex: none;
}

.none,
details,
.skipped {
  margin-top: 12px;
}

summary {
  cursor: pointer;
}

details p {
  display: grid;
  margin: 8px 0 0;
}

.take {
  margin-top: 16px;
}
</style>
