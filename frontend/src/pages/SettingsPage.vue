<script setup lang="ts">
/* The entries of the .env, which can be changed without a restart. What is saved here is in the local database and takes precedence over the .env. */
import { computed, ref, watch } from 'vue'
import { useRefreshAgents, useSaveSettings, useSettings, useStatus } from '@/api/queries'
import type { HolidayList, SettingChanges, SettingName, Weekday } from '@/api/types'
import AppIcon from '@/components/AppIcon.vue'
import BaseCard from '@/components/BaseCard.vue'
import PageHeader from '@/components/PageHeader.vue'
import { isAdmin } from '@/composables/useSession'
import { t } from '@/i18n'
import { locale } from '@/i18n/language'

const { cards, fields } = t.settings
interface Field { name: SettingName; input?: Record<string, unknown> }
/* The patterns are those of the server (ConnectionIn in main.py). Freshdesk does not document the format of its keys, and their length varies:
   only what can never be right is refused here, the rest is tried with Freshdesk. */
const CARDS: { id: keyof typeof cards; fields: Field[] }[] = [
  { id: 'freshdesk', fields: [
    { name: 'FRESHDESK_DOMAIN', input: { required: true, pattern: '(https?://)?[A-Za-z0-9\\-]{1,63}(\\.freshdesk\\.com/?)?',
      title: fields.FRESHDESK_DOMAIN.title, placeholder: fields.FRESHDESK_DOMAIN.placeholder } },
    { name: 'FRESHDESK_API_KEY',
      input: { type: 'password', autocomplete: 'new-password', pattern: '\\s*[!-~]+\\s*', maxlength: 200, title: fields.FRESHDESK_API_KEY.title } },
    { name: 'TICKET_BASE_URL', input: { pattern: 'https?://[^\\s\\/?#]+(/[^\\s?#]*)?', maxlength: 200, title: fields.TICKET_BASE_URL.title } },
  ] },
  { id: 'agents', fields: [
    { name: 'BOT_AGENT_IDS' },
    { name: 'AGENT_SEARCH_TERMS', input: { maxlength: 500 } },
  ] },
  { id: 'sync', fields: [
    { name: 'SYNC_SECONDS', input: { type: 'number', required: true, min: 30, max: 3600 } },
    { name: 'MAX_REQUESTS_PER_MINUTE', input: { type: 'number', required: true, min: 1, max: 1000 } },
    { name: 'QUOTA_RESERVE_PERCENT', input: { type: 'number', required: true, min: 40, max: 90 } },
    { name: 'QUOTA_RESERVE_OFF_HOURS', input: { type: 'number', required: true, min: 10, max: 90 } },
    { name: 'WORK_HOURS' },
  ] },
  { id: 'app', fields: [
    { name: 'TIMEZONE', input: { required: true, list: 'timezones' } },
    { name: 'WORKDAYS' },
    { name: 'HOLIDAYS' },
    { name: 'LOG_LEVEL' },
  ] },
]
const LEVELS = ['DEBUG', 'INFO', 'WARNING']
const TIMEZONES = Intl.supportedValuesOf('timeZone')
/** Several controls in one entry: they need a group with a name, not a label. */
const GROUPS: SettingName[] = ['BOT_AGENT_IDS', 'WORKDAYS', 'WORK_HOURS']

const { data, error, isPending } = useSettings(() => isAdmin.value)
const { data: status } = useStatus(() => 3000) // the first sync, or an error, must appear right away
const save = useSaveSettings()
const refresh = useRefreshAgents()
const check = useRefreshAgents()

/** Only the changes to save: if the data is refreshed, what is being typed stays. */
const edits = ref<SettingChanges>({})
const dirty = computed(() => Object.keys(edits.value).length > 0)
/** Of the API key we only know whether it is there: the field starts empty. */
const current = (name: SettingName) => (name === 'FRESHDESK_API_KEY' ? '' : data.value!.values[name])
const shown = (name: SettingName) => edits.value[name] ?? current(name)
function edit(name: SettingName, value: string | number[] | string[]) {
  if (String(value) === String(current(name))) delete edits.value[name]
  else edits.value[name] = value
}
function onInput(name: SettingName, e: Event) {
  edit(name, (e.target as HTMLInputElement | HTMLSelectElement).value)
  if (CONNECTION.includes(name)) check.reset() // it was about another key
}

// on a new installation the time zone is that of the browser: once there are tickets it can no longer change
const browserZone = Intl.DateTimeFormat().resolvedOptions().timeZone
watch(() => data.value?.suggest_timezone, (suggest) => {
  if (suggest && !edits.value.TIMEZONE && TIMEZONES.includes(browserZone)) edit('TIMEZONE', browserZone)
}, { immediate: true })

/** Monday to Sunday: 1 January 2024 was a Monday. */
const WEEKDAYS = (['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'] as Weekday[])
  .map((id, i) => ({ id, name: new Date(2024, 0, 1 + i).toLocaleDateString(locale, { weekday: 'short' }) }))
const dayNames = (days: Weekday[]) => WEEKDAYS.filter((d) => days.includes(d.id)).map((d) => d.name).join(', ')
const workdays = computed({
  get: () => shown('WORKDAYS') as Weekday[],
  set: (days) => edit('WORKDAYS', WEEKDAYS.map((d) => d.id).filter((id) => days.includes(id))), // in order, or ticking a day again would look like a change
})
/* One entry, two controls: "7-20". */
const hour = (h: number | string) => `${String(h).padStart(2, '0')}:00`
const hours = computed(() => String(shown('WORK_HOURS')).split('-').map(Number) as [number, number])
const editHour = (i: number, e: Event) => edit('WORK_HOURS', hours.value.with(i, Number((e.target as HTMLSelectElement).value)).join('-'))

const agentsError = computed(() => (check.data.value ? check.data.value.error : status.value?.agents_error))

const bots = computed({ get: () => shown('BOT_AGENT_IDS') as number[], set: (ids) => edit('BOT_AGENT_IDS', ids) })
/** Those of the database and those just found by "Check". */
const agents = computed(() => [...new Map([...(data.value?.agents ?? []), ...(check.data.value?.agents ?? [])].map((a) => [a.id, a])).values()]
  .sort((a, b) => a.name.localeCompare(b.name)))
const names = (ids: number[]) => ids.map((id) => agents.value.find((a) => a.id === id)?.name ?? `Agent ${id}`).join(', ') || t.settings.noAgents

/** Only if already set: on a new installation the empty domain would stop the other entries from being saved. */
const isRequired = (f: Field) => Boolean(f.input?.required && current(f.name))
const isLocked = (name: SettingName) => data.value!.locked.includes(name)
function defaultText(name: SettingName): string {
  const value = data.value!.defaults[name]
  if (name === 'FRESHDESK_API_KEY') return value ? t.settings.fallbackKey : t.settings.fallbackNoKey
  if (name === 'HOLIDAYS') return t.settings.holidayLists[value as HolidayList]
  if (name === 'WORKDAYS') return dayNames(value as Weekday[])
  if (name === 'WORK_HOURS') return String(value).split('-').map(hour).join('–')
  return Array.isArray(value) ? names(value as number[]) : String(value) || t.settings.fallbackEmpty
}

const CONNECTION: SettingName[] = ['FRESHDESK_DOMAIN', 'FRESHDESK_API_KEY']
const isNew = (names: SettingName[]) => names.some((n) => n in edits.value)
const canCheck = computed(() => Boolean(shown('FRESHDESK_DOMAIN') && (shown('FRESHDESK_API_KEY') || data.value!.values.FRESHDESK_API_KEY)))
const checkTip = computed(() => {
  if (check.isPending.value) return t.settings.refreshing
  if (check.isError.value) return check.error.value!.message
  if (!check.data.value) return t.settings.checkHint
  return t.settings.keyWorks(check.data.value.agents.length) + (isNew(CONNECTION) ? ` ${t.settings.notSaved}` : '')
})
/** Tries what is in the fields, without saving it: the agents found can already be ticked. */
function checkKey() {
  if (check.isPending.value) return // not `disabled`: the button would lose the focus and the tooltip
  if (!CONNECTION.every((n) => (document.getElementById(n) as HTMLInputElement).reportValidity())) return
  const used = [...CONNECTION, 'AGENT_SEARCH_TERMS' as const]
  check.mutate(Object.fromEntries(used.filter((n) => n in edits.value).map((n) => [n, edits.value[n]])))
}

function submit() {
  if (check.isError.value) check.reset() // its message would be about the previous attempt
  const connected = isNew(CONNECTION)
  save.mutate(edits.value, { onSuccess: ({ values }) => {
    edits.value = {}
    // the agents at once in every page: the first sync can take minutes
    if (connected && values.FRESHDESK_DOMAIN && values.FRESHDESK_API_KEY) refresh.mutate({})
  } })
}
function discard() {
  edits.value = {}
  check.reset()
}
const restore = (name: SettingName) => save.mutate({ [name]: null }, { onSuccess: () => { delete edits.value[name] } })
</script>

<template>
  <PageHeader :title="t.pages.settings" :sub="t.settings.sub" />

  <p v-if="!isAdmin" class="card px-6 py-14 text-center text-ink-2">{{ t.settings.adminOnly }}</p>
  <div v-else-if="!data" class="card px-6 py-14 text-center text-ink-2">{{ isPending ? t.settings.loading : t.settings.unavailable(error?.message ?? '') }}</div>
  <form v-else class="flex max-w-5xl flex-col gap-6" @submit.prevent="submit">
    <p v-if="status?.backfill?.running" class="rounded-card bg-fill px-5 py-3.5">{{ t.settings.importRunning }}</p>

    <BaseCard v-for="card in CARDS" :key="card.id" :title="cards[card.id]">
      <div class="grid gap-x-8 gap-y-6 md:grid-cols-2">
        <div v-for="f in card.fields" :key="f.name" class="min-w-0" :role="GROUPS.includes(f.name) ? 'group' : undefined" :aria-labelledby="GROUPS.includes(f.name) ? `${f.name}-label` : undefined">
          <div class="mb-1.5 flex flex-wrap items-baseline justify-between gap-x-3">
            <component :is="GROUPS.includes(f.name) ? 'span' : 'label'" :id="`${f.name}-label`" :for="GROUPS.includes(f.name) ? undefined : f.name" class="font-medium">{{ fields[f.name].label }}</component>
            <code class="text-caption text-ink-2">{{ f.name }}</code>
          </div>

          <template v-if="f.name === 'BOT_AGENT_IDS'">
            <p v-if="!agents.length" class="text-ink-2">{{ t.settings.agentsLater }}</p>
            <template v-else>
              <div class="max-h-48 overflow-y-auto rounded-control border border-line px-3 py-1.5">
                <label v-for="a in agents" :key="a.id" class="flex items-center gap-2 py-1"><input v-model="bots" type="checkbox" :value="a.id" class="size-4 shrink-0 accent-ink" />{{ a.name }}</label>
              </div>
              <p class="mt-1.5 text-caption" aria-live="polite">{{ t.settings.excluded(names(bots)) }}</p>
            </template>
          </template>
          <select v-else-if="f.name === 'HOLIDAYS'" :id="f.name" class="field w-full" :value="shown(f.name)" :aria-describedby="`${f.name}-help`" @change="onInput(f.name, $event)">
            <option v-for="(label, id) in t.settings.holidayLists" :key="id" :value="id">{{ label }}</option>
          </select>
          <div v-else-if="f.name === 'WORKDAYS'" class="flex flex-wrap gap-x-4">
            <label v-for="d in WEEKDAYS" :key="d.id" class="flex items-center gap-2 py-1"><input v-model="workdays" type="checkbox" :value="d.id" class="size-4 shrink-0 accent-ink" :disabled="workdays.length === 1 && workdays[0] === d.id" />{{ d.name }}</label>
          </div>
          <div v-else-if="f.name === 'WORK_HOURS'" class="flex flex-wrap items-center gap-x-6 gap-y-2">
            <label v-for="(label, i) in t.settings.hours" :key="i" class="flex items-center gap-2">{{ label }}
              <select class="field" :value="hours[i]" :aria-describedby="`${f.name}-help`" @change="editHour(i, $event)">
                <option v-for="h in 24" :key="h" :value="h - 1 + i" :disabled="h - 1 + i === hours[1 - i]">{{ hour(h - 1 + i) }}</option>
              </select></label>
          </div>
          <select v-else-if="f.name === 'LOG_LEVEL'" :id="f.name" class="field w-full" :value="shown(f.name)" :aria-describedby="`${f.name}-help`" @change="onInput(f.name, $event)">
            <option v-for="level in new Set([...LEVELS, data.values.LOG_LEVEL])" :key="level">{{ level }}</option>
          </select>
          <div v-else class="flex gap-2">
            <input :id="f.name" class="field w-full min-w-0 disabled:cursor-not-allowed disabled:bg-fill disabled:text-ink-2" spellcheck="false" autocomplete="off" v-bind="f.input" :required="isRequired(f)" :value="shown(f.name)" :disabled="isLocked(f.name)" :aria-describedby="`${f.name}-help`"
              :placeholder="f.name === 'FRESHDESK_API_KEY' ? (data.values.FRESHDESK_API_KEY ? t.settings.keyIsSet : t.settings.keyNotSet) : (f.input?.placeholder as string)" @input="onInput(f.name, $event)" />
            <button v-if="f.name === 'FRESHDESK_API_KEY'" type="button" class="btn w-10 shrink-0 px-0" :disabled="!canCheck" :aria-label="t.settings.check" :data-tip="checkTip" @click="checkKey">
              <span v-if="check.isPending.value" class="size-4 animate-spin rounded-full border-2 border-line border-t-accent" />
              <AppIcon v-else :name="check.isError.value ? 'error' : 'check'" :size="20" :style="{ color: check.isError.value ? 'var(--critical)' : check.data.value ? 'var(--good)' : undefined }" />
            </button>
          </div>
          <template v-if="f.name === 'FRESHDESK_API_KEY'">
            <p v-if="check.isError.value" class="mt-1.5 text-danger-ink wrap-anywhere" role="alert">{{ check.error.value?.message }}</p>
            <p v-else class="sr-only" role="status">{{ check.data.value ? checkTip : '' }}</p>
          </template>

          <!-- the link only once it is saved: leaving the page loses the changes -->
          <p v-if="f.name === 'HOLIDAYS' && shown(f.name) === 'custom'" :id="`${f.name}-help`" class="mt-1.5">{{ t.settings.customHolidays }}
            <RouterLink v-if="!dirty" to="/calendar" class="link">{{ t.pages.calendar }}</RouterLink><template v-else>{{ t.pages.calendar }}</template>.</p>
          <p v-else :id="`${f.name}-help`" class="mt-1.5 text-caption text-ink-2">{{ f.name === 'HOLIDAYS' && shown(f.name) === 'none' ? t.settings.noHolidays : fields[f.name].help }}{{ isLocked(f.name) ? ` ${t.settings.locked}` : f.name === 'TIMEZONE' ? ` ${t.settings.chooseZone(shown('TIMEZONE') === browserZone && data.suggest_timezone)}` : '' }}</p>
          <template v-if="f.name === 'BOT_AGENT_IDS'">
            <div class="mt-2 flex flex-wrap items-center gap-3">
              <button type="button" class="btn" :disabled="!status?.configured || refresh.isPending.value" @click="refresh.mutate({})"><AppIcon name="refresh" />{{ t.settings.refreshAgents }}</button>
              <p v-if="refresh.isError.value" class="text-danger-ink wrap-anywhere" role="alert">{{ refresh.error.value?.message }}</p>
              <p v-else class="text-ink-2" role="status">{{ refresh.isPending.value ? t.settings.refreshing : refresh.data.value ? t.settings.refreshed(refresh.data.value.agents.length) : '' }}</p>
            </div>
            <p v-if="agentsError" class="mt-1.5 text-caption text-danger-ink wrap-anywhere">{{ agentsError }}</p>
          </template>
          <p v-if="data.saved.includes(f.name) && !isLocked(f.name)" class="mt-1 text-caption wrap-anywhere">{{ t.settings.fallback(defaultText(f.name)) }} ·
            <button type="button" class="link" :disabled="save.isPending.value" :aria-label="t.settings.restoreField(fields[f.name].label)" @click="restore(f.name)">{{ t.settings.restore }}</button></p>
        </div>
      </div>

      <dl v-if="card.id === 'app'" class="mt-6 grid gap-x-8 gap-y-4 border-t border-line pt-5 md:grid-cols-2">
        <div class="min-w-0"><dt class="flex justify-between gap-3 font-medium">{{ t.settings.database }}<code class="text-caption font-normal text-ink-2">DB_PATH</code></dt>
          <dd class="mt-1 wrap-anywhere">{{ data.db_path }}</dd></div>
        <div class="min-w-0"><dt class="flex justify-between gap-3 font-medium">{{ t.settings.allowedHosts }}<code class="text-caption font-normal text-ink-2">ALLOWED_HOSTS</code></dt>
          <dd class="mt-1 wrap-anywhere">{{ ['localhost', '127.0.0.1', ...data.allowed_hosts].join(', ') }}</dd></div>
        <p class="text-caption text-ink-2 md:col-span-2">{{ t.settings.envOnly }}</p>
      </dl>
    </BaseCard>
    <datalist id="timezones"><option v-for="tz in TIMEZONES" :key="tz" :value="tz" /></datalist>

    <div class="sticky bottom-0 -mx-1 flex flex-wrap items-center gap-3 bg-page px-1 py-4">
      <button class="btn btn-primary" :disabled="!dirty || save.isPending.value">{{ t.settings.save }}</button>
      <button v-if="dirty" type="button" class="btn" :disabled="save.isPending.value" @click="discard">{{ t.settings.discard }}</button>
      <p v-if="save.isError.value" class="text-danger-ink wrap-anywhere" role="alert">{{ save.error.value?.message }}</p>
      <p v-else class="text-ink-2" role="status">{{ save.isPending.value ? t.settings.saving : !dirty && save.isSuccess.value ? t.settings.saved : '' }}</p>
    </div>
  </form>
</template>
