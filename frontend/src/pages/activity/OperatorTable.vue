<script setup lang="ts">
/* The work of each agent: bar, numbers and comparison with the average and the typical day. In a narrow card the numbers go under the bar.
   With `columns` the bars give way to a column chart above the table. */
import { computed } from 'vue'
import AgentName from '@/components/AgentName.vue'
import InfoTip from '@/components/InfoTip.vue'
import { t } from '@/i18n'
import { fmtDec, fmtInt } from '@/lib/format'
import { averageWorked, type Row } from './logic'
import OperatorColumns from './OperatorColumns.vue'

const props = defineProps<{
  rows: Row[]
  /** a single day: the typical day is compared with the tickets worked, otherwise with the daily average */
  single: boolean
  workdays: number
  /** the period reaches today: the tickets open right now are shown too */
  live: boolean
  averageLabel: string
  columns: boolean
}>()
const average = computed(() => averageWorked(props.rows))
/** On a single day: 1, 0.5 or 0 according to the Calendar. Over several days the typical day stays whole. */
const usual = (r: Row) => (r.typical === null || !props.workdays ? null : props.single ? r.typical * props.workdays : r.typical)
const max = computed(() => Math.max(1, average.value ?? 0, ...props.rows.flatMap((r) => [r.worked, props.single ? usual(r) ?? 0 : 0])))
const pct = (n: number) => `${(n / max.value) * 100}%`
const summary = (r: Row) => [
  t.activity.table.sumTaken(r.new), t.activity.table.sumOld(r.old, r.reopened),
  !props.single && r.per_day !== null && t.activity.table.sumPerDay(fmtDec(r.per_day)),
  usual(r) !== null && t.activity.table.sumUsual(fmtDec(usual(r)), !props.single),
  props.live && r.open !== null && t.activity.table.sumOpen(fmtInt(r.open)),
].filter(Boolean).join(' · ')
</script>
<template>
  <!-- the layout depends on the width of the card: with the agents beside it, it is much narrower than the window -->
  <div class="@container">
    <ul class="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-caption text-ink-2" :aria-label="t.activity.table.legend">
      <li class="flex items-center gap-1.5"><span class="swatch bg-(--new)" />{{ t.metrics.taken.label }}</li>
      <li class="flex items-center gap-1.5"><span class="swatch bg-(--old)" />{{ t.metrics.old.label }}</li>
      <li v-if="single && rows.some((r) => usual(r) !== null)" class="flex items-center gap-1.5" :class="{ '@max-4xl:hidden': !columns }"><span class="h-3.5 w-0.5 rounded-full bg-ink" />{{ t.activity.typicalDay }}</li>
      <li v-if="average !== null" class="flex items-center gap-1.5"><span class="h-3.5 border-l-2 border-dotted border-accent" />{{ averageLabel }}: {{ fmtDec(average) }}</li>
    </ul>
    <OperatorColumns v-if="columns" :rows :average :usual="rows.map((r) => (single ? usual(r) : null))" />
    <table class="w-full border-collapse text-right tabular-nums">
      <caption class="sr-only">{{ t.activity.table.caption }}</caption>
      <thead>
        <tr class="border-b border-line text-ink-2 *:py-2 *:pl-4 *:align-bottom *:font-medium">
          <th scope="col" class="pl-0! text-left @4xl:w-44">{{ t.pages.agent }}</th>
          <th v-if="!columns" class="w-full @max-4xl:hidden" aria-hidden="true" />
          <th scope="col" class="whitespace-nowrap @max-4xl:hidden"><span class="inline-flex items-center gap-1.5">{{ t.metrics.taken.label }}<InfoTip :text="t.metrics.taken.desc" /></span></th>
          <th scope="col" class="whitespace-nowrap @max-4xl:hidden"><span class="inline-flex items-center gap-1.5">{{ t.metrics.old.label }}<InfoTip :text="t.metrics.old.desc" /></span></th>
          <th scope="col">{{ t.metrics.worked.label }}</th>
          <th v-if="!single" scope="col" class="whitespace-nowrap @max-4xl:hidden">{{ t.activity.perDay }}</th>
          <th scope="col" class="whitespace-nowrap @max-4xl:hidden"><span class="inline-flex items-center gap-1.5">{{ t.activity.table.usual }}<InfoTip :text="t.activity.table.usualTip" /></span></th>
          <th v-if="live" scope="col" class="whitespace-nowrap @max-4xl:hidden"><span class="inline-flex items-center gap-1.5">{{ t.activity.openNow }}<InfoTip :text="t.activity.table.openTip" /></span></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="r in rows" :key="r.id" class="relative border-b border-line last:border-0 hover:bg-page *:py-2.5 *:pl-4 *:align-top">
          <th scope="row" class="max-w-0 pl-0! text-left font-normal @max-4xl:w-full @4xl:w-44 @4xl:min-w-44">
            <AgentName :id="r.id" :name="r.name" stretch />
            <div class="mt-1.5 @4xl:hidden">
              <div v-if="!columns" class="flex h-3 gap-0.5" aria-hidden="true">
                <span v-if="r.new" class="rounded-[3px] bg-(--new)" :style="{ width: pct(r.new) }" /><span v-if="r.old" class="rounded-[3px] bg-(--old)" :style="{ width: pct(r.old) }" />
              </div>
              <p class="mt-1 text-caption text-ink-2">{{ summary(r) }}</p>
            </div>
          </th>
          <td v-if="!columns" class="@max-4xl:hidden" aria-hidden="true">
            <div class="relative h-5">
              <div class="flex h-full items-center gap-0.5">
                <span v-if="r.new" class="h-4 rounded-[3px] bg-(--new)" :style="{ width: pct(r.new) }" /><span v-if="r.old" class="h-4 rounded-[3px] bg-(--old)" :style="{ width: pct(r.old) }" />
              </div>
              <span v-if="single && usual(r) !== null" class="absolute -inset-y-0.5 w-0.5 -translate-x-1/2 rounded-full bg-ink ring-2 ring-surface" :style="{ left: pct(usual(r)!) }" />
              <span v-if="average !== null" class="absolute -inset-y-2.5 -translate-x-1/2 border-l-2 border-dotted border-accent" :style="{ left: pct(average) }" />
            </div>
          </td>
          <td class="@max-4xl:hidden">{{ fmtInt(r.new) }}<span v-if="r.from_colleague" class="block text-caption whitespace-nowrap text-ink-2">{{ t.activity.table.fromColleagues(r.from_colleague) }}</span></td>
          <td class="@max-4xl:hidden">{{ fmtInt(r.old) }}<span v-if="r.reopened" class="block text-caption whitespace-nowrap text-ink-2">{{ t.activity.table.reopened(r.reopened) }}</span></td>
          <td class="font-semibold">{{ fmtInt(r.worked) }}</td>
          <td v-if="!single" class="@max-4xl:hidden">{{ fmtDec(r.per_day) }}</td>
          <td class="text-ink-2 @max-4xl:hidden">{{ fmtDec(usual(r)) }}</td>
          <td v-if="live" class="@max-4xl:hidden">{{ r.open === null ? '–' : fmtInt(r.open) }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
