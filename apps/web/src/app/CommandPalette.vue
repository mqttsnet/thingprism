<script setup lang="ts">
import { IconArrowRight, IconCornerDownLeft, IconSearch } from '@tabler/icons-vue'
import { NModal, NSpin } from 'naive-ui'
import { computed, nextTick, ref, watch, type Component } from 'vue'
import { useRouter, type RouteLocationRaw } from 'vue-router'

import { useSession } from './auth/session'
import { featureCommands, matches, runCommand, searchProviders, type CommandContext } from './commands'
import { atLeast, navTree, settingsTree } from './navigation'
import { enabled } from './workspaceFeatures'

/**
 * ⌘K: one box to jump to any page or setting, start any 新建 action, or open a work, asset or
 * source by name. Arrow keys move, Enter opens, Esc closes.
 */
const props = defineProps<{ workspaceId: string; role?: string; features?: string[]; context: CommandContext }>()
const show = defineModel<boolean>('show', { required: true })
const router = useRouter()
const session = useSession()

interface Item {
  id: string
  group: string
  label: string
  hint?: string
  icon?: Component
  keywords?: string[]
  open: () => unknown
}

const query = ref('')
const active = ref(0)
const input = ref<HTMLInputElement>()
const list = ref<HTMLElement>()
const hits = ref<Item[]>([])
const searching = ref(false)

function go(to: RouteLocationRaw) {
  return () => router.push(to)
}

const pages = computed<Item[]>(() => [
  ...navTree(router.getRoutes(), props.role, props.features).flatMap((section) =>
    section.pages.map((page) => ({
      id: `page:${page.key}`,
      group: '页面',
      label: page.label,
      hint: section.pages.length > 1 ? section.label : undefined,
      icon: page.icon ?? section.icon,
      open: go({ name: page.key, params: { workspaceId: props.workspaceId } }),
    })),
  ),
  ...settingsTree(router.getRoutes(), props.role, session.user?.platform_role, props.features).flatMap((group) =>
    group.pages.map((page) => ({
      id: `settings:${page.key}`,
      group: '设置',
      label: page.label,
      hint: `设置 · ${group.label}`,
      icon: page.icon ?? group.icon,
      open: go({ name: page.key, params: { workspaceId: props.workspaceId } }),
    })),
  ),
])

const commands = computed<Item[]>(() =>
  featureCommands
    .filter((c) => atLeast(props.role, c.minRole) && enabled(c.feature, props.features))
    .map((c) => ({
      id: `command:${c.id}`,
      group: c.group === 'create' ? '新建' : '操作',
      label: c.label,
      hint: c.hint,
      icon: c.icon,
      keywords: c.keywords,
      open: () => runCommand(c, props.context),
    })),
)

const items = computed<Item[]>(() => {
  const q = query.value.trim()
  if (!q) return [...commands.value, ...pages.value.filter((p) => p.group === '页面')]
  const local = [...commands.value, ...pages.value].filter((item) =>
    matches(q, item.label, item.hint, ...(item.keywords ?? [])),
  )
  return [...hits.value, ...local]
})

const groups = computed(() => {
  const result: { group: string; items: (Item & { index: number })[] }[] = []
  items.value.forEach((item, index) => {
    const last = result.at(-1)
    if (last?.group === item.group) last.items.push({ ...item, index })
    else result.push({ group: item.group, items: [{ ...item, index }] })
  })
  return result
})

let timer: ReturnType<typeof setTimeout> | undefined
let generation = 0

watch(query, (q) => {
  active.value = 0
  clearTimeout(timer)
  const text = q.trim()
  if (!text) {
    hits.value = []
    searching.value = false
    return
  }
  searching.value = true
  const current = ++generation
  timer = setTimeout(async () => {
    const providers = searchProviders.filter((p) => atLeast(props.role, p.minRole) && enabled(p.feature, props.features))
    const results = await Promise.all(
      providers.map(async (provider) => {
        try {
          const found = await provider.search(props.workspaceId, text)
          return found.slice(0, 5).map<Item>((hit) => ({
            id: `${provider.id}:${hit.id}`,
            group: provider.label,
            label: hit.label,
            hint: hit.hint,
            icon: provider.icon,
            open: go(hit.to),
          }))
        } catch {
          return []
        }
      }),
    )
    if (current !== generation) return
    hits.value = results.flat()
    searching.value = false
  }, 180)
})

watch(show, async (open) => {
  if (!open) return
  query.value = ''
  hits.value = []
  active.value = 0
  await nextTick()
  input.value?.focus()
})

function move(step: number) {
  const count = items.value.length
  if (!count) return
  active.value = (active.value + step + count) % count
  nextTick(() => list.value?.querySelector('[data-active="true"]')?.scrollIntoView({ block: 'nearest' }))
}

function choose(index = active.value) {
  const item = items.value[index]
  if (!item) return
  show.value = false
  void item.open()
}

function onKeydown(event: KeyboardEvent) {
  if (event.isComposing) return
  if (event.key === 'ArrowDown') move(1)
  else if (event.key === 'ArrowUp') move(-1)
  else if (event.key === 'Enter') choose()
  else return
  event.preventDefault()
}
</script>

<template>
  <NModal v-model:show="show" :auto-focus="false" transform-origin="center">
    <div class="palette" role="dialog" aria-label="搜索或执行命令">
      <label class="field">
        <IconSearch :size="20" stroke="1.7" class="tp-muted" />
        <input
          ref="input"
          v-model="query"
          aria-label="搜索或执行命令"
          placeholder="搜索作品、素材、资料、页面或操作…"
          autocomplete="off"
          spellcheck="false"
          role="combobox"
          aria-controls="palette-list"
          :aria-activedescendant="items[active] ? `palette-${active}` : undefined"
          aria-expanded="true"
          @keydown="onKeydown"
        />
        <NSpin v-if="searching" :size="16" />
        <button type="button" class="cancel" @click="show = false">取消</button>
      </label>
      <div id="palette-list" ref="list" class="list" role="listbox">
        <p v-if="!items.length && !searching" class="empty tp-muted">没有找到「{{ query }}」</p>
        <section v-for="group in groups" :key="group.group">
          <h3>{{ group.group }}</h3>
          <div
            v-for="item in group.items"
            :id="`palette-${item.index}`"
            :key="item.id"
            class="item"
            role="option"
            :aria-selected="item.index === active"
            :data-active="item.index === active"
            @mousemove="active = item.index"
            @click="choose(item.index)"
          >
            <component :is="item.icon ?? IconArrowRight" :size="18" stroke="1.7" class="item-icon" />
            <span class="label">{{ item.label }}</span>
            <span v-if="item.hint" class="hint">{{ item.hint }}</span>
            <IconCornerDownLeft v-if="item.index === active" :size="16" stroke="1.7" class="enter" />
          </div>
        </section>
      </div>
      <footer class="tp-muted">
        <span><kbd>↑</kbd><kbd>↓</kbd> 选择</span>
        <span><kbd>Enter</kbd> 打开</span>
        <span><kbd>Esc</kbd> 关闭</span>
      </footer>
    </div>
  </NModal>
</template>

<style scoped>
.palette {
  width: min(640px, 94vw);
  /* Anchored near the top, so the box does not jump while results change. */
  margin: 12vh auto auto;
  border-radius: 12px;
  background: var(--tp-surface);
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.28);
  overflow: hidden;
}

.field {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 18px;
  height: 56px;
  border-bottom: 1px solid var(--tp-border);
}

.field input {
  flex: 1;
  height: 100%;
  border: 0;
  outline: 0;
  background: transparent;
  color: var(--tp-text);
  font: inherit;
  font-size: 16px;
}

.list {
  max-height: min(420px, 60vh);
  overflow-y: auto;
  padding: 6px 8px 8px;
}

h3 {
  margin: 10px 10px 4px;
  font-size: 12px;
  font-weight: 600;
  color: var(--tp-text-muted);
}

.item {
  display: flex;
  align-items: center;
  gap: 12px;
  height: 42px;
  padding: 0 12px;
  border-radius: 8px;
  cursor: pointer;
  color: var(--tp-text);
}

.item[data-active='true'] {
  background: var(--tp-secondary-soft);
}

.item-icon {
  flex: none;
  color: var(--tp-text-muted);
}

.item[data-active='true'] .item-icon {
  color: var(--tp-secondary);
}

.label {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.hint {
  flex: none;
  margin-left: auto;
  font-size: 12px;
  color: var(--tp-text-muted);
}

.enter {
  flex: none;
  color: var(--tp-secondary);
}

.hint + .enter {
  margin-left: 8px;
}

.label + .enter {
  margin-left: auto;
}

.empty {
  margin: 24px 0;
  text-align: center;
}

footer {
  display: flex;
  gap: 18px;
  padding: 10px 18px;
  border-top: 1px solid var(--tp-border);
  font-size: 12px;
}

.cancel {
  display: none;
  flex: none;
  padding: 8px 0 8px 4px;
  border: 0;
  background: transparent;
  color: var(--tp-primary);
  font: inherit;
  font-size: 17px;
  cursor: pointer;
}

/* Phones: a full-screen search page, as in iOS, with 取消 instead of Esc. */
@media (max-width: 760px) {
  .palette {
    display: flex;
    flex-direction: column;
    width: 100vw;
    height: 100dvh;
    margin: 0;
    padding-top: env(safe-area-inset-top);
    border-radius: 0;
    box-shadow: none;
  }

  .field {
    height: 56px;
    padding: 0 16px;
  }

  .cancel {
    display: block;
  }

  .list {
    flex: 1;
    max-height: none;
    padding-bottom: calc(8px + env(safe-area-inset-bottom));
  }

  .item {
    height: 48px;
  }

  .enter,
  footer {
    display: none;
  }
}

kbd {
  margin-right: 4px;
  padding: 1px 5px;
  border: 1px solid var(--tp-border);
  border-radius: 4px;
  font-family: inherit;
  font-size: 11px;
}
</style>
