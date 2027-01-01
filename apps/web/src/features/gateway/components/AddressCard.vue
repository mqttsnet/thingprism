<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import { copyText } from '@/shared/lib/clipboard'
import IconButton from '@/shared/ui/IconButton.vue'
import Tile from '@/shared/ui/Tile.vue'
import { toastDone, toastError } from '@/shared/ui/toast'

/** An address other programs use, with the ways of speaking it understands. */
const props = defineProps<{ icon: string; name: string; address: string; speaks: readonly string[]; off: boolean }>()

async function copy() {
  if (await copyText(props.address)) toastDone(t('ui.copied', { name: props.name }))
  else toastError(t('ui.copyBlocked'))
}
</script>

<template>
  <div class="address" :class="{ off }">
    <Tile :icon="icon" />
    <span class="words">
      <span class="tp-sub">{{ name }}</span>
      <code class="tp-ellipsis">{{ address }}</code>
    </span>
    <span class="speaks"><span v-for="s in speaks" :key="s" class="tp-tag">{{ s }}</span></span>
    <IconButton icon="copy" :label="t('ui.copyThis', { name })" @click="copy" />
  </div>
</template>

<style scoped>
.address {
  --tp-inset: var(--tp-surface);

  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  padding: 10px 8px 10px 14px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}

.off {
  opacity: 0.55;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

code {
  font-size: 13.5px;
}

.speaks {
  display: flex;
  gap: 6px;
}

@container page (max-width: 60rem) {
  .speaks {
    display: none;
  }
}

@media (max-width: 760px) {
  .speaks {
    display: none;
  }
}
</style>
