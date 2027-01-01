<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'

import { LINKS } from '@/app/about'
import { reasonText } from '@/shared/i18n/reasons'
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
import { openApp } from '../links'
import { usePairing } from '../usePairing'

/** 连接电脑: a link for one computer of one's own. The desktop app there takes it, or a command where there is no screen. */
const flow = useConnectFlow()
const devices = useDevices()
const client = useQueryClient()

/** Where nobody can open an app: one line for the terminal there. */
const screen = ref<'with' | 'without'>('with')
/** The computer that has connected. */
const arrived = ref<string | null>(null)
/** That computer cannot open GitHub. Stays open when the link was made anew: copying files takes its time. */
const byHand = ref(false)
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
  screen.value = 'with'
  byHand.value = false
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
        v-model="screen"
        :label="t('devices.connect.kind')"
        :options="[
          { value: 'with', label: t('devices.connect.withScreen') },
          { value: 'without', label: t('devices.connect.withoutScreen') },
        ]"
        class="kind"
      />
      <p v-if="pairing.problem" class="tp-sub tp-warn problem" role="alert">{{ reasonText(pairing.problem) }}</p>
      <ol v-if="screen === 'with'">
        <li>
          <p>{{ t('devices.connect.step.install') }}</p>
          <UiButton kind="link" icon="down2" @click="openExternal(LINKS.releases)">{{ t('devices.connect.download') }}</UiButton>
        </li>
        <li>
          <p>{{ t('devices.connect.step.paste') }}</p>
          <CopyRow :name="t('devices.connect.link')" :value="pairing.link" data-testid="pairing-link" />
          <UiButton kind="link" icon="open" @click="openApp(pairing.app_link)">{{ t('devices.connect.openHere') }}</UiButton>
        </li>
      </ol>
      <div v-else-if="pairing.command" class="without">
        <p>{{ t('devices.connect.runThere') }}</p>
        <CopyRow :name="t('devices.connect.command')" :value="pairing.command" multiline data-testid="pairing-command" />
        <ul class="tp-sub">
          <li>{{ t('devices.connect.about.system') }}</li>
          <li>{{ t('devices.connect.about.does') }}</li>
          <li>{{ t('devices.connect.about.asks') }}</li>
          <li>{{ t('devices.connect.about.once') }}</li>
        </ul>
        <template v-if="pairing.by_hand">
          <UiButton kind="link" :icon="byHand ? 'down' : 'next'" :aria-expanded="byHand" class="fold" @click="byHand = !byHand">{{ t('devices.connect.byHand.title') }}</UiButton>
          <ol v-if="byHand" class="hand">
            <li>
              <p>{{ t('devices.connect.byHand.fetch') }}</p>
              <UiButton v-for="file in pairing.by_hand.files" :key="file.name" kind="link" icon="down2" @click="openExternal(file.address)">{{ file.name }}</UiButton>
              <p class="tp-sub">{{ t('devices.connect.byHand.which') }}</p>
            </li>
            <li>
              <p>{{ t('devices.connect.byHand.copy') }}</p>
            </li>
            <li>
              <p>{{ t('devices.connect.byHand.run') }}</p>
              <CopyRow :name="t('devices.connect.command')" :value="pairing.by_hand.command" multiline data-testid="pairing-by-hand" />
              <p class="tp-sub">{{ t('devices.connect.byHand.late') }}</p>
            </li>
          </ol>
        </template>
      </div>
      <p v-else class="without">{{ t('devices.connect.notPublished') }}</p>
      <p v-if="screen === 'with' || pairing.command" class="tp-sub waiting"><Icon name="refresh" :size="15" />{{ t('devices.connect.waiting', { time: clockText(pairing.expires_at) }) }}</p>
    </template>
    <Icon v-else-if="busy" name="refresh" class="loading" />
    <template v-if="done || over || (!pairing && !busy)" #footer>
      <UiButton v-if="done" kind="primary" wide @click="open = false">{{ t('common.done') }}</UiButton>
      <UiButton v-else kind="primary" wide :loading="busy" @click="start">{{ t('devices.connect.again') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
ol {
  display: grid;
  gap: 18px;
  margin-top: 16px;
  counter-reset: step;
}

ol > li {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 8px;
  justify-items: start;
  padding-left: 32px;
  counter-increment: step;
}

ol > li::before {
  content: counter(step);
  position: absolute;
  left: 0;
  width: 20px;
  height: 20px;
  border-radius: 999px;
  background: var(--tp-soft-strong);
  font-size: 12px;
  font-weight: 600;
  line-height: 20px;
  text-align: center;
}

li > :deep(.copy) {
  width: 100%;
}

.kind {
  margin-top: 14px;
}

.problem {
  margin-top: 12px;
}

.without {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  margin-top: 16px;
}

.without ul {
  display: grid;
  gap: 5px;
  padding-left: 18px;
  list-style: disc;
}

.fold {
  justify-self: start;
}

.hand {
  margin-top: 4px;
}

.waiting {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 20px 0 8px;
}

.waiting :deep(.icon),
.loading {
  animation: tp-spin 1.4s linear infinite;
}

.loading {
  margin: 24px auto;
}
</style>
