<script setup lang="ts">
/* Saved groups: one click selects their agents. Stored in the local database, never on Freshdesk. */
import { computed, nextTick, ref } from 'vue'
import { useDeleteGroup, useGroups, useSaveGroup } from '@/api/queries'
import { errors } from '@/api/queryClient'
import type { Agent, Group } from '@/api/types'
import { choose } from '@/composables/useScope'
import { pinned, selected, setSelected } from '@/composables/useSelection'
import { isAdmin } from '@/composables/useSession'
import { t } from '@/i18n'
import { locale } from '@/i18n/language'
import { findAgents } from '@/lib/groups'
import { MAX_SELECTED } from '@/lib/slots'
import AppIcon from './AppIcon.vue'
import SearchField from './SearchField.vue'

const props = defineProps<{ agents: Agent[] }>()
const { data: groups } = useGroups()
const save = useSaveGroup()
const remove = useDeleteGroup()

/** One click chooses the group, another goes back to the overview; with other agents added it goes back to the group alone. */
function pick(ids: number[], exact: boolean) {
  if (exact) setSelected([])
  else choose(ids)
  pinned.value = selected.value
}
/** Together with those already chosen, to compare two groups. */
const withSelected = (ids: number[]) => [...new Set([...selected.value, ...ids])]
function add(ids: number[], e: MouseEvent) {
  // the "+" disappears once used: the focus moves to the group, or keyboard users would start again from the top
  (e.currentTarget as HTMLElement).closest('li')?.querySelector('button')?.focus()
  pick(withSelected(ids), false)
}

const names = computed(() => new Map(props.agents.map((a) => [a.id, a.name])))
/** Once the list is loaded, ignore agents that are no longer in it, such as those now marked as bots. */
const known = (ids: number[]) => ids.filter((id) => !names.value.size || names.value.has(id))
const rows = computed(() => (groups.value ?? [])
  .map((g) => {
    const ids = known(g.ids).slice(0, MAX_SELECTED)
    return {
      group: g, ids,
      members: ids.map((id) => names.value.get(id) ?? `Agent ${id}`).join(', ') || t.sidebar.groups.noAgents,
      // stays highlighted even with other agents added for comparison
      active: ids.length > 0 && ids.every((id) => selected.value.includes(id)),
      exact: ids.length === selected.value.length && ids.every((id) => selected.value.includes(id)),
    }
  })
  .sort((a, b) => a.group.name.localeCompare(b.group.name, locale, { sensitivity: 'base' })))

/** null = closed, "new" = save the selection, a group = edit it, as it was on opening: the list can refresh meanwhile */
const editing = ref<Group | 'new' | null>(null)
const name = ref('')
const ticked = ref<number[]>([])
const search = ref('')
/** Only agents one can see: those no longer in the list leave the group, and the form says so. */
const chosen = computed(() => known(ticked.value))
const original = computed(() => (editing.value && editing.value !== 'new' ? editing.value.ids : []))
const missing = computed(() => original.value.length - known(original.value).length)
const full = computed(() => chosen.value.length >= MAX_SELECTED)
const shown = computed(() => findAgents(props.agents, search.value, original.value))
const input = ref<HTMLInputElement>()
let opener: HTMLElement
async function open(target: Group | 'new', e: MouseEvent) {
  opener = e.currentTarget as HTMLElement
  save.reset()
  remove.reset()
  editing.value = target
  name.value = target === 'new' ? '' : target.name
  ticked.value = [...original.value]
  search.value = ''
  await nextTick()
  input.value?.focus()
  input.value?.select()
}
async function close() {
  save.reset()
  delete errors.write
  editing.value = null
  await nextTick()
  opener.focus() // or keyboard users would start again from the top
}
function submit() {
  const text = name.value.trim()
  const target = editing.value
  if (!text || !target || save.isPending.value) return // the button is not `disabled` while saving: after an error the focus would be lost
  if (target !== 'new') {
    // only what has changed: another administrator may be changing the rest
    const newName = text === target.name ? undefined : text
    const ids = chosen.value.length === target.ids.length && chosen.value.every((id) => target.ids.includes(id)) ? undefined : chosen.value
    if (newName || ids) save.mutate({ id: target.id, name: newName, ids }, { onSuccess: close })
    else void close()
  } else {
    if (!selected.value.length) return
    const same = groups.value?.find((g) => g.name.toLowerCase() === text.toLowerCase())
    if (same && !confirm(t.sidebar.groups.confirmExisting(same.name))) return
    save.mutate(same ? { id: same.id, ids: selected.value } : { name: text, ids: selected.value }, { onSuccess: close })
  }
}
function destroy(g: Group) {
  if (confirm(t.sidebar.groups.confirmDelete(g.name))) remove.mutate(g.id)
}
</script>

<template>
  <section :aria-label="t.sidebar.groups.title">
    <div class="mb-1.5 flex items-baseline justify-between">
      <h3 class="text-caption font-medium text-ink-2">{{ t.sidebar.groups.title }}</h3>
      <button v-if="isAdmin" type="button" class="link text-caption" :disabled="!selected.length"
        :title="selected.length ? t.sidebar.groups.saveTitle : t.sidebar.groups.selectFirst" @click="open('new', $event)">{{ t.sidebar.groups.saveSelection }}</button>
    </div>
    <form v-if="editing" class="mb-2 flex flex-col gap-2" @submit.prevent="submit" @keydown.esc.stop.prevent="close">
      <input ref="input" v-model="name" class="field w-full" maxlength="40" required :placeholder="t.sidebar.groups.name"
        :aria-label="editing === 'new' ? t.sidebar.groups.newName : t.sidebar.groups.name" />
      <!-- until the agents have loaded only the name can be changed -->
      <template v-if="editing !== 'new' && agents.length">
        <!-- a search only when the agents are more than a group can hold. Enter there must not save -->
        <SearchField v-if="agents.length > MAX_SELECTED" v-model="search" :placeholder="t.sidebar.search" :label="t.sidebar.searchLabel" @keydown.enter.prevent />
        <!-- checkboxes without the colors of the charts: these are not the agents selected -->
        <div role="group" :aria-label="t.sidebar.title" class="max-h-56 overflow-y-auto rounded-control border border-line p-1">
          <label v-for="a in shown" :key="a.id" :title="a.email ?? undefined"
            class="flex items-center gap-2.5 rounded-control px-2 py-1.5 hover:bg-fill has-checked:font-medium has-disabled:cursor-not-allowed has-disabled:opacity-45">
            <input v-model="ticked" type="checkbox" :value="a.id" :disabled="full && !chosen.includes(a.id)" class="size-4 shrink-0 accent-ink" /><span class="truncate">{{ a.name }}</span></label>
          <p v-if="!shown.length" class="px-2 py-1.5 text-ink-2">{{ t.sidebar.noResults }}</p>
        </div>
        <div class="flex justify-between gap-3 text-caption text-ink-2">
          <p aria-live="polite">{{ full ? t.sidebar.full : chosen.length ? t.sidebar.addMore : t.sidebar.groups.chooseOne }}</p>
          <span class="tabular-nums">{{ chosen.length }}/{{ MAX_SELECTED }}</span>
        </div>
        <p v-if="missing" class="text-caption">{{ t.sidebar.groups.missing(missing) }}</p>
      </template>
      <div class="flex gap-2">
        <button class="btn btn-primary" :disabled="editing !== 'new' && !chosen.length">{{ t.sidebar.groups.save }}</button>
        <button type="button" class="btn" @click="close">{{ t.sidebar.groups.cancel }}</button>
      </div>
    </form>
    <!-- here too: on narrow screens the banner stays behind the panel -->
    <p v-if="save.error.value ?? remove.error.value" class="mb-2 text-caption text-danger-ink" role="alert">{{ (save.error.value ?? remove.error.value)?.message }}</p>
    <ul v-if="rows.length" class="-mx-2">
      <li v-for="{ group: g, ids, members, active, exact } in rows" :key="g.id" class="group/row flex items-center rounded-control pr-1 hover:bg-fill" :class="{ 'bg-fill': active }">
        <button type="button" class="flex min-w-0 flex-1 items-baseline gap-2 rounded-control px-2 py-1.5 text-left" :aria-pressed="active" :title="members" @click="pick(ids, exact)">
          <span class="truncate" :class="{ 'font-semibold': active }">{{ g.name }}</span>
          <span class="text-caption text-ink-2 tabular-nums">{{ ids.length }}</span>
        </button>
        <!-- visible on hover, with the keyboard, or always on touch screens -->
        <span v-if="isAdmin" class="flex opacity-0 group-focus-within/row:opacity-100 group-hover/row:opacity-100 pointer-coarse:opacity-100">
          <button type="button" class="icon-btn" :aria-label="t.sidebar.groups.editGroup(g.name)" :title="t.sidebar.groups.edit" @click="open(g, $event)"><AppIcon name="edit" :size="14" /></button>
          <button type="button" class="icon-btn" :aria-label="t.sidebar.groups.deleteGroup(g.name)" :title="t.sidebar.groups.delete" @click="destroy(g)"><AppIcon name="trash" :size="14" /></button>
        </span>
        <button v-if="selected.length && !active && ids.length" type="button" class="icon-btn" :disabled="withSelected(ids).length > MAX_SELECTED" :aria-label="t.sidebar.groups.addGroup(g.name)"
          :title="withSelected(ids).length > MAX_SELECTED ? t.sidebar.groups.tooMany(MAX_SELECTED) : t.sidebar.groups.addTitle" @click="add(ids, $event)"><AppIcon name="plus" :size="14" /></button>
      </li>
    </ul>
    <p v-else-if="groups" class="text-caption text-ink-2">{{ isAdmin ? t.sidebar.groups.help : t.sidebar.groups.helpReadOnly }}</p>
  </section>
</template>
