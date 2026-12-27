<script setup lang="ts">
import { computed, reactive, watch } from 'vue'
import { useWaiting } from '@/api/queries'
import type { WaitingTicket } from '@/api/types'
import AgentName from '@/components/AgentName.vue'
import BaseCard from '@/components/BaseCard.vue'
import DataTable, { type Column } from '@/components/DataTable.vue'
import PageHeader from '@/components/PageHeader.vue'
import ScopeToggle from '@/components/ScopeToggle.vue'
import SearchField from '@/components/SearchField.vue'
import SegmentedControl from '@/components/SegmentedControl.vue'
import StatTile from '@/components/StatTile.vue'
import TicketLink from '@/components/TicketLink.vue'
import { scopedAgents, unassigned } from '@/composables/useScope'
import { useScopeName } from '@/composables/useScopeName'
import { selected } from '@/composables/useSelection'
import { t } from '@/i18n'
import { fmtDateTime, fmtDays, fmtInt, fmtTime } from '@/lib/format'
import { countByDue, filterWaiting, STALE_DAYS, waitingByAgent, type DueKey, type WaitingFilters } from '@/lib/waiting'

const { data, error, isPending } = useWaiting()

const WAITS = [
  { label: t.waiting.waits.short, color: 'var(--wait-1)' },
  { label: t.waiting.waits.medium(STALE_DAYS), color: 'var(--wait-2)' },
  { label: t.waiting.waits.long(STALE_DAYS), color: 'var(--wait-3)' },
]
const DUE: Record<DueKey, string> = t.waiting.due

// Only agents and unassigned are remembered: a forgotten search or due date filter would hide customers.
const filters = reactive<Omit<WaitingFilters, 'unassigned'>>({ due: 'all', agent: null, query: '' })

const all = computed(() => data.value?.tickets ?? [])
/** Agents to choose from, whatever the due date and the search: typing in the search must not remove the chosen one. */
const available = computed(() => waitingByAgent(filterWaiting(all.value, { unassigned: unassigned.value, agent: null, due: 'all', query: '' }, scopedAgents.value)))
// the chosen agent has no more tickets or is no longer selected: back to everyone
watch(available, (list) => {
  if (filters.agent !== null && !list.some((a) => (a.agent_id ?? 'none') === filters.agent)) filters.agent = null
})

const tickets = computed(() => filterWaiting(all.value, { ...filters, unassigned: unassigned.value }, scopedAgents.value))
const due = computed(() => countByDue(tickets.value))
const longest = computed(() => Math.max(0, ...tickets.value.map((ticket) => ticket.waiting_days)))
const stale = computed(() => tickets.value.filter((ticket) => ticket.waiting_days > STALE_DAYS).length)

const who = useScopeName()
const whose = computed(() => {
  const n = tickets.value.filter((ticket) => ticket.agent_id === null).length
  const name = who.value ?? t.waiting.allAgents
  return n ? t.waiting.withUnassigned(name, n) : name
})
const narrowed = computed(() => filters.agent !== null || filters.due !== 'all' || filters.query !== '')
const reset = () => Object.assign(filters, { agent: null, due: 'all', query: '' })

const dueOptions = computed(() => [
  { value: 'all' as const, label: t.waiting.all },
  ...(Object.keys(DUE) as DueKey[])
    .filter((k) => k !== 'none' || filters.due === 'none' || all.value.some((ticket) => !ticket.due_state))
    .map((value) => ({ value, label: DUE[value] })),
])

const dueColor: Record<DueKey, string> = { overdue: 'var(--critical)', soon: 'var(--warning)', ok: 'var(--good)', none: 'var(--others)' }
const dueText = (ticket: WaitingTicket) => t.waiting.dueOne[ticket.due_state ?? 'ok']
const waitColor = (days: number) => WAITS[days <= 1 ? 0 : days <= STALE_DAYS ? 1 : 2]!.color
/** Who has waiting customers: choosing one does not remove the others, so you can move from one to the next. */
const people = computed(() => waitingByAgent(filterWaiting(all.value, { ...filters, agent: null, unassigned: unassigned.value }, scopedAgents.value)))
const sum = (values: number[]) => values.reduce((a, b) => a + b, 0)
const busiest = computed(() => Math.max(...people.value.map((p) => sum(p.buckets))))
const pick = (id: number | null) => { filters.agent = filters.agent === (id ?? 'none') ? null : id ?? 'none' }

const columns: Column<WaitingTicket>[] = [
  { key: 'waiting', label: t.waiting.list.waiting, num: true, sort: (ticket) => -Date.parse(ticket.waiting_since),
    tip: t.waiting.list.waitingTip },
  { key: 'subject', label: t.waiting.list.ticket, sort: (ticket) => ticket.subject },
  { key: 'agent', label: t.pages.agent, wide: true, sort: (ticket) => (ticket.agent_id === null ? null : ticket.agent_name) },
  { key: 'due', label: t.waiting.list.due, wide: true, sort: (ticket) => ticket.due_by && Date.parse(ticket.due_by) },
  { key: 'reminders', label: t.waiting.list.reminders, num: true, wide: true, sort: (ticket) => ticket.reminders,
    tip: t.waiting.list.remindersTip },
  { key: 'note', label: t.waiting.list.note, wide: true, sort: (ticket) => ticket.last_note && Date.parse(ticket.last_note.at),
    tip: t.waiting.list.noteTip },
]
</script>

<template>
  <PageHeader :title="t.pages.waiting" :sub="`${who ? `${who} · ` : ''}${t.waiting.sub}`">
    <p v-if="data" class="text-caption text-ink-2">
      {{ data.refreshed_at ? t.waiting.refreshed(fmtTime(data.refreshed_at)) : t.waiting.notRefreshed }}
    </p>
  </PageHeader>

  <!-- on a narrow screen it is next to the button of the agents, in App.vue -->
  <div v-if="selected.length" class="mb-6 max-[899px]:hidden"><ScopeToggle /></div>

  <div v-if="!data" class="card px-6 py-14 text-center text-ink-2">{{ isPending ? t.waiting.loading : t.waiting.unavailable(error?.message ?? '') }}</div>

  <div v-else class="flex flex-col gap-6">
    <p v-if="data.over_limit" class="rounded-card bg-fill px-5 py-3.5">{{ t.waiting.overLimit(data.over_limit) }}</p>

    <div class="stat-row">
      <StatTile :label="t.waiting.stats.stalled(STALE_DAYS)" :value="fmtInt(stale)" :alert="stale > 0" :sub="t.waiting.stats.stalledSub" />
      <StatTile :label="t.pages.waiting" :value="fmtInt(tickets.length)" :sub="narrowed ? t.waiting.stats.filtered(all.length) : whose" />
      <StatTile :label="t.waiting.stats.longest" :value="tickets.length ? fmtDays(longest) : '–'" :sub="t.waiting.stats.longestSub" />
      <StatTile :label="t.waiting.due.overdue" :value="fmtInt(due.overdue)" :sub="t.waiting.stats.soon(due.soon)" />
    </div>

    <BaseCard v-if="people.length" :title="t.waiting.people.title" :sub="t.waiting.people.sub(STALE_DAYS)">
      <ul class="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-caption text-ink-2" :aria-label="t.waiting.people.legend">
        <li v-for="w in WAITS" :key="w.label" class="flex items-center gap-1.5"><span class="swatch" :style="{ background: w.color }" />{{ w.label }}</li>
      </ul>
      <ul class="grid grid-cols-[repeat(auto-fill,minmax(13rem,1fr))] gap-2 max-sm:grid-cols-2">
        <li v-for="p in people" :key="p.agent_id ?? 'none'">
          <button type="button" class="w-full rounded-control border border-line px-3 py-2 text-left hover:bg-fill aria-pressed:border-ink aria-pressed:bg-fill" :aria-pressed="filters.agent === (p.agent_id ?? 'none')" @click="pick(p.agent_id)">
            <span class="flex items-baseline justify-between gap-2"><span class="truncate font-medium">{{ p.name }}</span><span class="font-semibold tabular-nums">{{ fmtInt(sum(p.buckets)) }}</span></span>
            <span class="mt-1.5 flex h-2 gap-0.5" aria-hidden="true"><template v-for="(n, i) in p.buckets" :key="i"><span v-if="n" class="rounded-[2px]" :style="{ width: `${(n / busiest) * 100}%`, background: WAITS[i]!.color }" /></template></span>
            <span class="mt-1 block text-caption text-ink-2">{{ t.waiting.people.stalled(p.buckets[2], STALE_DAYS) }}</span>
          </button>
        </li>
      </ul>
    </BaseCard>

    <BaseCard :title="t.waiting.list.title" :sub="t.waiting.list.sub(tickets.length)">
      <template #actions>
        <div class="flex flex-wrap items-center gap-2 max-sm:w-full" role="group" :aria-label="t.waiting.list.filters">
          <button v-if="narrowed" type="button" class="link px-2" @click="reset">{{ t.waiting.list.reset }}</button>
          <label class="flex h-9 items-center gap-2 px-1"><input v-model="unassigned" type="checkbox" class="size-4 accent-ink" />{{ t.waiting.list.includeUnassigned }}</label>
          <SegmentedControl v-model="filters.due" :label="t.waiting.list.due" :options="dueOptions" />
          <SearchField v-model="filters.query" class="w-56 max-sm:w-full" :placeholder="t.waiting.list.search" :label="t.waiting.list.searchLabel" />
        </div>
      </template>
      <!-- on a phone the ticket is the last column shown: no space on its right -->
      <DataTable class="max-sm:[&_td:nth-child(2)]:pr-0" :caption="t.waiting.list.caption" :columns :rows="tickets" :row-key="(row) => row.id" :default-sort="{ key: 'waiting', dir: -1 }"
        :empty-text="all.length ? t.waiting.list.noMatch : data.refreshed_at ? t.waiting.list.empty : t.waiting.list.notRead">
        <template #waiting="{ row }">
          <span class="inline-flex items-center gap-2 font-semibold whitespace-nowrap"><span class="swatch" :style="{ background: waitColor(row.waiting_days) }" /><span class="min-w-[11ch]">{{ fmtDays(row.waiting_days) }}</span></span>
          <span class="block text-caption whitespace-nowrap text-ink-2">{{ t.waiting.list.since(fmtDateTime(row.waiting_since)) }}</span>
        </template>
        <template #subject="{ row }">
          <div class="max-w-md max-sm:wrap-anywhere sm:min-w-56">
            <TicketLink :id="row.id" :url="row.url" :subject="row.subject" />
            <div class="flex flex-wrap gap-x-3 text-caption text-ink-2">
              <!-- on a phone the other columns do not fit: what matters goes here -->
              <span class="font-medium sm:hidden [&_.invisible]:hidden [&_a]:whitespace-normal"><AgentName v-if="row.agent_id !== null" :id="row.agent_id" :name="row.agent_name!" /><template v-else>{{ t.waiting.list.unassigned }}</template></span>
              <span v-if="row.due_by" class="flex items-baseline gap-1.5 sm:hidden"><span class="swatch rounded-full" :style="{ background: dueColor[row.due_state ?? 'none'] }" />{{ dueText(row) }} {{ fmtDateTime(row.due_by) }}</span>
              <span v-if="row.reminders" class="sm:hidden">{{ t.waiting.list.remindersCount(row.reminders) }}</span>
              <span v-if="row.last_note" class="sm:hidden">{{ t.waiting.list.noteBy(row.last_note.agent_name, fmtDateTime(row.last_note.at)) }}</span>
              <span v-if="row.priority >= 3">{{ t.waiting.list.priority((t.priorities as Record<number, string>)[row.priority] ?? '?') }}</span>
              <span v-if="row.never_answered">{{ t.waiting.list.neverAnswered }}</span>
              <span v-if="row.uncertain" class="cursor-help underline decoration-dotted underline-offset-3" tabindex="0"
                :data-tip="t.waiting.list.uncheckedTip">{{ t.waiting.list.unchecked }}</span>
            </div>
          </div>
        </template>
        <template #agent="{ row }">
          <AgentName v-if="row.agent_id !== null" :id="row.agent_id" :name="row.agent_name!" class="whitespace-nowrap" />
          <span v-else class="whitespace-nowrap text-ink-2">{{ t.waiting.list.unassigned }}</span>
        </template>
        <template #due="{ row }">
          <template v-if="row.due_by">
            <span class="flex items-center gap-2 whitespace-nowrap"><span class="swatch rounded-full" :style="{ background: dueColor[row.due_state ?? 'none'] }" />{{ dueText(row) }}</span>
            <span class="block pl-4.5 text-caption whitespace-nowrap text-ink-2">{{ fmtDateTime(row.due_by) }}</span>
          </template>
          <span v-else class="text-ink-2">–</span>
        </template>
        <template #reminders="{ row }"><span :class="row.reminders ? 'font-semibold' : 'text-ink-2'">{{ fmtInt(row.reminders) }}</span></template>
        <template #note="{ row }">
          <template v-if="row.last_note"><span class="whitespace-nowrap">{{ row.last_note.agent_name }}</span><span class="block text-caption whitespace-nowrap text-ink-2">{{ fmtDateTime(row.last_note.at) }}</span></template>
          <span v-else class="text-ink-2">–</span>
        </template>
      </DataTable>
      <p class="mt-4 border-t border-line pt-4 text-caption text-ink-2">
        {{ t.waiting.list.answered(data.answered_open) }}
      </p>
    </BaseCard>
  </div>
</template>
