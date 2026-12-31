<script setup lang="ts">
/** A titled part of a drawer or a long page, with room for a quiet action at the right. */
withDefaults(defineProps<{ title: string; /** 2 on a page, right below its name. */ level?: 2 | 3 }>(), { level: 3 })
</script>

<template>
  <section class="section">
    <header>
      <component :is="`h${level}`" class="tp-heading">{{ title }}</component>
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
