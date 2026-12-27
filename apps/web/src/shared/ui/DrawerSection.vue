<script setup lang="ts">
/** A titled part of a drawer or a long page, with room for a quiet action at the right. */
defineProps<{ title: string }>()
</script>

<template>
  <section class="section">
    <header>
      <h3 class="tp-heading">{{ title }}</h3>
      <slot name="action" />
    </header>
    <slot />
  </section>
</template>

<style scoped>
.section {
  margin-bottom: 22px;
}

header {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 26px;
}

h3 {
  flex: 1;
}
</style>
