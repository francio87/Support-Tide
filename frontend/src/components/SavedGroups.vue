<script setup lang="ts">
/* Saved groups: one click selects their agents. Stored in the local database, never on Freshdesk. */
import { computed, nextTick, ref, watch } from 'vue'
import { useDeleteGroup, useGroups, useSaveGroup } from '@/api/queries'
import { errors } from '@/api/queryClient'
import type { Agent, Group } from '@/api/types'
import { choose } from '@/composables/useScope'
import { pinned, selected, setSelected } from '@/composables/useSelection'
import { isAdmin } from '@/composables/useSession'
import { t } from '@/i18n'
import { locale } from '@/i18n/language'
import { inList } from '@/lib/groups'
import { MAX_SELECTED } from '@/lib/slots'
import AppIcon from './AppIcon.vue'

const props = defineProps<{ agents: Agent[] }>()
/** null = closed, "new" = save the selection, a group = edit it, as it was on opening: the list can refresh meanwhile */
const editing = defineModel<Group | 'new' | null>('editing', { required: true })
/** The agents of the group being edited: they are ticked in the list of the sidebar, in place of the selection. */
const ticked = defineModel<number[]>('ticked', { required: true })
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
const rows = computed(() => (groups.value ?? [])
  .map((g) => {
    const ids = inList(g.ids, props.agents).slice(0, MAX_SELECTED)
    return {
      group: g, ids,
      members: ids.map((id) => names.value.get(id) ?? `Agent ${id}`).join(', ') || t.sidebar.groups.noAgents,
      // stays highlighted even with other agents added for comparison
      active: ids.length > 0 && ids.every((id) => selected.value.includes(id)),
      exact: ids.length === selected.value.length && ids.every((id) => selected.value.includes(id)),
    }
  })
  .sort((a, b) => a.group.name.localeCompare(b.group.name, locale, { sensitivity: 'base' })))

const name = ref('')
const group = computed(() => (editing.value === 'new' ? null : editing.value))
/** Only agents one can see: those no longer in the list leave the group, and the form says so. */
const chosen = computed(() => inList(ticked.value, props.agents))
const missing = computed(() => (group.value ? group.value.ids.length - inList(group.value.ids, props.agents).length : 0))
const input = ref<HTMLInputElement>()
let opener: HTMLElement
async function open(target: Group | 'new', e: MouseEvent) {
  opener = e.currentTarget as HTMLElement
  save.reset()
  remove.reset()
  editing.value = target
  name.value = target === 'new' ? '' : target.name
  ticked.value = target === 'new' ? [] : target.ids
  await nextTick()
  input.value?.focus()
  input.value?.select()
}
const close = () => { editing.value = null }
watch(editing, async (now) => {
  if (now) return
  save.reset()
  delete errors.write
  await nextTick()
  opener.focus() // or keyboard users would start again from the top
})
function submit() {
  const text = name.value.trim()
  const target = editing.value
  if (!text || !target || save.isPending.value) return // the button is not `disabled` while saving: after an error the focus would be lost
  if (target !== 'new') {
    // only what has changed: another administrator may be changing the rest
    const newName = text === target.name ? undefined : text
    const ids = chosen.value.length === target.ids.length && chosen.value.every((id) => target.ids.includes(id)) ? undefined : chosen.value
    if (newName || ids) save.mutate({ id: target.id, name: newName, ids }, { onSuccess: close })
    else close()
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
  <!-- while editing it stays in sight: the agents to tick are below, and may be many -->
  <section :aria-label="t.sidebar.groups.title" :class="{ 'sticky -top-5 z-10 -mx-2 rounded-control border border-line bg-surface p-2': group }">
    <div class="mb-1.5 flex items-baseline justify-between">
      <h3 class="text-caption font-medium text-ink-2">{{ group ? t.sidebar.groups.editTitle : t.sidebar.groups.title }}</h3>
      <button v-if="isAdmin && !group" type="button" class="link text-caption" :disabled="!selected.length"
        :title="selected.length ? t.sidebar.groups.saveTitle : t.sidebar.groups.selectFirst" @click="open('new', $event)">{{ t.sidebar.groups.saveSelection }}</button>
    </div>
    <form v-if="editing" class="flex flex-col gap-2" :class="{ 'mb-2': !group }" @submit.prevent="submit">
      <input ref="input" v-model="name" class="field w-full" maxlength="40" required :placeholder="t.sidebar.groups.name"
        :aria-label="editing === 'new' ? t.sidebar.groups.newName : t.sidebar.groups.name" />
      <p v-if="missing" class="text-caption">{{ t.sidebar.groups.missing(missing) }}</p>
      <div class="flex gap-2">
        <button class="btn btn-primary" :disabled="!!group && !chosen.length">{{ t.sidebar.groups.save }}</button>
        <button type="button" class="btn" @click="close">{{ t.sidebar.groups.cancel }}</button>
      </div>
    </form>
    <!-- here too: on narrow screens the banner stays behind the panel -->
    <p v-if="save.error.value ?? remove.error.value" class="mb-2 text-caption text-danger-ink" role="alert">{{ (save.error.value ?? remove.error.value)?.message }}</p>
    <!-- hidden while editing one, next to the agents to tick, but still there: the focus goes back to its pencil -->
    <ul v-if="rows.length" v-show="!group" class="-mx-2">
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
