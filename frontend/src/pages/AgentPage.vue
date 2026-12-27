<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useAgents } from '@/api/queries'
import AppIcon from '@/components/AppIcon.vue'
import PageHeader from '@/components/PageHeader.vue'
import PeriodPicker from '@/components/PeriodPicker.vue'
import { agentColor, selected } from '@/composables/useSelection'
import { t } from '@/i18n'
import AgentDetail from './agent/AgentDetail.vue'

const route = useRoute()
const id = computed(() => Number(route.params.id))
const { data: agents, error } = useAgents()
const agent = computed(() => agents.value?.find((a) => a.id === id.value))
</script>

<template>
  <template v-if="agent">
    <!-- like PageHeader, with the agent's color next to the name -->
    <RouterLink :to="{ path: '/activity', query: route.query }" class="link mb-2 flex w-fit items-center gap-1 text-ink-2"><AppIcon name="left" :size="14" />{{ t.pages.activity }}</RouterLink>
    <header class="mb-5">
      <h1 class="flex items-center gap-3 text-title font-semibold"><span v-if="selected.includes(id)" class="swatch size-4 rounded" :style="{ background: agentColor(id) }" /><span class="min-w-0 wrap-anywhere">{{ agent.name }}</span></h1>
      <p class="mt-1 text-ink-2">{{ t.agent.page.sub }}</p>
    </header>
    <div class="mb-6"><PeriodPicker /></div>
    <!-- the key avoids showing the previous agent's data while loading -->
    <AgentDetail :id :key="id" :name="agent.name" :open="agent.open_tickets" />
  </template>
  <template v-else>
    <PageHeader :title="t.pages.agent" />
    <div class="card px-6 py-14 text-center">
      <template v-if="agents">
        <p class="text-lead font-semibold">{{ t.agent.page.notFound }}</p>
        <p class="mt-1 text-ink-2">{{ t.agent.page.notFoundHelp(id) }}</p>
        <RouterLink to="/activity" class="btn btn-primary mt-5">{{ t.agent.page.goToActivity }}</RouterLink>
      </template>
      <p v-else class="text-ink-2">{{ error ? t.agent.page.unavailable(error.message) : t.agent.loading }}</p>
    </div>
  </template>
</template>
