<script setup lang="ts">
import type { Handovers } from '@/api/types'
import AgentName from '@/components/AgentName.vue'
import InfoTip from '@/components/InfoTip.vue'
import TicketLink from '@/components/TicketLink.vue'
import { t } from '@/i18n'
import { fmtDate, fmtInt } from '@/lib/format'
import { computed } from 'vue'
const props = defineProps<{
  title: string
  tip: string
  /** why the data is missing: in place of a zero that would look real */
  missing?: string
  rows: { agent_id: number; name: string; n: number; tickets?: Handovers['tickets'] }[]
}>()
const tickets = computed(() => props.rows.flatMap((r) => r.tickets ?? []))
</script>
<template>
  <section>
    <h3 class="flex items-center gap-2 text-ink-2">{{ title }}<InfoTip :text="tip" /></h3>
    <p class="mt-1 text-figure font-semibold">{{ missing ? '–' : fmtInt(rows.reduce((sum, r) => sum + r.n, 0)) }}</p>
    <ul v-if="rows.length" class="mt-2">
      <li v-for="r in rows" :key="r.agent_id" class="flex items-center justify-between gap-3 py-1">
        <AgentName :id="r.agent_id" :name="r.name" class="min-w-0" /><span class="font-semibold tabular-nums">{{ fmtInt(r.n) }}</span>
      </li>
    </ul>
    <p v-else class="mt-2 text-ink-2">{{ missing ?? t.agent.noneInPeriod }}</p>
    <details v-if="tickets.length" class="mt-2">
      <summary class="link text-ink-2">{{ t.agent.handovers.which }}</summary>
      <ul class="mt-2 flex flex-col gap-2">
        <!-- the same handover can happen twice on the same day -->
        <li v-for="(ticket, i) in tickets" :key="i">
          <TicketLink :id="ticket.ticket_id" :url="ticket.url" :subject="ticket.subject" />
          <span class="block text-caption text-ink-2">{{ t.agent.handovers.to(fmtDate(ticket.day), ticket.to_name) }}</span>
        </li>
      </ul>
    </details>
  </section>
</template>
