<script setup lang="ts">
/* The entries of the .env, which can be changed without a restart. What is saved here is in the local database and takes precedence over the .env. */
import { computed, onUnmounted, ref, watch, watchEffect } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { errors } from '@/api/queryClient'
import { useRefreshAgents, useSaveSettings, useSettings, useStatus } from '@/api/queries'
import type { HolidayList, SettingChanges, SettingName, Weekday } from '@/api/types'
import AppIcon from '@/components/AppIcon.vue'
import BaseCard from '@/components/BaseCard.vue'
import FormRow from '@/components/FormRow.vue'
import PageHeader from '@/components/PageHeader.vue'
import QuotaDay from '@/components/QuotaDay.vue'
import { isAdmin } from '@/composables/useSession'
import { t } from '@/i18n'
import { locale } from '@/i18n/language'
import { hour } from '@/lib/format'
import { mayLeave, unsaved } from '@/lib/unsaved'
import { zoneName, ZONES, zonesByArea } from '@/lib/zones'

const { cards, fields } = t.settings
interface Field { name: SettingName; input?: Record<string, unknown>; /** next to a number */ unit?: string }
/* The patterns are those of the server (ConnectionIn and SettingsIn in main.py). Freshdesk does not document the format of its keys, and their length varies:
   only what can never be right is refused here, the rest is tried with Freshdesk. */
const CARDS: { id: keyof typeof cards; fields: Field[] }[] = [
  { id: 'freshdesk', fields: [
    { name: 'FRESHDESK_DOMAIN', input: { required: true, pattern: '(https?://)?[A-Za-z0-9\\-]{1,63}(\\.freshdesk\\.com/?)?',
      title: fields.FRESHDESK_DOMAIN.title, placeholder: fields.FRESHDESK_DOMAIN.placeholder } },
    { name: 'FRESHDESK_API_KEY',
      input: { type: 'password', autocomplete: 'new-password', pattern: '\\s*[!-~]+\\s*', maxlength: 200, title: fields.FRESHDESK_API_KEY.title } },
    { name: 'TICKET_BASE_URL', input: { pattern: '(https?://[^\\s\\/?#]+|[^\\s\\/?#:@]+(:[0-9]+)?)(/[^\\s?#]*)?', maxlength: 200, title: fields.TICKET_BASE_URL.title } },
  ] },
  { id: 'agents', fields: [
    { name: 'BOT_AGENT_IDS' },
    { name: 'AGENT_SEARCH_TERMS', input: { maxlength: 500 } },
  ] },
  { id: 'sync', fields: [
    { name: 'SYNC_SECONDS', unit: t.settings.units.seconds, input: { type: 'number', required: true, min: 30, max: 3600 } },
    { name: 'MAX_REQUESTS_PER_MINUTE', unit: t.settings.units.perMinute, input: { type: 'number', required: true, min: 1, max: 1000 } },
  ] },
  // together, because the hours only serve to choose between the two parts
  { id: 'quota', fields: [
    { name: 'WORK_HOURS' },
    { name: 'QUOTA_RESERVE_PERCENT', unit: '%', input: { type: 'number', required: true, min: 0, max: 90 } },
    { name: 'QUOTA_RESERVE_OFF_HOURS', unit: '%', input: { type: 'number', required: true, min: 0, max: 90 } },
  ] },
  { id: 'app', fields: [
    { name: 'TIMEZONE' },
    { name: 'WORKDAYS' },
    { name: 'HOLIDAYS' },
    { name: 'LOG_LEVEL' },
  ] },
]
const LEVELS = ['DEBUG', 'INFO', 'WARNING']
/** Several controls in one entry. */
const GROUPS: SettingName[] = ['BOT_AGENT_IDS', 'WORKDAYS', 'WORK_HOURS']

const { data, error, isPending } = useSettings(() => isAdmin.value)
const { data: status } = useStatus(() => 3000) // the first sync, or an error, must appear right away
const save = useSaveSettings()
const refresh = useRefreshAgents()
const check = useRefreshAgents()

/** Only the changes to save: if the data is refreshed, what is being typed stays. */
const edits = ref<SettingChanges>({})
const changes = computed(() => Object.keys(edits.value).length)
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
  if (suggest && !edits.value.TIMEZONE && ZONES.includes(browserZone)) edit('TIMEZONE', browserZone)
}, { immediate: true })
/* On its own, so that the list is built again only when the zone changes: it is over 400 names. */
const zoneInUse = computed(() => data.value!.values.TIMEZONE)
const zones = computed(() => zonesByArea(zoneInUse.value))

// whoever leaves is asked first, but not for the suggested time zone alone: they have not changed anything
watchEffect(() => {
  const own = Object.entries(edits.value).some(([name, value]) => !(name === 'TIMEZONE' && data.value?.suggest_timezone && value === browserZone))
  unsaved.value = own ? discard : null
})
onUnmounted(() => { unsaved.value = null }) // e.g. the session is over
onBeforeRouteLeave(mayLeave)

/** Monday to Sunday: 1 January 2024 was a Monday. */
const WEEKDAYS = (['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'] as Weekday[])
  .map((id, i) => ({ id, name: new Date(2024, 0, 1 + i).toLocaleDateString(locale, { weekday: 'short' }) }))
const dayNames = (days: Weekday[]) => WEEKDAYS.filter((d) => days.includes(d.id)).map((d) => d.name).join(', ')
const workdays = computed({
  get: () => shown('WORKDAYS') as Weekday[],
  set: (days) => edit('WORKDAYS', WEEKDAYS.map((d) => d.id).filter((id) => days.includes(id))), // in order, or ticking a day again would look like a change
})
/* One entry, two controls: "7-20". */
const hours = computed(() => String(shown('WORK_HOURS')).split('-').map(Number) as [number, number])
/** A number being typed can be missing or too high for a moment. */
const percent = (name: SettingName) => Math.min(90, Math.max(0, Number(shown(name)) || 0))
const editHour = (i: number, e: Event) => edit('WORK_HOURS', hours.value.with(i, Number((e.target as HTMLSelectElement).value)).join('-'))

const agentsError = computed(() => (check.data.value ? check.data.value.error : status.value?.agents_error))

const bots = computed({ get: () => shown('BOT_AGENT_IDS') as number[], set: (ids) => edit('BOT_AGENT_IDS', ids) })
/** Those of the database and those just found by "Check". */
const agents = computed(() => [...new Map([...(data.value?.agents ?? []), ...(check.data.value?.agents ?? [])].map((a) => [a.id, a])).values()]
  .sort((a, b) => a.name.localeCompare(b.name)))
const names = (ids: number[]) => ids.map((id) => agents.value.find((a) => a.id === id)?.name ?? `Agent ${id}`).join(', ') || t.settings.noAgents

/** Only if already set: on a new installation the empty domain would stop the other entries from being saved. */
const isRequired = (f: Field) => Boolean(f.input?.required && current(f.name) !== '')
const isLocked = (name: SettingName) => data.value!.locked.includes(name)
function help(name: SettingName): string {
  if (name === 'HOLIDAYS' && shown(name) === 'custom') return t.settings.customHolidays
  if (name === 'HOLIDAYS' && shown(name) === 'none') return t.settings.noHolidays
  return fields[name].help
}
function tip(name: SettingName): string {
  const suggested = name === 'TIMEZONE' && shown(name) === browserZone && data.value!.suggest_timezone
  return `${fields[name].tip}${suggested ? ` ${t.settings.browserZone}` : ''}\n${t.settings.inEnv(name)}`
}
/** What is only shown: no longer to be changed, or only in the .env. */
const readOnly = computed(() => [
  ...(['FRESHDESK_DOMAIN', 'TIMEZONE'] as const).filter(isLocked).map((name) =>
    ({ name, label: fields[name].label, value: name === 'TIMEZONE' ? zoneName(data.value!.values.TIMEZONE) : shown(name), tip: t.settings.lockedTip })),
  { name: 'DB_PATH', label: t.settings.database, value: data.value!.db_path, tip: t.settings.inEnv('DB_PATH') },
  { name: 'ALLOWED_HOSTS', label: t.settings.allowedHosts, value: ['localhost', '127.0.0.1', ...data.value!.allowed_hosts].join(', '), tip: t.settings.inEnv('ALLOWED_HOSTS') },
])
function defaultText(name: SettingName): string {
  const value = data.value!.defaults[name]
  if (name === 'FRESHDESK_API_KEY') return value ? t.settings.fallbackKey : t.settings.fallbackNoKey
  if (name === 'HOLIDAYS') return t.settings.holidayLists[value as HolidayList]
  if (name === 'TIMEZONE') return zoneName(value as string)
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
  // a locked domain is only text: there is no field to check
  if (!CONNECTION.every((n) => (document.getElementById(n) as HTMLInputElement | null)?.reportValidity() ?? true)) return
  const used = [...CONNECTION, 'AGENT_SEARCH_TERMS' as const]
  check.mutate(Object.fromEntries(used.filter((n) => n in edits.value).map((n) => [n, edits.value[n]])))
}

/** The bar says it for a moment, then leaves: it would cover the page. */
const justSaved = ref(false)
let hide: ReturnType<typeof setTimeout> | undefined
function saved(sent: SettingChanges) {
  // what was changed while saving stays, still to be saved
  for (const name of Object.keys(sent) as SettingName[]) if (edits.value[name] === sent[name]) delete edits.value[name]
  justSaved.value = true
  clearTimeout(hide)
  hide = setTimeout(() => { justSaved.value = false }, 4000)
}
function submit() {
  if (check.isError.value) check.reset() // its message would be about the previous attempt
  const connected = isNew(CONNECTION)
  const sent = { ...edits.value }
  save.mutate(sent, { onSuccess: ({ values }) => {
    saved(sent)
    // the agents at once in every page: the first sync can take minutes
    if (connected && values.FRESHDESK_DOMAIN && values.FRESHDESK_API_KEY) refresh.mutate({})
  } })
}
function discard() {
  edits.value = {}
  check.reset()
  save.reset()
  delete errors.write
}
function restore(name: SettingName) {
  const before = { [name]: edits.value[name] }
  save.mutate({ [name]: null }, { onSuccess: () => saved(before) })
}
</script>

<template>
  <PageHeader :title="t.pages.settings" :sub="t.settings.sub" />

  <p v-if="!isAdmin" class="card px-6 py-14 text-center text-ink-2">{{ t.settings.adminOnly }}</p>
  <div v-else-if="!data" class="card px-6 py-14 text-center text-ink-2">{{ isPending ? t.settings.loading : t.settings.unavailable(error?.message ?? '') }}</div>
  <!-- the margins: a field reached with Tab must not end up under the header or the bar to save -->
  <form v-else class="flex flex-col gap-6 [&_:is(input,select,button)]:scroll-my-24" @submit.prevent="submit">
    <p v-if="status?.backfill?.running" class="rounded-card bg-fill px-5 py-3.5">{{ t.settings.importRunning }}</p>

    <!-- the id is where ManageNav.vue goes, and the margin leaves room for the header -->
    <BaseCard v-for="card in CARDS" :id="`settings-${card.id}`" :key="card.id" :title="cards[card.id]" :sub="card.id === 'quota' ? t.settings.quotaShared : undefined" class="scroll-mt-22">
      <div class="@container">
        <FormRow v-for="f in card.fields.filter((f) => !isLocked(f.name))" :key="f.name" :name="f.name" :label="fields[f.name].label" :help="help(f.name)" :tip="tip(f.name)" :group="GROUPS.includes(f.name)">
          <template #side>
            <button v-if="data.saved.includes(f.name)" type="button" class="flex min-h-9 items-center gap-1.5 text-left text-caption" :disabled="save.isPending.value" :data-tip="t.settings.restoreTip"
              :aria-label="t.settings.restoreField(defaultText(f.name), fields[f.name].label)" @click="restore(f.name)"><AppIcon name="history" :size="14" class="shrink-0" /><span class="link wrap-anywhere">{{ t.settings.restore(defaultText(f.name)) }}</span></button>
          </template>
          <template #under>
            <RouterLink v-if="f.name === 'HOLIDAYS' && shown(f.name) === 'custom'" to="/calendar" class="link">{{ t.settings.openCalendar }}</RouterLink>
          </template>

          <template v-if="f.name === 'BOT_AGENT_IDS'">
            <p v-if="!agents.length" class="text-ink-2">{{ t.settings.agentsLater }}</p>
            <div v-else class="max-h-44 overflow-y-auto rounded-control border border-edge p-1">
              <label v-for="a in agents" :key="a.id" class="flex items-center gap-2.5 rounded-control px-2 py-1.5 hover:bg-fill has-checked:font-medium"><input v-model="bots" type="checkbox" :value="a.id" class="size-4 shrink-0 accent-ink" />{{ a.name }}</label>
            </div>
            <div class="mt-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 text-caption">
              <p v-if="agents.length" aria-live="polite">{{ t.settings.excluded(names(bots)) }}</p>
              <button type="button" class="link" :disabled="!status?.configured || refresh.isPending.value" @click="refresh.mutate({})">{{ t.settings.refreshAgents }}</button>
            </div>
            <p v-if="refresh.isError.value" class="mt-1 text-caption text-danger-ink wrap-anywhere" role="alert">{{ refresh.error.value?.message }}</p>
            <p v-else class="mt-1 text-caption text-ink-2" role="status">{{ refresh.isPending.value ? t.settings.refreshing : refresh.data.value ? t.settings.refreshed(refresh.data.value.agents.length) : '' }}</p>
            <p v-if="agentsError" class="mt-1 text-caption text-danger-ink wrap-anywhere">{{ agentsError }}</p>
          </template>
          <select v-else-if="f.name === 'HOLIDAYS'" :id="f.name" class="field w-full" :value="shown(f.name)" :aria-describedby="`${f.name}-help`" @change="onInput(f.name, $event)">
            <option v-for="(label, id) in t.settings.holidayLists" :key="id" :value="id">{{ label }}</option>
          </select>
          <select v-else-if="f.name === 'TIMEZONE'" :id="f.name" class="field w-full truncate" :value="shown(f.name)" :aria-describedby="`${f.name}-help`" @change="onInput(f.name, $event)">
            <optgroup v-for="area in zones" :key="area.label" :label="area.label">
              <option v-for="zone in area.zones" :key="zone.id" :value="zone.id">{{ zone.name }}</option>
            </optgroup>
          </select>
          <!-- dark like a pressed button: a day off has only its outline -->
          <div v-else-if="f.name === 'WORKDAYS'" class="flex gap-1">
            <label v-for="d in WEEKDAYS" :key="d.id" class="relative flex h-9 flex-1 items-center justify-center rounded-control border border-line text-ink-2 hover:border-ink has-checked:border-ink has-checked:bg-ink has-checked:font-semibold has-checked:text-surface has-focus-visible:outline-2 has-focus-visible:outline-accent">
              <input v-model="workdays" type="checkbox" :value="d.id" class="absolute inset-0 cursor-pointer appearance-none outline-none" :disabled="workdays.length === 1 && workdays[0] === d.id" />{{ d.name }}</label>
          </div>
          <div v-else-if="f.name === 'WORK_HOURS'" class="flex flex-wrap items-center gap-x-6 gap-y-2">
            <label v-for="(label, i) in t.settings.hours" :key="i" class="flex items-center gap-2">{{ label }}
              <select class="field" :value="hours[i]" @change="editHour(i, $event)">
                <option v-for="h in 24" :key="h" :value="h - 1 + i" :disabled="h - 1 + i === hours[1 - i]">{{ hour(h - 1 + i) }}</option>
              </select></label>
          </div>
          <select v-else-if="f.name === 'LOG_LEVEL'" :id="f.name" class="field w-full" :value="shown(f.name)" :aria-describedby="`${f.name}-help`" @change="onInput(f.name, $event)">
            <option v-for="level in new Set([...LEVELS, data.values.LOG_LEVEL])" :key="level">{{ level }}</option>
          </select>
          <div v-else class="flex items-center gap-2">
            <input :id="f.name" class="field min-w-0" :class="f.unit ? 'w-24 text-right tabular-nums' : 'w-full'" spellcheck="false" autocomplete="off" v-bind="f.input" :required="isRequired(f)" :value="shown(f.name)" :aria-describedby="`${f.unit ? `${f.name}-unit ` : ''}${f.name}-help`"
              :placeholder="f.name === 'FRESHDESK_API_KEY' ? (data.values.FRESHDESK_API_KEY ? t.settings.keyIsSet : t.settings.keyNotSet) : (f.input?.placeholder as string)" @input="onInput(f.name, $event)" />
            <span v-if="f.unit" :id="`${f.name}-unit`" class="text-ink-2">{{ f.unit }} <span class="text-caption">({{ t.settings.range(f.input!.min as number, f.input!.max as number) }})</span></span>
            <button v-if="f.name === 'FRESHDESK_API_KEY'" type="button" class="btn w-10 shrink-0 px-0" :disabled="!canCheck" :aria-label="t.settings.check" :data-tip="checkTip" @click="checkKey">
              <span v-if="check.isPending.value" class="size-4 animate-spin rounded-full border-2 border-line border-t-accent" />
              <AppIcon v-else :name="check.isError.value ? 'error' : 'check'" :size="20" :style="{ color: check.isError.value ? 'var(--critical)' : check.data.value ? 'var(--good)' : undefined }" />
            </button>
          </div>
          <template v-if="f.name === 'FRESHDESK_API_KEY'">
            <p v-if="check.isError.value" class="mt-1.5 text-danger-ink wrap-anywhere" role="alert">{{ check.error.value?.message }}</p>
            <p v-else class="sr-only" role="status">{{ check.data.value ? checkTip : '' }}</p>
          </template>
        </FormRow>

        <FormRow v-if="card.id === 'quota'" name="quota-day" group :label="t.settings.day.label">
          <QuotaDay :hours :working="percent('QUOTA_RESERVE_PERCENT')" :off="percent('QUOTA_RESERVE_OFF_HOURS')" /></FormRow>
      </div>
    </BaseCard>

    <BaseCard :title="t.settings.readOnly" :sub="t.settings.readOnlyWhy(data.locked.length > 0)">
      <div class="@container">
        <FormRow v-for="r in readOnly" :key="r.name" group :name="r.name" :label="r.label" :tip="r.tip"><p class="wrap-anywhere @2xl:py-2">{{ r.value }}</p></FormRow>
      </div>
    </BaseCard>

    <!-- only when there is something to save: until then nothing covers the page -->
    <div class="sticky bottom-4 z-10" role="status">
      <div v-if="changes || save.isPending.value || save.isError.value || justSaved" class="card flex flex-wrap items-center justify-end gap-3 border border-line px-5 py-3 shadow-xl">
        <p v-if="save.isError.value" class="mr-auto text-danger-ink wrap-anywhere">{{ save.error.value?.message }}</p>
        <p v-else class="mr-auto">{{ save.isPending.value ? t.settings.saving : changes ? t.settings.changes(changes) : t.settings.saved }}</p>
        <button v-if="changes || save.isError.value" type="button" class="btn" :disabled="save.isPending.value" @click="discard">{{ t.settings.discard }}</button>
        <button v-if="changes" class="btn btn-primary" :disabled="save.isPending.value">{{ t.settings.save }}</button>
      </div>
    </div>
  </form>
</template>
