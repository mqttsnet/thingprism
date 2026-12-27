<script setup lang="ts">
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { EnvironmentCheck } from '../api'
import type { SeenLine } from '../seen'

/** 「网站看到的」, and the button that really looks. */
defineProps<{ lines: readonly SeenLine[]; check: EnvironmentCheck | null; busy: boolean; possible: boolean }>()
const emit = defineEmits<{ look: [] }>()
</script>

<template>
  <aside class="seen">
    <b>{{ t('environment.seenTitle') }}</b>
    <dl>
      <div v-for="line in lines" :key="line.key" :class="{ bad: line.good === false }">
        <Icon v-if="line.good !== null" :name="line.good ? 'check' : 'warn'" :size="16" :class="line.good ? 'ok' : 'tp-warn'" />
        <span v-else class="gap" />
        <span>
          <dt class="tp-sub">{{ line.name }}</dt>
          <dd>
            {{ line.value }}
            <span v-if="line.good !== null" class="tp-visually-hidden">{{ t(line.good ? 'environment.asSet' : 'environment.notAsSet') }}</span>
          </dd>
        </span>
      </div>
    </dl>
    <p v-if="check?.state === 'failed'" class="tp-sub tp-warn" role="status">{{ reasonText(check.reason) }}</p>
    <UiButton wide icon="radar" :loading="busy || check?.state === 'running'" :disabled="!possible" @click="emit('look')">
      {{ t(check?.state === 'running' ? 'environment.checking' : 'environment.checkNow') }}
    </UiButton>
    <p class="tp-sub note">{{ t('environment.real') }}</p>
  </aside>
</template>

<style scoped>
.seen {
  --tp-inset: var(--tp-surface);

  position: sticky;
  top: 0;
  align-self: start;
  margin-top: 18px;
  padding: 16px;
  border-radius: var(--tp-radius-l);
  background: var(--tp-soft);
}

dl {
  margin: 6px 0 12px;
}

dl > div {
  display: grid;
  grid-template-columns: 16px minmax(0, 1fr);
  gap: 10px;
  align-items: center;
  padding: 7px 0;
  font-size: 13.5px;
}

dd {
  margin: 0;
  overflow-wrap: anywhere;
}

dt {
  font-size: 12px;
}

.ok {
  color: var(--tp-success);
}

.note {
  margin-top: 10px;
}
</style>
