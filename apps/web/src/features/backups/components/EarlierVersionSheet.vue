<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed, ref } from 'vue'

import { wayBack } from '@/app/about'
import { useSession } from '@/app/auth/session'
import { attempt } from '@/shared/api/attempt'
import { api, unwrap } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import { openExternal } from '@/shared/lib/openExternal'
import { useLast } from '@/shared/lib/useLast'
import CopyRow from '@/shared/ui/CopyRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'

/**
 * ThingPrism 0.0.x was another product, and the upgrade often comes by itself. Whoever looks after the
 * installation is told once what it is now, what is gone, where the copy lies and how to go back.
 */
defineProps<{ workspaceId: string }>()
const session = useSession()
const query = useQuery({
  queryKey: ['earlier-version'],
  queryFn: () => unwrap(api.GET('/api/backups/earlier-version')),
  enabled: computed(() => ['admin', 'superadmin'].includes(session.user?.platform_role ?? '')),
  staleTime: Infinity,
})
const read = ref(false)
const found = useLast(() => query.data.value)
const open = computed({ get: () => !read.value && !!query.data.value, set: (is) => is || done() })

function done() {
  if (read.value) return
  read.value = true
  void attempt(unwrap(api.POST('/api/backups/earlier-version/told')), t('common.failed'))
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('backups.earlier.title')" :description="t('backups.earlier.now')" :width="660">
    <template v-if="found">
      <p>{{ t('backups.earlier.gone') }}</p>
      <CopyRow :name="t('backups.earlier.copy')" :value="found.backup" class="copy" />
      <p>{{ t(found.deployment === 'docker' ? 'backups.earlier.backDocker' : 'backups.earlier.back') }}</p>
    </template>
    <template #footer>
      <div class="buttons">
        <UiButton @click="openExternal(wayBack(found?.deployment ?? 'source'))">{{ t('backups.earlier.how') }}</UiButton>
        <UiButton kind="primary" data-testid="earlier-version-read" @click="open = false">{{ t('backups.earlier.ok') }}</UiButton>
      </div>
    </template>
  </Sheet>
</template>

<style scoped>
p {
  margin-top: 14px;
  line-height: 1.6;
}

.copy {
  margin-top: 12px;
}

.buttons {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
