<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'

import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import { clockText } from '@/shared/lib/time'
import CopyRow from '@/shared/ui/CopyRow.vue'
import Halo from '@/shared/ui/Halo.vue'
import Icon from '@/shared/ui/Icon.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useDevices } from '../api'
import { useConnectFlow } from '../connectFlow'
import { usePairing } from '../usePairing'

/** 连接电脑: a code for one computer of one's own, for the app or for a computer without one. */
type Way = 'app' | 'command'
const flow = useConnectFlow()
const devices = useDevices()
const client = useQueryClient()

const way = ref<Way | null>('app')
/** The computer that has connected. */
const arrived = ref<string | null>(null)
const done = ref(false)
const { pairing, over, busy, start, stop } = usePairing((deviceId) => {
  arrived.value = deviceId
  done.value = true
  void client.invalidateQueries({ queryKey: ['devices'] })
})

const open = computed({ get: () => flow.open, set: (is) => (flow.open = is) })
watch(open, (is) => {
  if (!is) return stop()
  done.value = false
  arrived.value = null
  void start()
})
const name = computed(() => (arrived.value ? devices.byId.value.get(arrived.value)?.name : undefined) ?? t('devices.connect.newOne'))
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="done ? undefined : t('devices.connect.title')"
    :description="done ? undefined : t('devices.connect.hint')"
    :label="t('devices.connect.title')"
    :width="520"
  >
    <Halo v-if="done" icon="pc" state="good" :title="t('devices.connect.done', { name })" :description="t('devices.connect.doneHint')" />
    <Halo v-else-if="over" icon="clock" state="bad" :title="t('devices.connect.over')" :description="t('devices.connect.overHint')" />
    <template v-else-if="pairing">
      <Segmented
        v-model="way"
        fill
        class="ways"
        :label="t('devices.connect.which')"
        :options="(['app', 'command'] as const).map((value) => ({ value, label: t(`devices.connect.ways.${value}`) }))"
      />
      <template v-if="way === 'app'">
        <ol class="steps tp-sub">
          <li>{{ t('devices.connect.step.install') }}</li>
          <li>{{ t('devices.connect.step.paste') }}</li>
        </ol>
        <CopyRow :name="t('devices.connect.link')" :value="pairing.link" data-testid="pairing-link" />
        <UiButton kind="link" icon="open" class="here" @click="openExternal(pairing.app_link)">{{ t('devices.connect.openHere') }}</UiButton>
      </template>
      <template v-else>
        <p class="tp-sub text">{{ t('devices.connect.commandHint') }}</p>
        <CopyRow :name="t('devices.connect.command')" :value="pairing.command" multiline data-testid="pairing-command" />
      </template>
      <p class="tp-sub waiting"><Icon name="refresh" :size="15" />{{ t('devices.connect.waiting', { time: clockText(pairing.expires_at) }) }}</p>
    </template>
    <Icon v-else-if="busy" name="refresh" class="loading" />
    <template v-if="done || over || (!pairing && !busy)" #footer>
      <UiButton v-if="done" kind="primary" wide @click="open = false">{{ t('common.done') }}</UiButton>
      <UiButton v-else kind="primary" wide :loading="busy" @click="start">{{ t('devices.connect.again') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.ways {
  margin-top: 16px;
}

.steps {
  display: grid;
  gap: 6px;
  margin: 14px 0 10px;
  padding-left: 18px;
  list-style: decimal;
  line-height: 1.55;
}

.text {
  margin: 14px 0 10px;
}

.here {
  margin-top: 10px;
}

.waiting {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 16px;
}

.waiting :deep(.icon),
.loading {
  animation: tp-spin 1.4s linear infinite;
}

.loading {
  margin: 24px auto;
}
</style>
