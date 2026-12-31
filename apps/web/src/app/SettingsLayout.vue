<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import PageHead from '@/shared/ui/PageHead.vue'

import { useSession } from './auth/session'
import { settingsGroups } from './navigation'
import NoticeDot from './shell/NoticeDot.vue'
import { useWorkspace } from './useWorkspace'

/**
 * Settings: their own menu at the left, the page at the right. Features add pages with
 * `meta.settings`; people see only those their role allows.
 */
const route = useRoute()
const router = useRouter()
const session = useSession()
const { workspaceId, role, features } = useWorkspace()

const groups = computed(() =>
  settingsGroups(router.getRoutes(), role.value, session.user?.platform_role, features.value).filter((g) => g.key !== 'me'),
)
const heading = computed(() => {
  const page = route.meta.settings
  return page && !page.ownHeading ? t(page.label) : undefined
})
</script>

<template>
  <div class="settings">
    <nav class="menu" :aria-label="t('nav.settings')">
      <!-- Each page has the heading; this only says where one is. -->
      <p class="where">{{ t('nav.settings') }}</p>
      <template v-for="(group, i) in groups" :key="group.key">
        <hr v-if="i > 0" />
        <p v-if="group.label" class="tp-heading">{{ t(group.label) }}</p>
        <RouterLink v-for="page in group.pages" :key="page.key" :to="{ name: page.key, params: { workspaceId } }">
          <Icon :name="page.icon" :size="16" />
          {{ t(page.label) }}
          <NoticeDot :page="page" />
        </RouterLink>
      </template>
    </nav>
    <section :key="String(route.name)" class="page">
      <PageHead v-if="heading" :title="heading" />
      <div v-if="heading" class="tp-scroll body"><RouterView /></div>
      <RouterView v-else />
    </section>
  </div>
</template>

<style scoped>
.settings {
  display: grid;
  flex: 1;
  grid-template-columns: 158px minmax(0, 1fr);
  gap: 24px;
  min-height: 0;
}

.menu {
  display: flex;
  flex-direction: column;
  gap: 2px;
  overflow: auto;
  padding-right: 14px;
  border-right: 1px solid var(--tp-border);
}

.where {
  margin: 6px 0 12px 10px;
  font-size: 19px;
  font-weight: 650;
}

.menu a {
  display: grid;
  flex: none;
  grid-template-columns: 20px 1fr auto;
  align-items: center;
  gap: 10px;
  padding: 9px 10px;
  border-radius: var(--tp-radius);
  text-decoration: none;
}

.menu a:hover {
  background: var(--tp-soft);
}

.menu a.router-link-active {
  background: var(--tp-soft);
  font-weight: 600;
}

.menu p {
  margin: 2px 10px 4px;
}

hr {
  width: 100%;
  margin: 8px 0;
  border: 0;
  border-top: 1px solid var(--tp-border);
}

.page {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  animation: tp-view-in 0.32s var(--tp-spring);
}

.body {
  padding-top: 6px;
  padding-right: 4px;
}

@media (max-width: 1080px) {
  .settings {
    grid-template-columns: 128px minmax(0, 1fr);
    gap: 14px;
  }

  /* Names of four signs stay on one line. */
  .menu a {
    gap: 8px;
  }
}

/* On a phone the pages are listed on 更多, and the bar above leads back there. */
@media (max-width: 760px) {
  .settings {
    display: block;
  }

  .menu {
    display: none;
  }
}
</style>
