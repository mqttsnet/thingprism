<script setup lang="ts">
import { computed, ref } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import Avatar from '@/shared/ui/Avatar.vue'
import Icon from '@/shared/ui/Icon.vue'
import Meter from '@/shared/ui/Meter.vue'
import Tile from '@/shared/ui/Tile.vue'

import type { TeamUsage, UsageBy } from '../api'
import { workedText } from '../texts'

/** One member with the accounts they used, or one account with the members who used it. */
type Group = TeamUsage['groups'][number]
type Row = Group['rows'][number]
const props = defineProps<{ group: Group; by: UsageBy }>()

const { providerIcon } = useVendors()
const now = useNow()
const open = ref(true)

const most = computed(() => Math.max(...props.group.rows.map((r) => r.tokens), 1))
const facts = computed(() =>
  [
    formatTokens(props.group.tokens),
    workedText(props.group.seconds),
    props.group.last_at ? t('team.usage.last', { when: sinceText(props.group.last_at, now.value) }) : '',
  ]
    .filter(Boolean)
    .join(' · '),
)
/** What the numbers leave out, for whoever wonders. */
const gaps = (row: Row) =>
  [
    row.unknown_requests ? t('usage.unknown', { count: row.unknown_requests }) : '',
    row.untimed ? t('team.usage.untimed', { count: row.untimed }) : '',
  ]
    .filter(Boolean)
    .join(' · ')
</script>

<template>
  <section>
    <button type="button" :aria-expanded="open" @click="open = !open">
      <Avatar v-if="by === 'member'" :id="group.id" :name="group.name" small />
      <Tile v-else :icon="providerIcon(group.provider) ?? 'key'" size="s" />
      <b>{{ group.name }}</b>
      <span class="tp-sub tp-number">{{ facts }}</span>
      <Icon name="down" :size="16" class="mark" />
    </button>
    <table v-if="open" class="tp-table">
      <thead class="tp-visually-hidden">
        <tr>
          <th>{{ t(by === 'member' ? 'team.usage.account' : 'team.usage.who') }}</th>
          <th>Tokens</th>
          <th>{{ t('team.usage.worked') }}</th>
          <th>{{ t('team.column.last') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in group.rows" :key="`${row.user_id}/${row.account_id}`" :title="gaps(row) || undefined">
          <td>
            <span class="who">
              <Icon v-if="by === 'member'" :name="providerIcon(row.provider) ?? 'key'" :size="17" />
              <Avatar v-else :id="row.user_id" :name="row.user_name" small />
              {{ by === 'member' ? row.account_name : row.user_name }}
              <span v-if="row.seat" class="tp-sub">{{ t('team.usage.seat') }}</span>
            </span>
          </td>
          <td class="tokens">
            <Meter :value="(row.tokens / most) * 100" :label="t('team.usage.share')" color="var(--tp-success-fill)" :height="5" />
            <b class="tp-number">{{ formatTokens(row.tokens) }}</b>
          </td>
          <td class="tp-sub tp-number cell-nowrap">{{ workedText(row.seconds) }}</td>
          <td class="col-low tp-sub cell-nowrap">{{ row.last_at ? sinceText(row.last_at, now) : '—' }}</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<style scoped>
section {
  margin-top: 6px;
}

section > button {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-height: 46px;
  text-align: left;
}

section > button b {
  font-weight: 600;
}

.mark {
  margin-left: auto;
  color: var(--tp-text-muted);
  transition: rotate var(--tp-spring-time) var(--tp-spring);
}

[aria-expanded='false'] .mark {
  rotate: -90deg;
}

.who {
  display: flex;
  align-items: center;
  gap: 9px;
  padding-left: 38px;
}

.tokens {
  width: 34%;
}

.tokens b {
  font-weight: 500;
}

@media (max-width: 760px) {
  .who {
    padding-left: 0;
  }
}
</style>
