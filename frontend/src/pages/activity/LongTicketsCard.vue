<script setup lang="ts">
/* Long-running tickets: a list of tickets, without totals per person because it is not a ranking. */
import { useLongTickets } from '@/api/queries'
import type { LongTickets } from '@/api/types'
import AgentName from '@/components/AgentName.vue'
import BaseCard from '@/components/BaseCard.vue'
import DataTable, { type Column } from '@/components/DataTable.vue'
import TicketLink from '@/components/TicketLink.vue'
import { t } from '@/i18n'
import { fmtDays, fmtInt } from '@/lib/format'
import { statusName } from '@/lib/status'
import { failed } from './logic'

const props = defineProps<{ range: { from: string; to: string }; agents?: number[] }>()
const { data, error, isPlaceholderData } = useLongTickets(() => ({ ...props.range, agents: props.agents }))

type Ticket = LongTickets['tickets'][number]
const columns: Column<Ticket>[] = [
  { key: 'days', label: t.activity.long.days, num: true, sort: (row) => row.days },
  { key: 'subject', label: 'Ticket', sort: (row) => row.subject },
  { key: 'agents', label: t.activity.long.agents, wide: true },
  { key: 'status', label: t.activity.long.status, wide: true, sort: (row) => statusName(row.status) },
]
</script>
<template>
  <BaseCard :title="t.activity.long.title" :sub="t.activity.long.sub(data?.min_days ?? 5, !!agents)" :tip="t.activity.long.tip">
    <p v-if="!data" class="py-10 text-center text-ink-2">{{ failed(error) ?? t.activity.loading }}</p>
    <div v-else :class="{ busy: isPlaceholderData }">
      <p v-if="!data.tickets.length" class="py-10 text-center text-ink-2">{{ t.activity.long.empty }}</p>
      <template v-else>
        <p class="mb-1 text-ink-2" aria-live="polite">{{ t.activity.long.tickets(data.tickets.length) }}</p>
        <div class="max-h-[26rem] overflow-y-auto">
          <DataTable class="mx-0! px-0!" :caption="t.activity.long.title" :columns :step="30" :rows="data.tickets" :row-key="(row) => row.ticket_id" :default-sort="{ key: 'days', dir: -1 }">
            <template #days="{ row }"><span class="font-semibold">{{ fmtInt(row.days) }}</span></template>
            <template #subject="{ row }">
              <div class="max-w-md sm:min-w-56">
                <TicketLink :id="row.ticket_id" :url="row.url" :subject="row.subject" />
                <!-- on a phone the other columns do not fit -->
                <p class="text-caption text-ink-2 sm:hidden">{{ row.agents.map((a) => `${a.name} (${fmtInt(a.days)})`).join(', ') }} · {{ statusName(row.status) }}</p>
              </div>
            </template>
            <template #agents="{ row }">
              <ul class="flex flex-wrap gap-x-4 gap-y-0.5">
                <li v-for="a in row.agents" :key="a.agent_id" class="whitespace-nowrap"><AgentName :id="a.agent_id" :name="a.name" /> <span class="text-caption text-ink-2">{{ fmtDays(a.days) }}</span></li>
              </ul>
            </template>
            <template #status="{ row }"><span class="whitespace-nowrap">{{ statusName(row.status) }}</span></template>
          </DataTable>
        </div>
      </template>
    </div>
  </BaseCard>
</template>
