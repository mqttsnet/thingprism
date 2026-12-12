<script setup lang="ts">
/** Page title with the trail that leads to it, an optional one-line description, and page actions. */
defineProps<{ title: string; trail?: string[]; description?: string }>()
</script>

<template>
  <header class="page-header">
    <div>
      <nav v-if="trail?.length" class="trail" aria-label="当前位置">
        <template v-for="(step, index) in trail" :key="index">
          <span v-if="index > 0" class="dot" aria-hidden="true" />
          <span>{{ step }}</span>
        </template>
      </nav>
      <h1>{{ title }}</h1>
      <p v-if="description" class="description">{{ description }}</p>
    </div>
    <div v-if="$slots.actions" class="actions">
      <slot name="actions" />
    </div>
  </header>
</template>

<style scoped>
.page-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 24px;
}

h1 {
  margin: 0;
  font-size: 24px;
  font-weight: 700;
  line-height: 1.3;
  color: var(--tp-text);
}

.trail {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
  font-size: 13px;
  color: var(--tp-text-muted);
}

.dot {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: currentColor;
  opacity: 0.6;
}

.actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.description {
  margin: 4px 0 0;
  color: var(--tp-text-muted);
  font-size: 13px;
}

/* Phones: an iOS large title. The navigation bar above already says where you are, and the actions
   wrap onto their own line. */
@media (max-width: 760px) {
  .page-header {
    flex-direction: column;
    align-items: stretch;
    gap: 12px;
    margin-bottom: 16px;
  }

  .trail {
    display: none;
  }

  h1 {
    font-size: 30px;
    font-weight: 800;
    line-height: 1.2;
    letter-spacing: 0.01em;
  }

  .description {
    font-size: 14px;
  }

  .actions {
    flex-wrap: wrap;
    gap: 8px;
  }

  .actions:empty {
    display: none;
  }
}
</style>
