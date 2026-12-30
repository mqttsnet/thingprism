<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { useLook } from '@/app/look'
import { useWorkspace } from '@/app/useWorkspace'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useWindowForm } from '@/features/instances/windowForm'
import { t } from '@/shared/i18n/text'
import Flag from '@/shared/ui/Flag.vue'
import Icon from '@/shared/ui/Icon.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import Tile from '@/shared/ui/Tile.vue'

import type { NavPage } from '../navigation'
import { matches, searchProviders, type SearchHit } from '../search'
import { enabled } from '../workspaceFeatures'

/** ⌘K: jump to a page, account, pool or proxy, or trigger an instant command. Arrow keys choose, Enter runs. */
const props = defineProps<{ workspaceId: string; pages: readonly NavPage[]; features?: readonly string[] }>()
const open = defineModel<boolean>('open', { required: true })

const LIMIT = 10
const router = useRouter()
const look = useLook()
const { allowed } = useWorkspace()
const signIn = useSignInFlow()
const windowForm = useWindowForm()
const query = ref('')
const records = ref<SearchHit[]>([])
const chosen = ref(0)

const actionHits = computed<SearchHit[]>(() => {
  const list: SearchHit[] = []
  if (allowed('accounts.use')) {
    list.push({
      id: 'action:add-account',
      label: t('shell.actions.addAccount'),
      kind: t('shell.action'),
      icon: 'plus',
      words: t('shell.actions.addAccountWords').split(' '),
      run: () => signIn.open({ kind: 'add' }),
    })
    if (router.hasRoute('chat')) {
      list.push({
        id: 'action:add-chat',
        label: t('shell.actions.addChat'),
        kind: t('shell.action'),
        icon: 'chat',
        words: t('shell.actions.addChatWords').split(' '),
        run: () => signIn.open({ kind: 'add', use: 'chat' }),
      })
    }
  }
  if (allowed('instances.use')) {
    list.push({
      id: 'action:new-window',
      label: t('shell.actions.newWindow'),
      kind: t('shell.action'),
      icon: 'run',
      words: t('shell.actions.newWindowWords').split(' '),
      run: () => windowForm.create(),
    })
  }
  list.push({
    id: 'action:toggle-theme',
    label: t(look.dark ? 'shell.actions.lightTheme' : 'shell.actions.darkTheme'),
    kind: t('shell.action'),
    icon: look.dark ? 'sun' : 'moon',
    words: t('shell.actions.themeWords').split(' '),
    run: () => look.set('theme', look.dark ? 'light' : 'dark'),
  })
  return list
})

const pageHits = computed<SearchHit[]>(() =>
  props.pages.map((p) => ({
    id: `page:${p.key}`,
    label: t(p.label),
    kind: t('shell.page'),
    icon: p.icon,
    to: { name: p.key, params: { workspaceId: props.workspaceId } },
  })),
)
const hits = computed(() => {
  const q = query.value.trim()
  const pool = q ? [...actionHits.value, ...records.value, ...pageHits.value] : [...actionHits.value, ...pageHits.value, ...records.value]
  return pool.filter((hit) => matches(query.value, hit)).slice(0, LIMIT)
})

watch(open, async (is) => {
  if (!is) return
  query.value = ''
  chosen.value = 0
  const providers = searchProviders.filter((p) => enabled(p.feature, props.features))
  // A part that fails to load leaves the others searchable.
  const lists = await Promise.allSettled(providers.map((p) => p.load(props.workspaceId)))
  records.value = lists.flatMap((l) => (l.status === 'fulfilled' ? l.value : []))
})
watch(query, () => (chosen.value = 0))

function go(hit: SearchHit | undefined) {
  if (!hit) return
  open.value = false
  if (hit.run) hit.run()
  else if (hit.to) void router.push(hit.to)
}

function onKey(event: KeyboardEvent) {
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key]
  if (step && hits.value.length) {
    event.preventDefault()
    chosen.value = (chosen.value + step + hits.value.length) % hits.value.length
  } else if (event.key === 'Enter' && !event.isComposing) go(hits.value[chosen.value])
}
</script>

<template>
  <Sheet v-model:open="open" :label="t('common.search')" top :width="480">
    <label class="box">
      <Icon name="search" />
      <input
        v-model="query"
        data-autofocus
        role="combobox"
        aria-expanded="true"
        aria-controls="tp-search-hits"
        :aria-activedescendant="hits[chosen] ? `tp-hit-${chosen}` : undefined"
        :aria-label="t('common.search')"
        :placeholder="t('shell.searchPlaceholder')"
        autocomplete="off"
        spellcheck="false"
        @keydown="onKey"
      />
    </label>
    <ul v-if="hits.length" id="tp-search-hits" role="listbox" :aria-label="t('shell.searchResults')">
      <li
        v-for="(hit, i) in hits"
        :id="`tp-hit-${i}`"
        :key="hit.id"
        role="option"
        :aria-selected="i === chosen"
        @pointermove="chosen = i"
        @click="go(hit)"
      >
        <Tile :icon="hit.icon"><Flag v-if="hit.country" :country="hit.country" /></Tile>
        <b class="tp-ellipsis">{{ hit.label }}</b>
        <span class="tp-sub">{{ hit.kind }}</span>
      </li>
    </ul>
    <p v-else class="tp-sub none">{{ t('shell.nothingFound', { query }) }}</p>
  </Sheet>
</template>

<style scoped>
.box {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 46px;
  padding: 0 12px;
  color: var(--tp-text-muted);
}

input {
  flex: 1;
  min-width: 0;
  border: 0;
  background: none;
  color: var(--tp-text);
  font-size: 16px;
  outline: 0;
}

li {
  display: grid;
  grid-template-columns: 34px 1fr auto;
  align-items: center;
  gap: 10px;
  padding: 8px;
  border-radius: var(--tp-radius);
  cursor: pointer;
}

li[aria-selected='true'] {
  --tp-inset: var(--tp-surface);

  background: var(--tp-soft);
}

b {
  font-weight: 600;
}

.none {
  padding: 14px 12px;
}
</style>
