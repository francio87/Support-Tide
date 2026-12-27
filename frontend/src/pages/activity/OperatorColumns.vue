<script setup lang="ts">
/* The work of each agent in columns, one per agent. Legend and numbers are in OperatorTable, which contains it. */
import type { EChartsOption } from 'echarts'
import { computed, useTemplateRef } from 'vue'
import BaseChart from '@/charts/BaseChart.vue'
import { tokens } from '@/composables/useTheme'
import { t } from '@/i18n'
import { fmtDec, fmtInt } from '@/lib/format'
import { tooltipHtml } from '@/lib/html'
import type { Row } from './logic'

const props = defineProps<{
  rows: Row[]
  average: number | null
  /** typical day to mark on each column: only on a single day, as on the bars */
  usual: (number | null)[]
}>()
const box = useTemplateRef('box')
const option = computed<EChartsOption>(() => ({
  grid: { top: 12 },
  tooltip: {
    trigger: 'axis', axisPointer: { type: 'shadow' },
    // ECharts would keep it inside the whole chart, even in the part hidden by scrolling
    position: ([x, y], _params, _el, _rect, { contentSize: [width] }) => {
      const [left, visible] = [box.value?.scrollLeft ?? 0, box.value?.clientWidth ?? Infinity]
      return [x + 16 + width <= left + visible ? x + 16 : Math.max(left, x - 16 - width), y + 16]
    },
    formatter: (p) => {
      const i = (Array.isArray(p) ? p[0]! : p).dataIndex
      const [r, usual] = [props.rows[i]!, props.usual[i]]
      return tooltipHtml(r.name, [
        { label: t.activity.after.taken, value: fmtInt(r.new), color: tokens.value.new }, { label: t.activity.after.old, value: fmtInt(r.old), color: tokens.value.old },
        { label: t.activity.after.worked, value: fmtInt(r.worked) }, ...(usual == null ? [] : [{ label: t.activity.after.usual, value: fmtDec(usual) }]),
      ])
    },
  },
  // the total goes with the name: on top of the column it would end up under the line of the average or of the typical day
  xAxis: { type: 'category', data: props.rows.map((r) => r.name), axisLabel: {
    interval: 0, hideOverlap: false, width: 92, overflow: 'break', lineHeight: 15,
    formatter: (name: string, i: number) => `{total|${fmtInt(props.rows[i]!.worked)}}\n${name}`,
    rich: { total: { color: tokens.value.ink, fontSize: 14, fontWeight: 600, lineHeight: 20 } },
  } },
  yAxis: { type: 'value' },
  series: [
    { type: 'bar', name: t.metrics.taken.label, stack: 'worked', barMaxWidth: 48, color: tokens.value.new, data: props.rows.map((r) => r.new || '-'),
      markLine: props.average === null ? undefined : {
        silent: true, symbol: 'none', animation: false, label: { show: false }, data: [{ yAxis: props.average }],
        lineStyle: { color: tokens.value.accent, width: 2, type: 'dotted' },
      } },
    { type: 'bar', name: t.metrics.old.label, stack: 'worked', barMaxWidth: 48, color: tokens.value.old, data: props.rows.map((r) => r.old || '-') },
    { type: 'line', name: t.activity.typicalDay, color: tokens.value.ink, symbol: 'rect', symbolSize: [56, 3], lineStyle: { opacity: 0 }, silent: true, data: props.usual },
  ],
}))
</script>
<template>
  <!-- with many agents, or on a phone, the names do not fit: the chart scrolls sideways -->
  <div ref="box" class="mb-3 overflow-x-auto" tabindex="0" role="region" :aria-label="t.activity.columns.region">
    <BaseChart :option :height="300" :label="t.activity.columns.label" :style="{ minWidth: `${rows.length * 96}px` }" />
  </div>
</template>
