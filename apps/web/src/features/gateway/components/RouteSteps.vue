<script setup lang="ts">
import { useVendors } from '@/features/accounts/vendors'
import { reasonText, type ReasonLike } from '@/shared/i18n/reasons'
import Icon from '@/shared/ui/Icon.vue'
import Tile from '@/shared/ui/Tile.vue'

/** Who answers a model, or who was asked, one after the other. */
defineProps<{ steps: readonly { provider: string; name?: string; model?: string | null; reason?: ReasonLike | null }[] }>()
const { providerName, providerIcon } = useVendors()
</script>

<template>
  <span class="steps">
    <template v-for="(step, i) in steps" :key="i">
      <Icon v-if="i" name="next" :size="14" class="tp-muted" />
      <Tile
        :icon="providerIcon(step.provider) ?? 'key'"
        size="s"
        role="img"
        :aria-label="step.name || providerName(step.provider)"
        :title="[step.name || providerName(step.provider), step.model, reasonText(step.reason)].filter(Boolean).join(' · ')"
      />
    </template>
  </span>
</template>

<style scoped>
.steps {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
</style>
