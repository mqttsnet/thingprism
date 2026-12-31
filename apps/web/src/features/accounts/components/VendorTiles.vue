<script setup lang="ts">
import Tile from '@/shared/ui/Tile.vue'

import { vendorName, type VendorInfo } from '../vendors'

/** Vendors by their logos, below an empty page: a press adds an account there. */
defineProps<{ vendors: readonly VendorInfo[]; label: string }>()
const emit = defineEmits<{ pick: [vendorId: string] }>()
</script>

<template>
  <div class="vendors" role="group" :aria-label="label">
    <button v-for="v in vendors" :key="v.id" type="button" @click="emit('pick', v.id)">
      <Tile :icon="v.icon" />
      <span class="tp-sub tp-ellipsis" :title="vendorName(v)">{{ vendorName(v) }}</span>
    </button>
  </div>
</template>

<style scoped>
.vendors {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 6px;
  max-width: 470px;
}

button {
  display: grid;
  justify-items: center;
  gap: 7px;
  width: 84px;
  padding: 10px 4px;
  border-radius: var(--tp-radius);
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s;
}

button:hover {
  --tp-inset: var(--tp-surface);

  background: var(--tp-soft);
}

button:active {
  transform: scale(0.965);
  transition-duration: 0.06s;
}

span {
  max-width: 100%;
}

@media (max-width: 760px) {
  button {
    width: calc(25% - 5px);
  }
}
</style>
