<script lang="ts">
export interface HeatRow { key: string | number; label: string; values: (number | null)[] }
export interface HeatColumn { label: string; /** full name, for the tooltip */ title: string }
</script>
<script setup lang="ts">
/* Heatmap with the numbers in the cells: agent × hour, agent × day, weekday × hour.
   Slot `row` for the row header (e.g. AgentName). */
import { computed } from 'vue'
import { t } from '@/i18n'
import { fmtInt } from '@/lib/format'
const props = defineProps<{
  caption: string
  /** header of the first column, e.g. "Agent" */
  corner: string
  rows: HeatRow[]
  columns: HeatColumn[]
  /** unit in the tooltip, e.g. "tickets worked" */
  unit: string
}>()
defineSlots<{ row?: (p: { row: HeatRow }) => unknown }>()

const max = computed(() => Math.max(1, ...props.rows.flatMap((r) => r.values.map((v) => v ?? 0))))
function style(v: number | null) {
  if (!v) return undefined
  const step = Math.ceil((v / max.value) * 5)
  return { background: `var(--heat-${step})`, color: `var(--heat-ink-${step})` }
}
const tip = (r: HeatRow, i: number) => `${r.label} · ${props.columns[i]!.title}: ${r.values[i] == null ? t.activity.noData : `${fmtInt(r.values[i]!)} ${props.unit}`}`
</script>
<template>
  <div class="overflow-x-auto" tabindex="0" role="region" :aria-label="caption">
    <table class="w-full border-separate border-spacing-[2px] text-caption tabular-nums">
      <caption class="sr-only">{{ caption }}</caption>
      <thead>
        <tr class="text-ink-2">
          <th scope="col" class="sticky left-0 z-1 bg-surface pr-3 text-left font-medium">{{ corner }}</th>
          <th v-for="(c, i) in columns" :key="i" scope="col" class="min-w-7 pb-1 font-normal whitespace-pre-line" :data-tip="c.title">{{ c.label }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="r in rows" :key="r.key">
          <th scope="row" class="sticky left-0 z-1 max-w-40 truncate bg-surface pr-3 text-left text-body font-normal"><slot name="row" :row="r">{{ r.label }}</slot></th>
          <td v-for="(v, i) in r.values" :key="i" class="h-8 rounded-[5px] bg-(--heat-0) p-0 text-center text-ink-2 hover:outline-2 hover:outline-ink" :style="style(v)" :data-tip="tip(r, i)">{{ v || '·' }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
