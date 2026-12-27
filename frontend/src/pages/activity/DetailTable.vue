<script setup lang="ts">
/* The numbers behind the bars: one row per agent and one column per period, with the totals at the bottom. */
import AgentName from '@/components/AgentName.vue'
import { t } from '@/i18n'
import { fmtDec, fmtInt } from '@/lib/format'
import { sum, type Period } from './logic'

export interface DetailRow { id: number | null; name: string; values: number[]; perDay: number | null }
defineProps<{ rows: DetailRow[]; periods: Period[] }>()
</script>
<template>
  <div class="overflow-x-auto" tabindex="0" role="region" :aria-label="t.activity.detail.region">
    <table class="w-full border-separate border-spacing-0 text-right whitespace-nowrap tabular-nums [&_td]:border-b [&_td]:border-line [&_th]:border-b [&_th]:border-line [&_tr:last-child>*]:border-b-0">
      <caption class="sr-only">{{ t.activity.detail.caption }}</caption>
      <thead>
        <tr class="text-ink-2 *:px-2.5 *:py-2 *:font-medium">
          <th scope="col" class="sticky left-0 z-1 bg-surface pl-0! text-left">{{ t.pages.agent }}</th>
          <th scope="col">{{ t.activity.detail.total }}</th>
          <th scope="col">{{ t.activity.perDay }}</th>
          <th v-for="p in periods" :key="p.title" scope="col" :data-tip="p.title + (p.incomplete ? `\n${t.activity.unverified}` : '')">{{ p.label }}{{ p.incomplete ? ' ⚠' : '' }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="r in rows" :key="r.id ?? r.name" class="*:px-2.5 *:py-2.5" :class="{ 'text-ink-2': r.id === null }">
          <th scope="row" class="sticky left-0 z-1 max-w-48 bg-surface pl-0! text-left font-normal max-sm:max-w-36"><AgentName v-if="r.id !== null" :id="r.id" :name="r.name" /><template v-else>{{ r.name }}</template></th>
          <td class="font-semibold">{{ fmtInt(sum(r.values)) }}</td>
          <td>{{ fmtDec(r.perDay) }}</td>
          <td v-for="(p, i) in periods" :key="p.title" :class="{ 'text-ink-2': p.incomplete || !r.values[i] }">{{ fmtInt(r.values[i] ?? 0) }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
