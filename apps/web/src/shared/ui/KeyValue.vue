<script setup lang="ts">
/** A line of facts: its name, its value, and a quiet action at the end. Put several in a `<dl>`. */
defineProps<{ name: string }>()
</script>

<template>
  <div class="line">
    <dt>{{ name }}</dt>
    <dd>
      <span class="val"><slot /></span>
      <slot name="action" />
    </dd>
  </div>
</template>

<style scoped>
.line {
  display: flex;
  align-items: baseline;
  gap: 12px;
  min-height: 38px;
  padding: 7px 0;
  border-bottom: 1px solid var(--tp-border);
  font-size: 13.5px;
}

.line:last-child {
  border-bottom: 0;
}

dt {
  flex: none;
  width: 92px;
  color: var(--tp-text-muted);
}

dd {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.val {
  flex: 1;
  min-width: 0;
  line-height: 1.45;
  overflow-wrap: anywhere;
}
</style>
