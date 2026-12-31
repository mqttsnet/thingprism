<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import Icon from '@/shared/ui/Icon.vue'

/** 团队能看到什么: the same words for administrators and members, so nobody has to guess. */
const SIDES = [
  { key: 'seen', icon: 'eye', lines: ['usage', 'seats', 'changes'] },
  { key: 'unseen', icon: 'eyeoff', lines: ['talks', 'own', 'signIns'] },
] as const
</script>

<template>
  <DrawerSection :level="2" :title="t('team.sees.title')" class="sees">
    <div class="sides">
      <div v-for="side in SIDES" :key="side.key">
        <b><Icon :name="side.icon" :size="16" />{{ t(`team.sees.${side.key}.title`) }}</b>
        <p v-for="line in side.lines" :key="line" class="tp-sub">{{ t(`team.sees.${side.key}.${line}`) }}</p>
      </div>
    </div>
  </DrawerSection>
</template>

<style scoped>
.sees {
  margin-top: 26px;
}

.sides {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 10px;
}

.sides > div {
  display: grid;
  gap: 6px;
  align-content: start;
  padding: 14px 16px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}

b {
  display: flex;
  align-items: center;
  gap: 7px;
  font-weight: 600;
}
</style>
