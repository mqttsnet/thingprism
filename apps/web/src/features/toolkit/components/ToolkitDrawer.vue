<script setup lang="ts">
import { computed, ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import type { Provider } from '@/features/accounts/vendors'
import { useComputers } from '@/features/devices/useComputers'
import { reasonText } from '@/shared/i18n/reasons'
import { listText, t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { homePath } from '@/shared/lib/path'
import { stampText } from '@/shared/lib/time'
import { useLast } from '@/shared/lib/useLast'
import { useNow } from '@/shared/lib/useNow'
import Banner from '@/shared/ui/Banner.vue'
import Drawer from '@/shared/ui/Drawer.vue'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import KeyValue from '@/shared/ui/KeyValue.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useToolkitItem, type ToolkitItem } from '../api'
import { isOwned, mayChange, maySignIn, originText } from '../kinds'
import { useToolkitActions } from '../useToolkitActions'
import EnabledFor from './EnabledFor.vue'
import ItemIcon from './ItemIcon.vue'
import ItemState from './ItemState.vue'

/** One skill, server or rule: what is in it, what it can do, and who has it. */
const props = defineProps<{ items: readonly ToolkitItem[]; tools: readonly Provider[] }>()
const id = defineModel<string | null>('id', { required: true })

const workspace = useWorkspace()
const { allowed } = workspace
const { own } = useComputers('view')
/** As on the page: a program runs only on a computer of one's own. */
const canEdit = computed(() => workspace.canEdit.value && own.value)
const rights = computed(() => ({ edit: canEdit.value, share: allowed('toolkit.share') }))
const actions = useToolkitActions()

const current = computed(() => props.items.find((i) => i.id === id.value))
const open = computed({ get: () => !!current.value, set: (is) => is || (id.value = null) })
/** The row knows its marks at once; the rest comes with the detail. */
const item = useLast(() => current.value)
const detail = useToolkitItem(computed(() => current.value?.id))
const more = computed(() => (detail.data.value?.id === item.value?.id ? detail.data.value : undefined))

const last = computed(() => more.value?.last_update)
const now = useNow()

/** Who may change the entry itself; switching it for a tool on one's own computer is something else. */
const editable = computed(() => !!item.value && mayChange(item.value, rights.value))
const signer = computed(() => item.value?.kind === 'mcp' && maySignIn(item.value, rights.value))

/** Both ask a server that may take its time. */
const busy = ref<'test' | 'signIn' | null>(null)
async function wait(what: 'test' | 'signIn') {
  if (!item.value) return
  busy.value = what
  await actions[what](item.value)
  busy.value = null
}
function remove() {
  if (item.value) actions.remove(item.value)
  id.value = null
}
</script>

<template>
  <Drawer v-model:open="open" :title="item?.name ?? ''">
    <template #icon><ItemIcon v-if="item" :item="item" /></template>
    <template #subtitle>
      <ItemState v-if="item?.kind === 'mcp'" :item="item" />
      <template v-else>{{ item?.description }}</template>
    </template>
    <template v-if="item">
      <Banner v-if="item.status !== 'ok'" class="notice">
        <b>{{ t(`toolkit.status.${item.status}`) }}</b>
        <span class="tp-sub">{{ reasonText(item.status_reason) }}</span>
        <template v-if="canEdit && item.status === 'differs'" #action><UiButton size="s" @click="actions.unify(item)">{{ t('toolkit.unify') }}</UiButton></template>
        <template v-else-if="signer && item.status === 'needs_login'" #action>
          <UiButton size="s" :loading="busy === 'signIn'" @click="wait('signIn')">{{ t('toolkit.signIn') }}</UiButton>
        </template>
      </Banner>
      <Banner v-if="item.scripts" icon="warn" class="notice">
        <b>{{ t('toolkit.scripts', { count: item.scripts }) }}</b>
        <span class="tp-sub">{{ listText(more?.script_files ?? []) }}</span>
      </Banner>

      <dl class="facts">
        <KeyValue v-if="item.kind !== 'rule'" :name="t('toolkit.from')">{{ item.builtin ? t('toolkit.origin.builtin') : originText(item.managed_by ?? item.source) }}</KeyValue>
        <KeyValue v-if="more?.transport" :name="t('toolkit.runs')">{{ t(`toolkit.transport.${more.transport}`) }}</KeyValue>
        <KeyValue v-if="more?.address" :name="t(more.transport === 'local' ? 'toolkit.command' : 'toolkit.address')"><code>{{ more.address }}</code></KeyValue>
        <KeyValue v-if="more?.secret_label" :name="more.secret_label">{{ t('proxies.credentialsKept') }}</KeyValue>
        <KeyValue v-if="item.version" :name="t('toolkit.version')">
          {{ item.version }} <span v-if="item.update_to" class="tp-sub">{{ t('toolkit.newer', { version: item.update_to }) }}</span>
        </KeyValue>
        <KeyValue v-if="item.tokens" :name="t('toolkit.cost')">{{ t('toolkit.costEach', { tokens: formatTokens(item.tokens) }) }}</KeyValue>
      </dl>

      <DrawerSection v-if="item.tools.length" :title="t('toolkit.canDo')">
        <SettingRow v-for="tool in item.tools" :key="tool.name" :title="tool.name" :description="tool.description || undefined" dense>
          <UiSwitch :model-value="tool.enabled ?? true" :label="tool.name" :disabled="!editable" @update:model-value="(on) => item && actions.setTool(item, tool.name, on)" />
        </SettingRow>
      </DrawerSection>

      <DrawerSection v-if="more?.content" :title="item.kind === 'skill' ? 'SKILL.md' : t('toolkit.content')">
        <div class="content-bar">
          <UiButton size="s" kind="link" icon="copy" @click="actions.copyContent(more.content)">{{ t('toolkit.copyContent') }}</UiButton>
        </div>
        <pre>{{ more.content }}</pre>
      </DrawerSection>
      <p v-else-if="detail.isPending.value" class="tp-sub loading-more">{{ t('toolkit.loadingMore') }}</p>
      <DrawerSection v-if="more && more.files.length > 1" :title="t('toolkit.files')"><p class="tp-sub">{{ listText(more.files) }}</p></DrawerSection>

      <DrawerSection v-if="last" :title="t('toolkit.lastUpdate')">
        <p class="tp-sub">{{ t('toolkit.updatedFrom', { before: last.version_before ?? '?', after: last.version ?? '?', time: stampText(last.at, now) }) }}</p>
        <dl>
          <KeyValue v-for="part in ['changed', 'added', 'removed'] as const" v-show="last[part].length" :key="part" :name="t(`toolkit.files${part}`)">{{ listText(last[part]) }}</KeyValue>
          <KeyValue v-if="last.scripts.length" :name="t('toolkit.newScripts')"><span class="tp-warn">{{ listText(last.scripts) }}</span></KeyValue>
          <KeyValue v-if="last.backup" :name="t('toolkit.earlierFiles')"><code>{{ homePath(last.backup) }}</code></KeyValue>
        </dl>
      </DrawerSection>

      <DrawerSection :title="t('toolkit.forWhom')">
        <EnabledFor :tools="tools" :on="item.enabled_for" :fixed="item.fixed_for" :disabled="!canEdit" @change="(provider, on) => item && actions.enable(item, provider, on)" />
      </DrawerSection>
      <DrawerSection v-if="item.kind === 'mcp'" :title="t('nav.gateway')">
        <SettingRow :title="t('toolkit.public')" :description="t('toolkit.publicHint')" dense>
          <UiSwitch :model-value="item.public" :label="t('toolkit.public')" :disabled="!rights.share" @update:model-value="(on) => item && actions.setPublic(item, on)" />
        </SettingRow>
      </DrawerSection>
      <DrawerSection v-if="item.signed_in" :title="t('toolkit.signIn')">
        <SettingRow :title="t('toolkit.signedIn')" :description="t('toolkit.signInFor')" dense>
          <UiButton v-if="signer" size="s" @click="actions.signOut(item)">{{ t('toolkit.signOut') }}</UiButton>
        </SettingRow>
      </DrawerSection>
      <div v-if="editable" class="foot">
        <UiButton v-if="item.kind === 'mcp'" icon="radar" :loading="busy === 'test'" @click="wait('test')">{{ t('toolkit.test') }}</UiButton>
        <UiButton v-else-if="more && item.kind === 'rule' && !isOwned(item)" icon="edit" @click="actions.edit(more)">{{ t('toolkit.edit') }}</UiButton>
        <UiButton v-if="item.update_to" @click="actions.upgrade([item])">{{ t('toolkit.update') }}</UiButton>
        <UiButton v-if="item.managed_by" icon="pause" @click="actions.disable(item)">{{ t('toolkit.disable') }}</UiButton>
        <UiButton v-else-if="!item.builtin" icon="trash" @click="remove">{{ t('common.remove') }}</UiButton>
      </div>
    </template>
  </Drawer>
</template>

<style scoped>
.notice {
  margin-bottom: 16px;
}

.facts {
  margin-bottom: 22px;
}

.content-bar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 6px;
}

.loading-more {
  margin-bottom: 18px;
}

pre {
  overflow: auto;
  max-height: 320px;
  padding: 12px 14px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  font: 12px/1.6 var(--tp-mono);
  white-space: pre-wrap;
  word-break: break-word;
}

.foot {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
