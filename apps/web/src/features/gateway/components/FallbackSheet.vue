<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import IconButton from '@/shared/ui/IconButton.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'

import { useGatewayApi, type GatewayModel } from '../api'

/** Configure ordered cross-model fallbacks tried when every account offering a model fails or rests. */
const props = defineProps<{ models: readonly GatewayModel[] }>()
const target = defineModel<GatewayModel | null>('target', { required: true })

const api = useGatewayApi()
const chosen = ref<string[]>([])
const busy = ref(false)
const open = computed({ get: () => target.value !== null, set: (is) => is || (target.value = null) })

watch(target, (next) => {
  if (next) chosen.value = [...(next.fallbacks ?? [])]
})

const candidates = computed(() => {
  const cur = target.value
  if (!cur) return []
  const excluded = new Set([cur.name, cur.alias_of ?? '', ...chosen.value])
  return props.models.filter((m) => m.enabled && !m.name.endsWith('*') && !excluded.has(m.name))
})

function add(name: string) {
  if (chosen.value.length < 10 && !chosen.value.includes(name)) chosen.value.push(name)
}

function remove(name: string) {
  chosen.value = chosen.value.filter((item) => item !== name)
}

function move(index: number, delta: -1 | 1) {
  const next = index + delta
  if (next < 0 || next >= chosen.value.length) return
  const list = [...chosen.value]
  ;[list[index], list[next]] = [list[next]!, list[index]!]
  chosen.value = list
}

async function save() {
  const cur = target.value
  if (!cur) return
  busy.value = true
  const done = await attempt(api.updateModel(cur.name, { fallbacks: chosen.value }), t('common.failed'))
  busy.value = false
  if (!done) return
  target.value = null
  toastDone(t('common.saved'))
}
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="target ? t('gateway.fallbackSheetTitle', { model: target.name }) : ''"
    :description="t('gateway.fallbackSheetHint')"
  >
    <div class="section">
      <p class="label">{{ t('gateway.fallbackChain') }}</p>
      <p v-if="!chosen.length" class="tp-sub">{{ t('gateway.fallbackEmpty') }}</p>
      <ol v-else class="chain">
        <li v-for="(name, i) in chosen" :key="name" class="chain-row">
          <span class="tp-number index">{{ i + 1 }}</span>
          <b class="tp-strong tp-ellipsis">{{ name }}</b>
          <IconButton v-if="i > 0" icon="up" :label="t('gateway.moveUp')" @click="move(i, -1)" />
          <IconButton v-if="i < chosen.length - 1" icon="down" :label="t('gateway.moveDown')" @click="move(i, 1)" />
          <IconButton icon="x" :label="t('gateway.removeFallback')" @click="remove(name)" />
        </li>
      </ol>
    </div>

    <div class="section">
      <p class="label">{{ t('gateway.fallbackAdd') }}</p>
      <div class="pool">
        <button v-for="m in candidates" :key="m.name" type="button" class="chip" @click="add(m.name)">
          + {{ m.name }}
        </button>
      </div>
    </div>

    <template #footer>
      <UiButton kind="primary" wide :loading="busy" @click="save">{{ t('common.save') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
.section {
  display: grid;
  gap: 8px;
  margin-top: 12px;
}

.label {
  margin: 0;
  font-size: 0.82rem;
  font-weight: 600;
  color: var(--tp-text-muted);
}

.chain {
  display: grid;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.chain-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-s);
  background: var(--tp-soft);
}

.chain-row b {
  flex: 1;
  min-width: 0;
}

.index {
  color: var(--tp-text-muted);
  font-size: 0.8rem;
}

.pool {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.chip {
  padding: 4px 10px;
  border: 1px solid var(--tp-border);
  border-radius: 999px;
  background: var(--tp-surface);
  color: var(--tp-text);
  font-size: 0.82rem;
  transition: border-color 0.15s;
}

.chip:hover {
  border-color: var(--tp-secondary);
}
</style>
