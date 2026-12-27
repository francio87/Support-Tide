<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { computed } from 'vue'
import { exportUrl, useAgents, useCalendar, useGlobal, useStatus, useToday, useWaiting, useWork } from '@/api/queries'
import BaseChart from '@/charts/BaseChart.vue'
import AgentName from '@/components/AgentName.vue'
import AppIcon from '@/components/AppIcon.vue'
import BaseCard from '@/components/BaseCard.vue'
import HeatmapTable from '@/components/HeatmapTable.vue'
import IncompleteNotice from '@/components/IncompleteNotice.vue'
import PageHeader from '@/components/PageHeader.vue'
import PeriodPicker from '@/components/PeriodPicker.vue'
import ScopeToggle from '@/components/ScopeToggle.vue'
import SegmentedControl from '@/components/SegmentedControl.vue'
import StatTile from '@/components/StatTile.vue'
import { periodsView, workView } from '@/composables/useChartView'
import { today } from '@/composables/useNow'
import { usePeriod } from '@/composables/usePeriod'
import { scopedAgents, unassigned } from '@/composables/useScope'
import { useScopeName } from '@/composables/useScopeName'
import { agentColor } from '@/composables/useSelection'
import { tokens } from '@/composables/useTheme'
import { t } from '@/i18n'
import { dayOf, fmtDate, fmtDec, fmtDelta, fmtInt } from '@/lib/format'
import { tooltipHtml } from '@/lib/html'
import { previousRange } from '@/lib/period'
import { filterWaiting, STALE_DAYS } from '@/lib/waiting'
import DetailTable from './activity/DetailTable.vue'
import HandoversCard from './activity/HandoversCard.vue'
import HoursCard from './activity/HoursCard.vue'
import LongTicketsCard from './activity/LongTicketsCard.vue'
import { describePeriods, drawnPeriods, failed, hourTitle, hourWindow, increments, pad, perDay, rowsOf, sum, sumColumns, type Period, type Row } from './activity/logic'
import OperatorTable from './activity/OperatorTable.vue'

const { state, range, granularity } = usePeriod()
const single = computed(() => range.value.from === range.value.to)
const live = computed(() => range.value.to === today.value)

// ------------------------------------------------------------------- data
const { data: status } = useStatus()
const { data: agents } = useAgents()
const { data: waiting } = useWaiting()
/** Always for everyone: when the selection changes the numbers are recomputed here, without further requests. */
const { data: work, error, isPlaceholderData: busy } = useWork(() => ({ ...range.value, granularity: granularity.value }))
const rows = computed(() => (work.value ? rowsOf(work.value, agents.value ?? [], scopedAgents.value) : []))

// one day: hour by hour
const { data: day, error: dayError, isPlaceholderData: dayBusy } = useToday(() => (single.value ? { date: range.value.from, agents: scopedAgents.value } : null))
// several days: tickets created and comparison with the previous period
const periodParams = computed(() => ({ ...range.value, granularity: granularity.value, metric: 'worked' as const, agents: scopedAgents.value }))
const { data: global, error: globalError, isPlaceholderData: globalBusy } = useGlobal(() => (single.value ? null : periodParams.value))
const completeSince = computed(() => status.value?.complete_since ?? null)
const before = computed(() => previousRange(state.value.unit, range.value))
const comparable = computed(() => !single.value && completeSince.value !== null && before.value.from >= completeSince.value)
const { data: previous, isPlaceholderData: previousStale } = useGlobal(() => (comparable.value ? { ...periodParams.value, ...before.value } : null))

/** Only the requests of the period on screen: the paused ones keep the old data and would seem to be updating forever. */
const updating = computed(() => busy.value || (single.value ? dayBusy : globalBusy).value)

// ------------------------------------------------------------------- numbers at the top
const total = computed(() => ({ new: sum(rows.value.map((r) => r.new)), old: sum(rows.value.map((r) => r.old)), worked: sum(rows.value.map((r) => r.worked)) }))
const created = computed(() => (single.value ? day.value?.created.total : global.value?.created.total))
const noAgent = computed(() => (single.value ? day.value?.unassigned.total : global.value?.unassigned.total))
const average = computed(() => (work.value ? perDay(work.value, rows.value.map((r) => r.id)) : null))
const delta = (now: number | null | undefined, then: number | null | undefined) =>
  (!comparable.value || previousStale.value || updating.value || now == null || then == null ? undefined : fmtDelta(now, then))
/** A single day: how many they usually do together. Half on half days, nothing on non-working days. */
const usual = (key: 'worked' | 'created') => {
  const n = single.value ? day.value?.typical[key] : null
  return n != null && work.value?.workdays ? t.activity.page.usually(fmtDec(n * work.value.workdays)) : undefined
}
const usualTip = computed(() => t.activity.page.usualTip(work.value?.workdays === 0.5, live.value))
const open = computed(() => sum((agents.value ?? []).filter((a) => !scopedAgents.value || scopedAgents.value.includes(a.id)).map((a) => a.open_tickets)))
/** The same filters as the page that opens on click, so the two numbers match. */
const stale = computed(() => waiting.value && filterWaiting(waiting.value.tickets, { unassigned: unassigned.value, due: 'all', agent: null, query: '' }, scopedAgents.value)
  .filter((ticket) => ticket.waiting_days > STALE_DAYS).length)

const who = useScopeName()
const subtitle = computed(() => [
  who.value ?? t.activity.page.overview,
  single.value && work.value && !busy.value && work.value.workdays !== 1 && (work.value.workdays ? t.activity.page.halfDay : t.activity.page.nonWorkingDay),
].filter(Boolean).join(' · '))
/** Only once the number of created tickets is there: while loading or after an error it is unknown. */
const quiet = computed(() => !total.value.worked && created.value === 0)
/** Before this date customer messages are there only for some of the tickets. */
const messagesSince = computed(() => {
  const since = work.value?.customer_messages_since
  return since && range.value.from <= dayOf(since) ? fmtDate(dayOf(since)) : null
})

// ------------------------------------------------------------------- trend
interface Trend { columns: Period[]; new: number[]; old: number[]; created: number[]; upTo: number }
const periods = computed(() => (work.value ? describePeriods(work.value, completeSince.value) : []))
const trend = computed<Trend | null>((shown) => {
  if (single.value) {
    if (!day.value) return null
    const { taken, old, created, current_hour } = day.value
    const [n, o, c] = [increments(taken), increments(old), created.hourly]
    const hours = hourWindow([n, o, c])
    const at = (v: number[]) => hours.map((h) => v[h] ?? 0)
    return { columns: hours.map((h) => ({ label: pad(h), title: hourTitle(h), incomplete: false })), new: at(n), old: at(o), created: at(c),
      upTo: hours.filter((h) => h <= current_hour).length }
  }
  const [w, g] = [work.value, global.value]
  if (!w || !g) return null
  // while the period is changing the two replies may be about different days: the previous chart stays until both are there
  if (g.from !== w.from || g.to !== w.to || g.granularity !== w.granularity) return shown ?? null
  const n = w.periods.length
  return { columns: periods.value, new: sumColumns(rows.value.map((r) => r.by_period.new), n), old: sumColumns(rows.value.map((r) => r.by_period.old), n),
    created: g.created.values, upTo: n }
})
const trendOption = computed<EChartsOption>(() => {
  const shown = trend.value
  if (!shown) return {}
  // a zero would draw its border on top of the axis
  const bars = (v: number[]) => v.map((value, i) => ({ value: value || '-', itemStyle: { opacity: shown.columns[i]!.incomplete ? 0.45 : 1 } }))
  return {
    // a dash for the line, a square for the bars
    legend: { data: [t.metrics.taken.label, t.metrics.old.label, { name: t.activity.created, icon: 'path://M0 0h10v4H0z' }] },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (p) => {
        const i = (Array.isArray(p) ? p[0]! : p).dataIndex
        return tooltipHtml(shown.columns[i]!.title, [
          { label: t.activity.after.taken, value: fmtInt(shown.new[i]!), color: tokens.value.new }, { label: t.activity.after.old, value: fmtInt(shown.old[i]!), color: tokens.value.old },
          { label: t.activity.after.worked, value: fmtInt(shown.new[i]! + shown.old[i]!) }, { label: t.activity.after.created, value: fmtInt(shown.created[i]!), color: tokens.value.ink },
        ], shown.columns[i]!.incomplete ? t.activity.unverified : undefined)
      },
    },
    xAxis: { type: 'category', data: shown.columns.map((c) => (c.incomplete ? `${c.label} ⚠` : c.label)) },
    yAxis: { type: 'value' },
    series: [
      { type: 'bar', name: t.metrics.taken.label, stack: 'worked', color: tokens.value.new, data: bars(shown.new) },
      { type: 'bar', name: t.metrics.old.label, stack: 'worked', color: tokens.value.old, data: bars(shown.old) },
      // the hours of today still to come are not zeros: they stay empty
      { type: 'line', name: t.activity.created, color: tokens.value.ink, showSymbol: shown.columns.length <= 31, data: shown.created.map((v, i) => (i < shown.upTo ? v : null)) },
    ],
  }
})

// ------------------------------------------------------------------- heatmap by agent
const heat = computed(() => {
  if (!single.value) {
    return {
      rows: rows.value.map((r) => ({ key: r.id, label: r.name, values: r.by_period.new.map((n, i) => n + r.by_period.old[i]!) })),
      columns: periods.value.map((p, i) => ({ label: heatLabel(p, i), title: p.incomplete ? t.activity.unverifiedPeriod(p.title) : p.title })),
    }
  }
  if (!day.value) return null
  const { series } = day.value
  const hours = hourWindow(series.map((s) => s.hourly))
  return {
    rows: rows.value.map((r) => {
      const s = series.find((x) => x.agent_id === r.id)
      return { key: r.id, label: r.name, values: hours.map((h) => s?.hourly[h] ?? null) }
    }),
    columns: hours.map((h) => ({ label: pad(h), title: hourTitle(h) })),
  }
})
/** Non-working days. A period can span two years. */
const calendars = [useCalendar(() => Number(range.value.from.slice(0, 4))), useCalendar(() => Number(range.value.to.slice(0, 4)))]
const closed = computed(() => new Set(calendars.flatMap((c) => c.data.value?.days ?? []).filter((d) => !d.weight).map((d) => d.day)))
/** Lines only with chosen agents: there are 8 distinct colors, as many as can be selected. */
const linesAvailable = computed(() => !single.value && scopedAgents.value !== undefined)
const showLines = computed(() => linesAvailable.value && periodsView.value === 'lines')
const drawn = computed(() => (work.value && showLines.value ? drawnPeriods(work.value, rows.value, closed.value) : []))
const linesOption = computed<EChartsOption>(() => {
  const shown = drawn.value
  const worked = (r: Row, i: number) => r.by_period.new[i]! + r.by_period.old[i]!
  return {
    legend: {},
    tooltip: {
      trigger: 'axis',
      formatter: (p) => {
        const i = shown[(Array.isArray(p) ? p[0]! : p).dataIndex]!
        return tooltipHtml(periods.value[i]!.title, rows.value.map((r) => ({ label: r.name, n: worked(r, i), color: agentColor(r.id) }))
          .sort((a, b) => b.n - a.n).map(({ n, ...r }) => ({ ...r, value: fmtInt(n) })), periods.value[i]!.incomplete ? t.activity.unverified : undefined)
      },
    },
    xAxis: { type: 'category', data: shown.map((i) => (periods.value[i]!.incomplete ? `${periods.value[i]!.label} ⚠` : periods.value[i]!.label)) },
    yAxis: { type: 'value' },
    series: rows.value.map((r) => ({ type: 'line', name: r.name, color: agentColor(r.id), emphasis: { focus: 'series' }, data: shown.map((i) => worked(r, i)) })),
  }
})
/** With one day per column: "Tue 02", and also the month where it changes. */
function heatLabel(p: Period, i: number) {
  const mark = p.incomplete ? ' ⚠' : ''
  if (work.value?.granularity !== 'day') return p.label + mark
  return `${p.title.slice(0, 3)}\n${p.label.startsWith('01/') || i === 0 ? p.label : p.label.slice(0, 2)}${mark}`
}

const detailRows = computed(() => [
  ...rows.value.map((r) => ({ id: r.id, name: r.name, perDay: r.per_day, values: r.by_period.new.map((n, i) => n + r.by_period.old[i]!) })),
  { id: null, name: scopedAgents.value ? t.activity.page.totalSelected : t.activity.allAgents, perDay: average.value, values: sumColumns(rows.value.map((r) => r.by_period.new.map((n, i) => n + r.by_period.old[i]!)), periods.value.length) },
  // not while the chart is still the one of the previous period
  ...(trend.value?.columns === periods.value ? [{ id: null, name: t.activity.created, perDay: global.value?.created.daily_avg ?? null, values: trend.value.created }] : []),
])
</script>

<template>
  <PageHeader :title="t.pages.activity" :sub="subtitle">
    <a class="btn max-sm:hidden" :href="exportUrl(periodParams)" download
      :data-tip="t.activity.page.exportTip(!!scopedAgents)"><AppIcon name="download" />{{ t.activity.page.exportCsv }}</a>
  </PageHeader>

  <div class="mb-6 flex flex-wrap items-center gap-x-4 gap-y-3">
    <PeriodPicker />
    <!-- on a narrow screen it is next to the button of the agents, in App.vue -->
    <ScopeToggle class="max-[899px]:hidden" />
  </div>

  <IncompleteNotice :from="range.from" :to="range.to" class="mb-6" />

  <div v-if="!work" class="card px-6 py-14 text-center text-ink-2">{{ failed(error) ?? t.activity.loading }}</div>

  <div v-else class="flex flex-col gap-6">
    <div>
      <div class="stat-row" :class="{ busy: updating }">
        <StatTile :label="t.metrics.worked.label" :value="fmtInt(total.worked)" :delta="usual('worked') ?? delta(total.worked, previous?.all.total)" :tip="t.metrics.worked.desc + (usual('worked') ? `\n\n${usualTip}` : '')">
          <span class="flex flex-wrap gap-x-3 gap-y-0.5">
            <span class="flex items-center gap-1.5 whitespace-nowrap"><span class="swatch bg-(--new)" /><b class="font-semibold text-ink">{{ fmtInt(total.new) }}</b> {{ t.activity.after.taken }}</span>
            <span class="flex items-center gap-1.5 whitespace-nowrap"><span class="swatch bg-(--old)" /><b class="font-semibold text-ink">{{ fmtInt(total.old) }}</b> {{ t.activity.after.old }}</span>
          </span>
        </StatTile>
        <StatTile v-if="!single" :label="t.activity.page.workedPerDay" :value="fmtDec(average)" :delta="delta(average, previous?.daily_avg)"
          :sub="t.activity.page.workdays(work.average.workdays, work.average.from > work.from ? fmtDate(work.average.from) : null)" :tip="t.activity.page.workedPerDayTip" />
        <StatTile :label="t.activity.created" :value="created === undefined ? '–' : fmtInt(created)" :delta="usual('created') ?? delta(created, previous?.created.total)" :tip="usual('created') && usualTip"
          :sub="scopedAgents ? t.activity.page.createdSelected : noAgent === undefined ? undefined : t.activity.page.createdUnassigned(fmtInt(noAgent))" />
        <StatTile v-if="live" :label="t.activity.page.open" :value="agents ? fmtInt(open) : '–'" :sub="t.activity.page.openSub" :tip="t.activity.page.openTip" />
        <StatTile v-if="live" :label="t.activity.page.stalled" :value="stale === undefined ? '–' : fmtInt(stale)" to="/waiting"
          :sub="t.activity.page.stalledSub(STALE_DAYS, unassigned)" />
      </div>
      <p v-if="!single" class="mt-2 px-1 text-caption text-ink-2">
        <template v-if="comparable">{{ t.activity.page.comparison(fmtDate(before.from), fmtDate(before.to), live) }}</template>
        <template v-else-if="completeSince">{{ t.activity.page.noComparison }}</template>
      </p>
    </div>

    <p v-if="quiet" class="card px-6 py-14 text-center text-ink-2" :class="{ busy: updating }">
      {{ t.activity.page.quiet(live && single, !!scopedAgents) }}
    </p>
    <template v-else>
      <BaseCard :title="t.activity.page.work" :sub="t.activity.page.workSub" :class="{ busy }">
        <template v-if="rows.length" #actions><SegmentedControl v-model="workView" :label="t.activity.page.chartType" :options="[{ value: 'bars', label: t.activity.page.bars }, { value: 'columns', label: t.activity.page.columns }]" /></template>
        <OperatorTable v-if="rows.length" :columns="workView === 'columns'" :rows :single :live :workdays="work.workdays" :average-label="scopedAgents ? t.activity.page.averageSelected : t.activity.page.averagePresent" />
        <p v-else class="py-10 text-center text-ink-2">{{ t.activity.page.noReplies }}</p>
        <p v-if="rows.length" class="mt-4 border-t border-line pt-4 text-caption text-ink-2">
          {{ t.activity.page.caveat }}
          <template v-if="messagesSince">{{ t.activity.page.messagesSince(messagesSince) }}</template>
        </p>
      </BaseCard>

      <BaseCard :title="single ? t.activity.page.hourly : t.activity.page.trend(t.activity.per[work.granularity])" :sub="scopedAgents ? t.activity.page.trendSelected : t.activity.page.trendAll"
        :tip="single ? t.activity.page.trendTip : undefined">
        <BaseChart :option="trendOption" :height="300" :busy="updating" :loading="!trend" :error="trend ? null : failed(single ? dayError : globalError)"
          :label="t.activity.page.trendLabel(t.activity.per[single ? 'hour' : work.granularity])" />
      </BaseCard>

      <BaseCard v-if="rows.length" :title="single ? t.activity.page.takenHourly : t.activity.page.workedBy(t.activity.per[work.granularity])"
        :sub="single ? t.activity.page.takenHourlySub : !showLines ? t.activity.page.mapSub : work.granularity === 'day' ? t.activity.page.linesDaysSub : t.activity.page.linesSub">
        <template v-if="linesAvailable" #actions><SegmentedControl v-model="periodsView" :label="t.activity.page.chartType" :options="[{ value: 'map', label: t.activity.page.map }, { value: 'lines', label: t.activity.page.lines }]" /></template>
        <BaseChart v-if="showLines" :option="linesOption" :height="320" :busy="updating" :empty="!drawn.length" :empty-text="t.activity.page.linesEmpty" :label="t.activity.page.linesLabel(t.activity.per[work.granularity])" />
        <HeatmapTable v-else-if="heat" :class="{ busy: updating }" :caption="single ? t.activity.page.takenCaption : t.activity.page.workedCaption(t.activity.per[work.granularity])"
          :corner="t.pages.agent" :rows="heat.rows" :columns="heat.columns" :unit="t.metrics[single ? 'taken' : 'worked'].unit">
          <template #row="{ row }"><AgentName :id="Number(row.key)" :name="row.label" /></template>
        </HeatmapTable>
        <p v-else class="py-10 text-center text-ink-2">{{ failed(dayError) ?? t.activity.loading }}</p>
      </BaseCard>

      <template v-if="!single">
        <HoursCard :range :agents="scopedAgents" />
        <HandoversCard :range :agents="scopedAgents" />
      </template>
      <LongTicketsCard v-if="rows.length" :range :agents="scopedAgents" />
      <details v-if="!single" class="card group min-w-0 p-5 max-sm:p-4">
        <summary class="text-lead font-semibold">{{ t.activity.page.details }} <span class="text-body font-normal text-ink-2">{{ t.activity.page.detailsSub(t.activity.per[work.granularity]) }}</span></summary>
        <DetailTable class="mt-4" :class="{ busy }" :rows="detailRows" :periods />
      </details>
    </template>
  </div>
</template>
