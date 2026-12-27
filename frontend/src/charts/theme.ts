import type { Tokens } from '@/composables/useTheme'
import { fmtInt } from '@/lib/format'

const FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'

/** ECharts theme: the same axes, legend, tooltip and marks in every chart. The pages only pass data and colors. */
export function chartTheme(t: Tokens) {
  const text = { color: t.ink2, fontFamily: FONT, fontSize: 12 }
  const category = {
    axisLine: { lineStyle: { color: t.axis } }, axisTick: { show: false }, splitLine: { show: false },
    axisLabel: { ...text, hideOverlap: true },
  }
  return {
    color: t.series,
    textStyle: { fontFamily: FONT },
    grid: { left: 4, right: 12, top: 36, bottom: 4, outerBoundsMode: 'same', outerBoundsContain: 'axisLabel' },
    categoryAxis: category,
    valueAxis: {
      axisLine: { show: false }, axisTick: { show: false }, minInterval: 1,
      splitLine: { lineStyle: { color: t.grid } }, axisLabel: { ...text, formatter: (v: number) => fmtInt(v) },
    },
    legend: { left: 0, top: 0, padding: 0, itemWidth: 10, itemHeight: 10, itemGap: 16, icon: 'roundRect', textStyle: text,
      inactiveColor: t.axis, pageTextStyle: text, pageIconColor: t.ink2, pageIconInactiveColor: t.axis },
    tooltip: {
      backgroundColor: t.surface, borderColor: t.axis, borderWidth: 1, padding: [8, 12], confine: true,
      textStyle: { color: t.ink, fontFamily: FONT, fontSize: 13 },
      axisPointer: { lineStyle: { color: t.axis }, shadowStyle: { color: t.grid, opacity: 0.4 } },
      valueFormatter: (v: unknown) => (typeof v === 'number' ? fmtInt(v) : '–'),
    },
    // the border in the surface color separates stacked segments and neighboring slices
    bar: { barMaxWidth: 24, itemStyle: { borderRadius: 3, borderColor: t.surface, borderWidth: 1 } },
    line: { lineStyle: { width: 2 }, symbol: 'circle', symbolSize: 8, itemStyle: { borderColor: t.surface, borderWidth: 2 } },
  }
}
