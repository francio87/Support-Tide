<script setup lang="ts">
import { computed, reactive } from 'vue'
import type { Work, WorkAgent, WorkTicket } from '@/api/types'
import BaseCard from '@/components/BaseCard.vue'
import DataTable, { type Column } from '@/components/DataTable.vue'
import SearchField from '@/components/SearchField.vue'
import SegmentedControl from '@/components/SegmentedControl.vue'
import TagBadge from '@/components/TagBadge.vue'
import TicketLink from '@/components/TicketLink.vue'
import { t } from '@/i18n'
import { dayOf, fmtDate, fmtInt } from '@/lib/format'
import { periodLabel } from '@/lib/period'
import { statusName } from '@/lib/status'
import { filterTickets, KINDS, ORDERS, type Kind, type Order } from './agent'

const props = defineProps<{ work: Work; agent: WorkAgent; tickets?: WorkTicket[]; error?: string; busy: boolean; /** a single day: no choice of period */ single: boolean }>()
/** First day of the period chosen on the chart or in the menu. */
const period = defineModel<string | null>('period', { required: true })

const filters = reactive({ kind: 'all' as Kind, query: '', order: 'recent' as Order })
const kindOptions = (Object.keys(KINDS) as Kind[]).map((value) => ({ value, label: KINDS[value] }))
const periodOptions = computed(() => props.work.periods
  .map((value, i) => ({ value, label: periodLabel(value, props.work.granularity), n: props.agent.by_period.new[i]! + props.agent.by_period.old[i]! }))
  .filter((p) => p.n))

const rows = computed(() => filterTickets(props.tickets ?? [], { ...filters, period: period.value }, props.work.periods))
/** Another list starts again from its first rows; new data of the same list does not. */
const list = computed(() => JSON.stringify([filters, period.value, props.agent.agent_id, props.work.from, props.work.to]))

const narrowed = computed(() => filters.kind !== 'all' || filters.query !== '' || period.value !== null)
function reset() {
  Object.assign(filters, { kind: 'all', query: '' })
  period.value = null
}

/** With a colleague in between, the customer already had a reply: the ticket was not in the queue. */
const age = (row: WorkTicket) =>
  (!row.age_days ? t.agent.list.sameDay : row.kind === 'new' && !row.tag ? t.agent.list.inQueue(row.age_days) : t.agent.list.before(row.age_days))

// Columns cannot be sorted: the order is chosen from the menu.
const columns = computed<Column<WorkTicket>[]>(() => [
  ...(props.single ? [] : [{ key: 'day', label: t.units.day }]),
  { key: 'subject', label: t.agent.list.ticket },
  { key: 'type', label: t.agent.list.type },
  { key: 'opened', label: t.agent.list.opened, tip: t.agent.list.openedTip },
  { key: 'replies', label: t.metrics.replies.label, num: true, tip: t.agent.list.repliesTip },
  { key: 'status', label: t.agent.list.status },
])
</script>

<template>
  <BaseCard :title="single ? t.agent.list.titleSingle : t.agent.list.title" :sub="single ? undefined : t.agent.list.sub">
    <!-- next to the title: in some languages the filters already fill their row -->
    <template #actions><SearchField v-model="filters.query" class="w-72 max-sm:w-full" :placeholder="t.agent.list.search" :label="t.agent.list.searchLabel" /></template>
    <div class="mb-3 flex flex-wrap items-center gap-3" role="group" :aria-label="t.agent.list.filters">
      <SegmentedControl v-model="filters.kind" :label="t.agent.list.kind" :options="kindOptions" />
      <select v-if="!single" v-model="period" class="field max-sm:flex-1" :aria-label="t.agent.list.period">
        <option :value="null">{{ t.agent.list.wholePeriod }}</option>
        <option v-for="p in periodOptions" :key="p.value" :value="p.value">{{ p.label }} · {{ fmtInt(p.n) }}</option>
      </select>
      <select v-model="filters.order" class="field max-sm:flex-1" :aria-label="t.agent.list.order">
        <option v-for="(label, value) in ORDERS" :key="value" :value>{{ label }}</option>
      </select>
    </div>

    <p v-if="!tickets" class="py-10 text-center text-ink-2">{{ error ? t.agent.list.unavailable(error) : t.agent.loading }}</p>
    <div v-else :class="{ busy }">
      <p class="mb-2 text-ink-2" aria-live="polite">
        <template v-if="narrowed">{{ t.agent.list.filtered(rows.length, tickets.length) }} <button type="button" class="link ml-3" @click="reset">{{ t.agent.list.reset }}</button></template>
        <template v-else>{{ t.agent.list.total(rows.length) }}</template>
      </p>
      <DataTable :caption="t.agent.list.caption" :key="list" :columns :step="30" :rows :row-key="(row) => `${row.day}-${row.ticket_id}`">
        <template #day="{ row }"><span class="whitespace-nowrap tabular-nums">{{ fmtDate(row.day) }}</span></template>
        <template #subject="{ row }"><div class="max-w-md min-w-56"><TicketLink :id="row.ticket_id" :url="row.url" :subject="row.subject" /></div></template>
        <template #type="{ row }">
          <div class="flex flex-wrap gap-1.5">
            <TagBadge :kind="row.kind" /><TagBadge v-if="row.tag" :kind="row.tag" :colleague="row.colleague_name" /><TagBadge v-if="row.reopened" kind="reopened" /><TagBadge v-if="!row.replies" kind="bot" />
          </div>
        </template>
        <template #opened="{ row }">
          <span class="whitespace-nowrap tabular-nums">{{ fmtDate(dayOf(row.created_at)) }}</span>
          <span class="block text-caption whitespace-nowrap text-ink-2">{{ age(row) }}</span>
        </template>
        <template #replies="{ row }">{{ fmtInt(row.replies) }}</template>
        <template #status="{ row }"><span class="whitespace-nowrap">{{ statusName(row.status) }}</span></template>
      </DataTable>
    </div>
  </BaseCard>
</template>
