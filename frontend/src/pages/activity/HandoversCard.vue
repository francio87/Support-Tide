<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useHandovers } from '@/api/queries'
import type { Handovers } from '@/api/types'
import BaseChart from '@/charts/BaseChart.vue'
import BaseCard from '@/components/BaseCard.vue'
import DataTable, { type Column } from '@/components/DataTable.vue'
import TicketLink from '@/components/TicketLink.vue'
import { patchQuery } from '@/composables/useQueryPatch'
import { agentColor } from '@/composables/useSelection'
import { t } from '@/i18n'
import { dayOf, fmtDate, fmtInt } from '@/lib/format'
import AgentName from '@/components/AgentName.vue'
import { failed } from './logic'

const props = defineProps<{ range: { from: string; to: string }; agents?: number[] }>()
const { data, error, isPending, isPlaceholderData } = useHandovers(() => props.range)
const receivers = computed(() => (data.value?.receivers ?? []).filter((r) => !props.agents || props.agents.includes(r.agent_id)))

const route = useRoute()
/** The receiver, chosen with a click: filters the list next to it. */
const receiver = computed(() => receivers.value.find((r) => String(r.agent_id) === route.query.receiver))
const toggle = (id: number) => patchQuery({ receiver: receiver.value?.agent_id === id ? undefined : String(id) })

const max = computed(() => Math.max(1, ...receivers.value.map((r) => r.total)))
/** `key`: position in the full list. The same handover can happen again on the same day (A→B, B→A, A→B). */
type Ticket = Handovers['tickets'][number] & { key: number }
const tickets = computed(() => (data.value?.tickets ?? []).map((ticket, key) => ({ ...ticket, key })).filter(({ to_id }) => (receiver.value ? to_id === receiver.value.agent_id : !props.agents || props.agents.includes(to_id))))
const long = computed(() => tickets.value.length > 4)
const columns = computed<Column<Ticket>[]>(() => [
  { key: 'day', label: t.activity.handovers.day, sort: (row) => row.day, tip: t.activity.handovers.dayTip },
  { key: 'subject', label: 'Ticket', sort: (row) => row.subject },
  { key: 'from', label: t.activity.handovers.from, sort: (row) => row.from_name },
  ...(receiver.value ? [] : [{ key: 'to', label: t.activity.handovers.to, sort: (row: Ticket) => row.to_name }]),
])
const recorded = computed(() => {
  if (!data.value) return ''
  const day = dayOf(data.value.recorded_since)
  return t.activity.handovers.recordedSince(fmtDate(day), props.range.from <= day)
})
</script>
<template>
  <BaseCard :title="t.activity.handovers.title" :sub="agents ? t.activity.handovers.subSelected : t.activity.handovers.subAll">
    <BaseChart v-if="!data || !receivers.length" :option="{}" label="" :height="120" :loading="isPending" :error="failed(error)" empty :empty-text="t.activity.handovers.empty" />
    <div v-else class="grid gap-x-8 gap-y-6 xl:grid-cols-[22rem_minmax(0,1fr)]" :class="{ busy: isPlaceholderData }">
      <ul class="-mx-2 flex flex-col gap-1">
        <li v-for="r in receivers" :key="r.agent_id" class="relative rounded-control px-2 py-2 hover:bg-page" :class="{ 'bg-fill': receiver?.agent_id === r.agent_id }">
          <div class="flex items-center justify-between gap-3">
            <AgentName :id="r.agent_id" :name="r.name" class="z-1" />
            <button type="button" class="font-semibold whitespace-nowrap tabular-nums after:absolute after:inset-0 after:rounded-control" :aria-pressed="receiver?.agent_id === r.agent_id"
              :aria-label="t.activity.handovers.showOnly(r.name, fmtInt(r.total))" @click="toggle(r.agent_id)">{{ fmtInt(r.total) }}</button>
          </div>
          <div class="my-1.5 h-2.5 rounded-[3px]" :style="{ width: `${(r.total / max) * 100}%`, background: agentColor(r.agent_id) }" />
          <p class="text-caption text-ink-2">{{ t.activity.handovers.fromNames(r.from.map((f) => `${f.name} (${fmtInt(f.n)})`).join(', ')) }}</p>
        </li>
      </ul>
      <!-- side by side, a long list takes the height of the agents' one and scrolls -->
      <div class="min-w-0" :class="{ 'xl:relative xl:min-h-80': long }">
        <div class="flex max-h-[26rem] flex-col" :class="{ 'xl:absolute xl:inset-0 xl:max-h-none': long }">
          <div class="mb-1 flex flex-wrap items-baseline justify-between gap-x-4" aria-live="polite">
            <h3 class="font-semibold">{{ receiver ? t.activity.handovers.receivedBy(receiver.name) : t.activity.handovers.all }} <span class="font-normal text-ink-2 tabular-nums">{{ fmtInt(tickets.length) }}</span></h3>
            <button v-if="receiver" type="button" class="link" @click="toggle(receiver.agent_id)">{{ t.activity.handovers.showAll }}</button>
            <span v-else class="text-caption text-ink-2">{{ t.activity.handovers.hint }}</span>
          </div>
          <div class="min-h-0 overflow-y-auto">
            <DataTable class="mx-0! px-0!" :caption="t.activity.handovers.caption" :columns :step="30" :rows="tickets" :row-key="(row) => row.key" :default-sort="{ key: 'day', dir: -1 }">
              <template #day="{ row }"><span class="whitespace-nowrap tabular-nums">{{ fmtDate(row.day) }}</span><span v-if="row.estimated" class="block text-caption text-ink-2">{{ t.activity.handovers.estimated }}</span></template>
              <template #subject="{ row }"><div class="min-w-52"><TicketLink :id="row.ticket_id" :url="row.url" :subject="row.subject" /></div></template>
              <template #from="{ row }"><span class="whitespace-nowrap">{{ row.from_name }}</span></template>
              <template #to="{ row }"><span class="whitespace-nowrap">{{ row.to_name }}</span></template>
            </DataTable>
          </div>
        </div>
      </div>
    </div>
    <p v-if="data" class="mt-4 border-t border-line pt-4 text-caption text-ink-2">{{ recorded }} {{ t.activity.handovers.note }}</p>
  </BaseCard>
</template>
