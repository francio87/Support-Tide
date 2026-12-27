<script setup lang="ts">
import type { ECElementEvent, EChartsOption } from 'echarts'
import { computed, ref, useTemplateRef, watch } from 'vue'
import { useHandovers, useHeatmap, useWork, useWorkTickets } from '@/api/queries'
import type { Metric, WorkAgent } from '@/api/types'
import BaseChart from '@/charts/BaseChart.vue'
import BaseCard from '@/components/BaseCard.vue'
import HeatmapTable from '@/components/HeatmapTable.vue'
import IncompleteNotice from '@/components/IncompleteNotice.vue'
import SegmentedControl from '@/components/SegmentedControl.vue'
import StatTile from '@/components/StatTile.vue'
import { today } from '@/composables/useNow'
import { usePeriod } from '@/composables/usePeriod'
import { tokens } from '@/composables/useTheme'
import { t } from '@/i18n'
import { dayOf, fmtDate, fmtDec, fmtInt } from '@/lib/format'
import { tooltipHtml } from '@/lib/html'
import { periodLabel, periodTitle } from '@/lib/period'
import { hourTitle, pad, perDay } from '../activity/logic'
import { receiversOf } from './agent'
import ColleagueList from './ColleagueList.vue'
import TicketList from './TicketList.vue'

const props = defineProps<{ id: number; name: string; /** tickets open and assigned right now */ open: number }>()
const { range, granularity } = usePeriod()
const single = computed(() => range.value.from === range.value.to)
const live = computed(() => range.value.to === today.value)

const { data: work, error, isPlaceholderData: busy } = useWork(() => ({ ...range.value, granularity: granularity.value }))
/** undefined = no activity in the period: the API only lists agents who replied. */
const agent = computed<WorkAgent | undefined>(() => work.value?.agents.find((a) => a.agent_id === props.id))
const { data: list, error: listError, isPlaceholderData: listBusy } = useWorkTickets(() => ({ ...range.value, agent: props.id }))

/** Notices only if the chosen period starts before the data was complete. */
const startsBefore = (day: string | null | undefined) => (day && range.value.from < day ? fmtDate(day) : null)
const reopenedSince = computed(() => {
  const since = work.value?.customer_messages_since
  return startsBefore(since && dayOf(since))
})

const newSub = computed(() => {
  const a = agent.value
  if (!a?.new) return undefined
  const parts = [a.from_colleague && t.agent.stats.fromColleagues(a.from_colleague), a.support && t.agent.stats.helping(a.support)]
  return parts.filter(Boolean).join(', ') || undefined
})

const workedTip = computed(() => `${t.metrics.worked.desc}\n\n${t.agent.stats.workedTip(agent.value?.typical === null)}`)

// Bars by period
const lower = (m: Metric) => t.metrics[m].label.toLowerCase()
const period = ref<string | null>(null)
watch(() => work.value?.periods.join(), () => { period.value = null })
const typical = computed(() => (work.value?.granularity === 'day' ? agent.value?.typical ?? null : null))
/** How much they usually do on the chosen day: half on half days, nothing on public holidays. */
const usual = computed(() => (single.value && work.value?.workdays && agent.value?.typical != null ? agent.value.typical * work.value.workdays : null))
const bars = computed<EChartsOption>(() => {
  const [w, a] = [work.value, agent.value]
  if (!w || !a) return {}
  const series = (key: 'new' | 'old') => a.by_period[key].map((value, i) => ({
    value: value || '-', // a zero would draw its white border over the axis
    itemStyle: { opacity: period.value && period.value !== w.periods[i] ? 0.3 : 1 },
  }))
  const highest = Math.max(...a.by_period.new.map((n, i) => n + a.by_period.old[i]!))
  return {
    legend: { data: [t.metrics.taken.label, t.metrics.old.label] },
    grid: { right: typical.value === null ? 12 : 48 },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (p) => {
        const i = (Array.isArray(p) ? p[0]! : p).dataIndex
        const [n, o, r] = [a.by_period.new[i]!, a.by_period.old[i]!, a.by_period.replies[i]!]
        return tooltipHtml(periodTitle(w.granularity, w.periods[i]!), [
          { label: lower('taken'), value: fmtInt(n), color: tokens.value.new }, { label: lower('old'), value: fmtInt(o), color: tokens.value.old },
          { label: lower('worked'), value: fmtInt(n + o) }, { label: lower('replies'), value: fmtInt(r) },
        ])
      },
    },
    xAxis: { type: 'category', data: w.periods.map((p) => periodLabel(p, w.granularity)), triggerEvent: true },
    // the typical-day line is not part of the automatic scale
    yAxis: { type: 'value', max: typical.value !== null && typical.value > highest ? Math.ceil(typical.value) + 1 : undefined },
    series: [
      { type: 'bar', name: t.metrics.taken.label, stack: 'worked', color: tokens.value.new, cursor: 'pointer', data: series('new') },
      { type: 'bar', name: t.metrics.old.label, stack: 'worked', color: tokens.value.old, cursor: 'pointer', data: series('old'),
        markLine: typical.value === null ? undefined : {
          silent: true, symbol: 'none', animation: false, data: [{ yAxis: typical.value }],
          lineStyle: { color: tokens.value.ink, width: 1.5, type: 'solid' },
          label: { position: 'end', color: tokens.value.ink, formatter: `${t.agent.trend.typical}\n${fmtDec(typical.value)}` },
        } },
    ],
  }
})
function pickPeriod(e: ECElementEvent) {
  const start = work.value?.periods[e.dataIndex]
  if (start) period.value = period.value === start ? null : start
}
const picked = computed(() => {
  const i = work.value && period.value ? work.value.periods.indexOf(period.value) : -1
  const a = agent.value
  if (i < 0 || !work.value || !a) return null
  const [n, o] = [a.by_period.new[i]!, a.by_period.old[i]!]
  return t.agent.trend.picked(periodTitle(work.value.granularity, period.value!), n, o)
})
const listBox = useTemplateRef('listBox')
function goToList() {
  listBox.value?.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
  listBox.value?.focus({ preventScroll: true })
}

// Day of the week × hour
const heatMetric = ref<'taken' | 'old' | 'replies'>('taken')
const heatOptions = (['taken', 'old', 'replies'] as const).map((value) => ({ value, label: t.metrics[value].label }))
const { data: heat, error: heatError, isPlaceholderData: heatBusy } = useHeatmap(() => ({ ...range.value, metric: heatMetric.value, agents: [props.id] }))
/** From 8 to 18, wider only if they worked at other hours. */
const hours = computed(() => {
  const used = Array.from({ length: 24 }, (_, h) => h).filter((h) => heat.value?.values.some((day) => day[h]))
  const [first, last] = [Math.min(8, ...used), Math.max(18, ...used)]
  return Array.from({ length: last - first + 1 }, (_, i) => first + i)
})
const heatRows = computed(() => t.agent.heat.weekdays
  .map((label, d) => ({ key: d, label, values: hours.value.map((h) => heat.value?.values[d]?.[h] ?? 0) }))
  .filter((r) => heat.value?.weekday_days[r.key]))
const heatColumns = computed(() => hours.value.map((h) => ({ label: pad(h), title: hourTitle(h) })))

// Handovers between colleagues
const { data: handovers, error: handoversError, isPlaceholderData: handoversBusy } = useHandovers(() => range.value)
const colleagues = (key: 'taken' | 'support') => (agent.value?.colleagues ?? [])
  .filter((c) => c[key]).map((c) => ({ agent_id: c.agent_id, name: c.name, n: c[key] })).sort((a, b) => b.n - a.n)
const passed = computed(() => receiversOf(handovers.value, props.id))
const noHandovers = computed(() => handovers.value && !passed.value.length && !agent.value?.colleagues.length)
const estimatedUntil = computed(() => {
  const since = handovers.value?.recorded_since
  return since ? startsBefore(dayOf(since)) : null
})
</script>

<template>
  <div v-if="!work" class="card px-6 py-14 text-center text-ink-2">{{ error ? t.agent.unavailable(error.message) : t.agent.loading }}</div>

  <div v-else class="flex flex-col gap-6">
    <IncompleteNotice :from="range.from" :to="range.to" />

    <div v-if="!agent" class="card px-6 py-14 text-center" :class="{ busy }">
      <p class="text-lead font-semibold">{{ t.agent.empty.title }}</p>
      <p class="mt-1 text-ink-2">{{ t.agent.empty.text(name) }}{{ live ? ` ${t.agent.empty.open(open)}` : '' }}</p>
    </div>

    <template v-else>
      <div>
        <div class="stat-row" :class="{ busy }">
          <StatTile :label="t.metrics.worked.label" :value="fmtInt(agent.worked)" :delta="usual === null ? undefined : t.agent.stats.usually(fmtDec(usual))"
            :sub="single ? undefined : t.agent.stats.perDay(fmtDec(perDay(work, [id])), work.average.from > work.from ? fmtDate(work.average.from) : null, agent.typical === null ? null : fmtDec(agent.typical))"
            :tip="workedTip" />
          <StatTile :label="t.metrics.taken.label" :color="tokens.new" :value="fmtInt(agent.new)" :sub="newSub" :tip="t.metrics.taken.desc" />
          <StatTile :label="t.metrics.old.label" :color="tokens.old" :value="fmtInt(agent.old)" :sub="agent.reopened ? t.agent.stats.reopened(agent.reopened, reopenedSince !== null) : undefined"
            :tip="`${t.metrics.old.desc} ${t.agent.stats.reopenedTip}`" />
          <StatTile :label="t.agent.stats.repliesSent" :value="fmtInt(agent.replies)" :sub="agent.worked ? t.agent.stats.repliesPerTicket(fmtDec(agent.replies / agent.worked)) : undefined" :tip="t.metrics.replies.desc" />
          <StatTile v-if="live" :label="t.agent.stats.open" :value="fmtInt(open)" :sub="t.agent.stats.openSub" :tip="t.agent.stats.openTip" />
        </div>
        <p class="mt-3 px-1 text-caption text-ink-2">
          {{ t.agent.stats.effort }}
          <template v-if="reopenedSince">{{ t.agent.stats.reopenedSince(reopenedSince) }}</template>
        </p>
      </div>

      <!-- on a single day the tickets matter: the list moves right below the numbers -->
      <BaseCard v-if="!single" :title="t.agent.trend.title[work.granularity]"
        :sub="typical === null ? undefined : t.agent.trend.sub">
        <BaseChart :option="bars" :busy :label="t.agent.trend.chart(name)" @select="pickPeriod" />
        <p class="mt-3 flex min-h-5 flex-wrap gap-x-4 gap-y-1 text-ink-2" aria-live="polite">
          <template v-if="picked">
            <span class="text-ink first-letter:uppercase">{{ picked }}</span>
            <button type="button" class="link" @click="goToList">{{ t.agent.trend.goToList }}</button>
            <button type="button" class="link" @click="period = null">{{ t.agent.trend.showAll }}</button>
          </template>
          <template v-else>{{ t.agent.trend.help }}</template>
        </p>
      </BaseCard>

      <div ref="listBox" tabindex="-1" class="scroll-mt-20 rounded-card outline-none">
        <TicketList v-model:period="period" :work :agent :single :tickets="list?.tickets" :error="listError?.message" :busy="listBusy" />
      </div>

      <BaseCard :title="single ? t.agent.heat.titleSingle : t.agent.heat.title" :sub="t.agent.heat.sub[heatMetric]" :tip="t.metrics[heatMetric].desc">
        <template #actions><SegmentedControl v-model="heatMetric" :label="t.agent.heat.metric" :options="heatOptions" /></template>
        <HeatmapTable v-if="heat" :class="{ busy: heatBusy }" :caption="t.agent.heat.caption" :corner="t.units.day" :rows="heatRows" :columns="heatColumns" :unit="t.metrics[heat.metric as typeof heatMetric].unit" />
        <p v-else class="py-14 text-center text-ink-2">{{ heatError ? t.agent.heat.unavailable(heatError.message) : t.agent.loading }}</p>
      </BaseCard>
    </template>

    <BaseCard v-if="agent || passed.length" :title="t.agent.handovers.title" :sub="t.agent.handovers.sub">
      <p v-if="noHandovers" class="text-ink-2" :class="{ busy: busy || handoversBusy }">{{ t.agent.handovers.none }}</p>
      <div v-else class="grid gap-x-8 gap-y-6 md:grid-cols-3" :class="{ busy: busy || handoversBusy }">
        <ColleagueList :title="t.agent.handovers.taken" :tip="t.agent.handovers.takenTip" :rows="colleagues('taken')" />
        <ColleagueList :title="t.agent.handovers.helped" :tip="t.agent.handovers.helpedTip" :rows="colleagues('support')" />
        <ColleagueList :title="t.agent.handovers.passed" :tip="t.agent.handovers.passedTip"
          :missing="handovers ? undefined : handoversError ? t.agent.unavailable(handoversError.message) : t.agent.loading"
          :rows="passed.map((r) => ({ ...r, n: r.tickets.length }))" />
      </div>
      <p v-if="estimatedUntil" class="mt-5 border-t border-line pt-4 text-caption text-ink-2">
        {{ t.agent.handovers.estimated(estimatedUntil) }}
      </p>
    </BaseCard>
  </div>
</template>
