<script setup lang="ts">
/* Choice of the agents to compare, shared by all pages. */
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import type { Agent } from '@/api/types'
import { choose } from '@/composables/useScope'
import { agentColor, pinned, selected, setSelected } from '@/composables/useSelection'
import { t } from '@/i18n'
import { fmtInt } from '@/lib/format'
import { MAX_SELECTED } from '@/lib/slots'
import AppIcon from './AppIcon.vue'
import SavedGroups from './SavedGroups.vue'
import SearchField from './SearchField.vue'

const props = defineProps<{ agents: Agent[] | undefined }>()

const search = ref('')
const shown = computed(() => {
  const q = search.value.trim().toLowerCase()
  const found = (props.agents ?? []).filter((a) => a.name.toLowerCase().includes(q) || a.email?.toLowerCase().includes(q))
  return found.sort((a, b) => Number(pinned.value.includes(b.id)) - Number(pinned.value.includes(a.id)))
})
function clear() {
  setSelected([])
  pinned.value = []
}
const full = computed(() => selected.value.length >= MAX_SELECTED)

const toggle = (id: number) =>
  selected.value.includes(id) ? setSelected(selected.value.filter((x) => x !== id)) : choose([...selected.value, id])
/** Adds the visible agents (so, filtered by the search) up to the maximum. */
const selectAll = () => choose([...new Set([...selected.value, ...shown.value.map((a) => a.id)])])
</script>

<template>
  <div class="flex flex-col gap-5">
    <div class="flex items-baseline justify-between">
      <h2 class="text-lead font-semibold">{{ t.sidebar.title }}</h2>
      <span class="text-caption text-ink-2 tabular-nums">{{ selected.length }}/{{ MAX_SELECTED }}</span>
    </div>
    <SavedGroups :agents="agents ?? []" />
    <div>
      <SearchField v-model="search" :placeholder="t.sidebar.search" :label="t.sidebar.searchLabel" />
      <div class="mt-2 flex gap-4 text-caption">
        <button v-if="search && shown.length" type="button" class="link" :disabled="full" @click="selectAll">{{ t.sidebar.selectFound }}</button>
        <button type="button" class="link" :disabled="!selected.length" @click="clear">{{ t.sidebar.clear }}</button>
      </div>
      <div class="mt-2 flex items-end justify-between gap-3 text-caption text-ink-2">
        <p aria-live="polite">{{ full ? t.sidebar.full : selected.length ? t.sidebar.addMore : t.sidebar.noneSelected }}</p>
        <!-- aligned with the numbers: the arrow is on the right -->
        <span class="pr-6" :title="t.sidebar.openTitle">{{ t.sidebar.open }}</span>
      </div>
      <ul class="-mx-2 mt-2">
        <li v-for="a in shown" :key="a.id" class="group/row flex items-center rounded-control pr-1 hover:bg-fill">
          <label class="flex min-w-0 flex-1 items-center gap-2.5 px-2 py-1.5 has-focus-visible:outline-2 has-focus-visible:outline-accent rounded-control"
            :class="{ 'cursor-not-allowed opacity-45': full && !selected.includes(a.id) }" :title="a.email ?? undefined">
            <!-- the checkbox has the agent's color: it is the legend of every chart -->
            <input type="checkbox" :checked="selected.includes(a.id)" :disabled="full && !selected.includes(a.id)"
              class="size-4 shrink-0 cursor-pointer appearance-none rounded-[5px] border border-ink-2 forced-color-adjust-none bg-surface outline-none checked:border-transparent"
              :style="selected.includes(a.id) ? { background: agentColor(a.id) } : undefined" @change="toggle(a.id)" />
            <span class="truncate" :class="{ 'font-medium': selected.includes(a.id) }">{{ a.name }}</span>
            <span class="ml-auto text-caption text-ink-2 tabular-nums" :title="t.sidebar.openTitle">{{ fmtInt(a.open_tickets) }}</span>
          </label>
          <RouterLink :to="`/agent/${a.id}`" class="icon-btn" :aria-label="t.sidebar.openPage(a.name)" :title="t.sidebar.openPageTitle"><AppIcon name="arrow" :size="14" /></RouterLink>
        </li>
      </ul>
      <p v-if="agents && !shown.length" class="mt-2 text-ink-2">{{ agents.length ? t.sidebar.noResults : t.sidebar.noAgents }}</p>
    </div>
  </div>
</template>
