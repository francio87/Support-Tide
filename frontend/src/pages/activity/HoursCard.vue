<script setup lang="ts">
/* Hours of the day: average by weekday and hour. HeatmapTable only shows whole numbers: here one decimal is needed. */
import { computed, ref, useTemplateRef, watch } from 'vue'
import { useHeatmap } from '@/api/queries'
import BaseChart from '@/charts/BaseChart.vue'
import BaseCard from '@/components/BaseCard.vue'
import SegmentedControl from '@/components/SegmentedControl.vue'
import { t } from '@/i18n'
import { locale } from '@/i18n/language'
import { fmtDec, fmtInt } from '@/lib/format'
import { failed, hourTitle, hourWindow, pad, sum } from './logic'

const props = defineProps<{ range: { from: string; to: string }; agents?: number[] }>()
type Kind = 'taken' | 'replies' | 'created'
const KINDS: Record<Kind, { label: string; sub: string; unit: string }> = {
  taken: { label: t.metrics.taken.label, sub: t.activity.hoursCard.takenSub, unit: t.activity.hoursCard.tickets },
  replies: { label: t.metrics.replies.label, sub: t.activity.hoursCard.repliesSub, unit: t.activity.hoursCard.replies },
  created: { label: t.activity.created, sub: t.activity.hoursCard.createdSub, unit: t.activity.hoursCard.tickets },
}
const options = (Object.keys(KINDS) as Kind[]).map((value) => ({ value, label: KINDS[value].label }))
const kind = ref<Kind>('taken')
const { data, error, isPending, isPlaceholderData } = useHeatmap(() => ({ ...props.range, metric: kind.value, agents: props.agents }))
const label = computed(() => t.activity.hoursCard.label(KINDS[kind.value].label))

/** Monday to Sunday, capitalized: 1 January 2024 was a Monday. */
const DAYS = Array.from({ length: 7 }, (_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(locale, { weekday: 'long' }))
  .map((day) => day.charAt(0).toLocaleUpperCase(locale) + day.slice(1))
const hours = computed(() => (data.value ? hourWindow(data.value.values) : []))
const empty = computed(() => !data.value?.values.some((day) => sum(day)))
const rows = computed(() => DAYS.flatMap((name, d) => {
  const [days, values] = [data.value!.average.weekday_days[d]!, data.value!.average.values[d]!]
  if (!days) return [] // this weekday is not in the period, or not among the verified days
  return [{ name, days, total: sum(values) / days, cells: hours.value.map((h) => ({ h, n: values[h]!, avg: values[h]! / days })) }]
}))
const short = (avg: number) => (avg < 0.05 ? `<${fmtDec(0.1)}` : fmtDec(avg)) // a zero would look like "none"
const max = computed(() => Math.max(...rows.value.flatMap((r) => r.cells.map((c) => c.avg))))
function style(v: number) {
  if (!v) return undefined
  const step = Math.ceil((v / max.value) * 5)
  return { background: `var(--heat-${step})`, color: `var(--heat-ink-${step})` }
}
// on narrow screens it starts at 7: the hours of the night, almost empty, stay on the left
const box = useTemplateRef('box')
watch(box, (el) => { if (el) el.scrollLeft = (7 - hours.value[0]!) * 34 })
</script>
<template>
  <BaseCard :title="t.activity.hoursCard.title" :sub="KINDS[kind].sub" :tip="t.activity.hoursCard.tip">
    <template #actions><SegmentedControl v-model="kind" :label="t.activity.hoursCard.kind" :options /></template>
    <BaseChart v-if="!data || empty" :option="{}" label="" :height="160" :loading="isPending" :error="failed(error)" empty :empty-text="t.activity.hoursCard.empty" />
    <div v-else :class="{ busy: isPlaceholderData }">
      <div ref="box" class="overflow-x-auto" tabindex="0" role="region" :aria-label="label">
        <table class="w-full border-separate border-spacing-[2px] text-caption tabular-nums">
          <caption class="sr-only">{{ label }}</caption>
          <thead>
            <tr class="text-ink-2">
              <th scope="col" class="sticky left-0 z-1 bg-surface pr-3 text-left font-medium">{{ t.activity.hoursCard.day }}</th>
              <th v-for="h in hours" :key="h" scope="col" class="min-w-8 pb-1 font-normal" :data-tip="hourTitle(h)">{{ pad(h) }}</th>
              <th scope="col" class="min-w-14 pb-1 pl-2 text-right font-medium">{{ t.activity.hoursCard.allDay }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in rows" :key="r.name">
              <th scope="row" class="sticky left-0 z-1 bg-surface pr-3 text-left text-body font-normal">{{ r.name }}</th>
              <td v-for="c in r.cells" :key="c.h" class="h-8 rounded-[5px] bg-(--heat-0) p-0 text-center text-ink-2 hover:outline-2 hover:outline-ink" :style="style(c.avg)"
                :data-tip="t.activity.hoursCard.cell(r.name, hourTitle(c.h), c.avg ? short(c.avg) : '0', KINDS[kind].unit, fmtInt(c.n), t.format.days(fmtInt(r.days)))">{{ c.avg ? short(c.avg) : '·' }}</td>
              <td class="pl-2 text-right text-body font-semibold">{{ fmtDec(r.total) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="mt-3 text-caption text-ink-2">{{ t.activity.hoursCard.note }}</p>
    </div>
  </BaseCard>
</template>
