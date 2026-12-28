<script setup lang="ts">
/* Choice of the agents to compare, shared by all pages. */
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import type { Agent, Group } from '@/api/types'
import { choose } from '@/composables/useScope'
import { agentColor, pinned, selected, setSelected } from '@/composables/useSelection'
import { t } from '@/i18n'
import { fmtInt } from '@/lib/format'
import { findAgents, inList } from '@/lib/groups'
import { MAX_SELECTED } from '@/lib/slots'
import AppIcon from './AppIcon.vue'
import SavedGroups from './SavedGroups.vue'
import SearchField from './SearchField.vue'

const props = defineProps<{ agents: Agent[] | undefined }>()

/* While a group is being edited the list shows and changes its agents. The selection stays as it is, and comes back at the end. */
const editing = ref<Group | 'new' | null>(null)
const group = computed(() => (editing.value === 'new' ? null : editing.value))
const ticked = ref<number[]>([])
const chosen = computed(() => (group.value ? inList(ticked.value, props.agents ?? []) : selected.value))
function cancel(e: KeyboardEvent) {
  if (!editing.value) return
  e.preventDefault() // or on narrow screens the whole panel would close
  editing.value = null
}

const search = ref('')
watch(group, () => { search.value = '' })
const shown = computed(() => findAgents(props.agents ?? [], search.value, group.value?.ids ?? pinned.value))
function clear() {
  setSelected([])
  pinned.value = []
}
const full = computed(() => chosen.value.length >= MAX_SELECTED)

function toggle(id: number) {
  const on = !chosen.value.includes(id)
  const ids = on ? [...chosen.value, id] : chosen.value.filter((x) => x !== id)
  if (group.value) ticked.value = ids
  else if (on) choose(ids)
  else setSelected(ids)
}
/** Adds the visible agents (so, filtered by the search) up to the maximum. */
const selectAll = () => choose([...new Set([...selected.value, ...shown.value.map((a) => a.id)])])
</script>

<template>
  <div class="flex flex-col gap-5" @keydown.esc="cancel">
    <div class="flex items-baseline justify-between">
      <h2 class="text-lead font-semibold">{{ t.sidebar.title }}</h2>
      <span class="text-caption text-ink-2 tabular-nums">{{ chosen.length }}/{{ MAX_SELECTED }}</span>
    </div>
    <SavedGroups v-model:editing="editing" v-model:ticked="ticked" :agents="agents ?? []" />
    <div>
      <SearchField v-model="search" :placeholder="t.sidebar.search" :label="t.sidebar.searchLabel" />
      <div v-if="!group" class="mt-2 flex gap-4 text-caption">
        <button v-if="search && shown.length" type="button" class="link" :disabled="full" @click="selectAll">{{ t.sidebar.selectFound }}</button>
        <button type="button" class="link" :disabled="!selected.length" @click="clear">{{ t.sidebar.clear }}</button>
      </div>
      <div class="mt-2 flex items-end justify-between gap-3 text-caption text-ink-2">
        <p aria-live="polite">{{ full ? t.sidebar.full : group ? (chosen.length ? t.sidebar.groups.tick : t.sidebar.groups.chooseOne) : chosen.length ? t.sidebar.addMore : t.sidebar.noneSelected }}</p>
        <!-- aligned with the numbers: the arrow is on the right -->
        <span class="pr-6" :title="t.sidebar.openTitle">{{ t.sidebar.open }}</span>
      </div>
      <ul class="-mx-2 mt-2">
        <li v-for="a in shown" :key="a.id" class="group/row flex items-center rounded-control pr-1 hover:bg-fill">
          <label class="flex min-w-0 flex-1 items-center gap-2.5 px-2 py-1.5 has-focus-visible:outline-2 has-focus-visible:outline-accent rounded-control"
            :class="{ 'cursor-not-allowed opacity-45': full && !chosen.includes(a.id) }" :title="a.email ?? undefined">
            <!-- of a group: without the colors of the charts, which are of the agents selected. The margin keeps it out from under the form -->
            <input v-if="group" type="checkbox" :checked="chosen.includes(a.id)" :disabled="full && !chosen.includes(a.id)" class="size-4 shrink-0 scroll-mt-36 cursor-pointer accent-ink outline-none" @change="toggle(a.id)" />
            <!-- the checkbox has the agent's color: it is the legend of every chart -->
            <input v-else type="checkbox" :checked="selected.includes(a.id)" :disabled="full && !selected.includes(a.id)"
              class="size-4 shrink-0 cursor-pointer appearance-none rounded-[5px] border border-ink-2 forced-color-adjust-none bg-surface outline-none checked:border-transparent"
              :style="selected.includes(a.id) ? { background: agentColor(a.id) } : undefined" @change="toggle(a.id)" />
            <span class="truncate" :class="{ 'font-medium': chosen.includes(a.id) }">{{ a.name }}</span>
            <span class="ml-auto text-caption text-ink-2 tabular-nums" :title="t.sidebar.openTitle">{{ fmtInt(a.open_tickets) }}</span>
          </label>
          <RouterLink :to="`/agent/${a.id}`" class="icon-btn" :aria-label="t.sidebar.openPage(a.name)" :title="t.sidebar.openPageTitle"><AppIcon name="arrow" :size="14" /></RouterLink>
        </li>
      </ul>
      <p v-if="agents && !shown.length" class="mt-2 text-ink-2">{{ agents.length ? t.sidebar.noResults : t.sidebar.noAgents }}</p>
    </div>
  </div>
</template>
