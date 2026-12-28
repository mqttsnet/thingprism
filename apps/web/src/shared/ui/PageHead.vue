<script setup lang="ts">
/** Top of every page: its name, how many things it lists, and what can be done with all of them. */
defineProps<{ title: string; count?: number; description?: string }>()
</script>

<template>
  <header class="page-head">
    <div class="line">
      <h1>{{ title }}<small v-if="count !== undefined">{{ count }}</small></h1>
      <div v-if="$slots.default" class="actions"><slot /></div>
    </div>
    <p v-if="description" class="tp-sub about">{{ description }}</p>
  </header>
</template>

<style scoped>
.page-head {
  flex: none;
}

.about {
  margin-bottom: 10px;
}

.line {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 38px;
}

h1 {
  flex: 1;
  min-width: 0;
  font-size: 21px;
  font-weight: 650;
  letter-spacing: -0.015em;
}

small {
  margin-left: 7px;
  color: var(--tp-text-muted);
  font-size: 14px;
  font-weight: 500;
}

.actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

@media (max-width: 760px) {
  .line {
    flex-wrap: wrap;
  }

  .about {
    margin-top: 8px;
  }

  h1 {
    flex-basis: 100%;
    font-size: 28px;
  }

  .actions {
    flex: 1;
    flex-wrap: wrap;
  }
}
</style>
