<script setup lang="ts">
import { computed } from 'vue'

import { usePreferences } from '@/app/preferences'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import SelectField from '@/shared/ui/SelectField.vue'

import { BROWSERS, whereOf, WHERE_ICONS, type SignInBrowser, type SignInForm, type Where } from '../../signInForm'
import type { Provider } from '../../vendors'

/**
 * 在哪里登录: in a window of the account's own, in the computer's browser, or anywhere with a link. The
 * official program does the sign-in in all three; what differs is the way out and who is signed in there.
 */
const props = defineProps<{ provider: Provider; proxyName: string }>()
const form = defineModel<SignInForm>({ required: true })
const preferences = usePreferences()

const places = computed<Where[]>(() => ['builtin', 'system_browser', ...(props.provider.login_methods.includes('link') ? (['link'] as const) : [])])
const where = computed(() => whereOf(form.value, props.provider))
const browser = computed({
  get: () => form.value.browser,
  set: (value: string) => {
    const picked = (BROWSERS.includes(value as SignInBrowser) ? value : 'default') as SignInBrowser
    form.value.browser = picked
    preferences.signInBrowser = picked
  },
})

function choose(next: Where) {
  form.value.method = next === 'link' ? 'link' : 'browser'
  if (next !== 'link') {
    form.value.place = next
    preferences.signInPlace = next
  }
}
function onKey(event: KeyboardEvent) {
  const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key]
  if (!step) return
  event.preventDefault()
  const at = (places.value.findIndex((p) => p === where.value) + step + places.value.length) % places.value.length
  choose(places.value[at]!)
  ;(event.currentTarget as HTMLElement).querySelectorAll('button')[at]?.focus()
}
</script>

<template>
  <div class="field">
    <span class="question">{{ t('signIn.where.title') }}</span>
    <div class="places" role="radiogroup" :aria-label="t('signIn.where.title')" @keydown="onKey">
      <button
        v-for="(place, i) in places"
        :key="place"
        type="button"
        role="radio"
        :aria-checked="where === place"
        :tabindex="where === place || (!where && i === 0) ? 0 : -1"
        @click="choose(place)"
      >
        <Icon :name="WHERE_ICONS[place]" />
        <b>{{ t(`signIn.where.${place}.label`) }}</b>
        <span class="tp-sub">{{ t(`signIn.where.${place}.hint`) }}</span>
        <em v-if="place === 'builtin'">{{ t('signIn.where.best') }}</em>
      </button>
    </div>
    <template v-if="where === 'system_browser'">
      <SelectField
        v-model="browser"
        :label="t('signIn.where.which')"
        :options="BROWSERS.map((value) => ({ value, label: t(`signIn.where.browsers.${value}`) }))"
      />
      <p class="tp-sub tp-warn">{{ proxyName ? t('signIn.where.ownNetworkNot', { proxy: proxyName }) : t('signIn.where.ownNetwork') }}</p>
    </template>
  </div>
</template>

<style scoped>
.field {
  display: grid;
  gap: 8px;
  margin-top: 16px;
}

.question {
  color: var(--tp-text-muted);
  font-size: 12.5px;
}

.places {
  display: grid;
  grid-auto-columns: 1fr;
  grid-auto-flow: column;
  gap: 8px;
}

button {
  position: relative;
  display: grid;
  align-content: start;
  gap: 3px;
  padding: 13px 14px 12px;
  border: 1px solid transparent;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  text-align: left;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    border-color 0.16s,
    background-color 0.16s;
}

button:hover {
  background: var(--tp-soft-strong);
}

button:active {
  transform: scale(0.98);
  transition-duration: 0.06s;
}

[aria-checked='true'] {
  border-color: var(--tp-text);
  background: var(--tp-surface);
}

b {
  margin-top: 5px;
  font-weight: 600;
}

button .tp-sub {
  line-height: 1.45;
}

em {
  position: absolute;
  top: 11px;
  right: 12px;
  color: var(--tp-text-muted);
  font-size: 11.5px;
  font-style: normal;
}

p {
  line-height: 1.55;
}

@media (max-width: 760px) {
  .places {
    grid-auto-flow: row;
  }
}
</style>
