<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'
import { useCalendar, useSaveDay } from '@/api/queries'
import type { CalendarDay, DayKind } from '@/api/types'
import AppIcon from '@/components/AppIcon.vue'
import PageHeader from '@/components/PageHeader.vue'
import { today } from '@/composables/useNow'
import { isAdmin } from '@/composables/useSession'
import { t } from '@/i18n'
import { locale } from '@/i18n/language'
import { fmtDateLong, fmtDec, isoDay, parseDay } from '@/lib/format'

const thisYear = computed(() => Number(today.value.slice(0, 4)))
const year = ref(thisYear.value)
const { data, error, isPending, isPlaceholderData } = useCalendar(() => year.value)
const save = useSaveDay()

const MONTHS = Array.from({ length: 12 }, (_, m) => new Date(2024, m, 1).toLocaleDateString(locale, { month: 'long' }))
const KINDS: Record<DayKind, string> = t.calendar.kinds

const isHoliday = (d: CalendarDay) => d.reason !== null && d.reason !== 'rest_day'

const months = computed(() => MONTHS.map((name, m) => {
  const days = (data.value?.days ?? []).filter((d) => Number(d.day.slice(5, 7)) === m + 1)
  return { name, days, lead: days[0] ? (parseDay(days[0].day).getDay() + 6) % 7 : 0, workdays: data.value?.workdays_by_month[m] ?? 0 }
}))

function explain(d: CalendarDay): string {
  const reason = d.reason && ((t.holidays as Record<string, string>)[d.reason] ?? d.reason)
  if (!d.override) return reason ? t.calendar.dayOff(reason) : t.calendar.workingDay
  return `${t.calendar.changed(KINDS[d.override], reason)}${d.note ? ` ${t.calendar.noteText(d.note)}` : ''}`
}
const dayClass = (d: CalendarDay) => [
  d.weight === 1 ? 'work' : d.weight > 0 ? 'half' : 'off',
  { holiday: isHoliday(d) && !d.workday, closed: d.override === 'closed', changed: d.override, today: d.day === today.value },
]

/* Only one day can be reached with Tab, then arrow keys: otherwise it would take 365 Tabs to cross the page. */
const focusDay = ref(today.value)
const tabDay = computed(() => (focusDay.value.startsWith(`${year.value}-`) ? focusDay.value : `${year.value}-01-01`))
const grid = useTemplateRef('grid')
const focusOn = (day: string) => grid.value?.querySelector<HTMLElement>(`[data-day="${day}"]`)?.focus()
// on opening, the current month is in view; one frame later, because the router scrolls the page back to the top
watch(grid, () => requestAnimationFrame(() =>
  grid.value?.querySelector(`[data-day="${today.value}"]`)?.closest('[role=group]')?.scrollIntoView({ block: 'nearest' })), { once: true })
function move(e: KeyboardEvent, d: CalendarDay) {
  const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key]
  if (!step) return
  e.preventDefault()
  const next = parseDay(d.day)
  next.setDate(next.getDate() + step)
  focusOn(isoDay(next))
}

/* Native popover: Esc, clicks outside and returning the focus are handled by the browser. */
const pop = useTemplateRef('pop')
const noteInput = useTemplateRef('noteInput')
const editing = ref<CalendarDay | null>(null)
const note = ref('')
const position = ref({ top: '0', left: '0' })
async function open(d: CalendarDay, e: MouseEvent) {
  if (!isAdmin.value) return
  const anchor = (e.currentTarget as HTMLElement).getBoundingClientRect()
  editing.value = d
  note.value = d.note ?? ''
  await nextTick()
  if (!pop.value) return
  pop.value.showPopover()
  const p = pop.value.getBoundingClientRect()
  const page = document.documentElement
  const top = anchor.bottom + 6 + p.height > page.clientHeight ? Math.max(8, anchor.top - p.height - 6) : anchor.bottom + 6
  const left = Math.max(8, Math.min(anchor.left + anchor.width / 2 - p.width / 2, page.clientWidth - p.width - 8))
  position.value = { top: `${top + scrollY}px`, left: `${left + scrollX}px` }
  noteInput.value?.focus({ preventScroll: true })
}
function set(kind: DayKind | null) {
  if (!editing.value) return
  save.mutate({ day: editing.value.day, kind, note: note.value.trim() || null }, {
    onSuccess: () => {
      pop.value?.hidePopover()
      focusOn(focusDay.value) // the pressed button, disabled while saving, has already lost the focus
    },
  })
}
/** Enter in the note only updates the note, if the day has already been changed. */
const saveNote = () => { if (editing.value?.override) set(editing.value.override) }
</script>

<template>
  <PageHeader :title="t.pages.calendar" :sub="t.calendar.sub(isAdmin)">
    <div class="flex items-center gap-1">
      <span v-if="data" class="mr-3 text-ink-2"><b class="font-semibold text-ink">{{ fmtDec(data.workdays) }}</b> {{ t.calendar.workdaysIn(data.year) }}</span>
      <button v-if="year !== thisYear" type="button" class="link mr-3" @click="year = thisYear">{{ t.calendar.currentYear }}</button>
      <button type="button" class="icon-btn size-9" :aria-label="t.calendar.previousYear" @click="year--"><AppIcon name="left" /></button>
      <span class="w-14 text-center text-lead font-semibold tabular-nums" aria-live="polite">{{ year }}</span>
      <button type="button" class="icon-btn size-9" :aria-label="t.calendar.nextYear" @click="year++"><AppIcon name="right" /></button>
    </div>
  </PageHeader>

  <div v-if="!data" class="card px-6 py-14 text-center text-ink-2">{{ isPending ? t.calendar.loading : t.calendar.unavailable(error?.message ?? '') }}</div>
  <div v-else class="flex flex-col gap-6" :class="{ busy: isPlaceholderData }">
    <p v-if="isAdmin && data.holidays === 'custom'" class="rounded-card bg-fill px-5 py-3.5">{{ t.calendar.customHolidays }}</p>
    <section class="card @container p-6 max-sm:p-4" :aria-label="t.calendar.daysOfYear">
      <div ref="grid" class="grid gap-x-8 gap-y-8 @md:grid-cols-2 @min-[45rem]:grid-cols-3 @min-[60rem]:grid-cols-4 @min-[84rem]:grid-cols-6">
        <div v-for="m in months" :key="m.name" role="group" class="scroll-my-6" :aria-label="`${m.name} ${data.year}`">
          <div class="mb-2 flex items-baseline justify-between">
            <h2 class="text-lead font-semibold first-letter:uppercase">{{ m.name }}</h2>
            <span class="text-caption text-ink-2">{{ t.calendar.monthWorkdays(fmtDec(m.workdays)) }}</span>
          </div>
          <div class="grid grid-cols-7 gap-1">
            <span v-for="w in t.calendar.weekdays" :key="w" class="pb-0.5 text-center text-caption text-ink-2" aria-hidden="true">{{ w }}</span>
            <button v-for="(d, i) in m.days" :key="d.day" type="button" class="day" :class="dayClass(d)" :data-day="d.day"
              :style="i === 0 ? { gridColumnStart: m.lead + 1 } : undefined" :tabindex="d.day === tabDay ? 0 : -1"
              :aria-label="`${fmtDateLong(d.day)}. ${explain(d)}`" :data-tip="`${fmtDateLong(d.day)}\n${explain(d)}`"
              :aria-haspopup="isAdmin ? 'dialog' : undefined" @click="open(d, $event)" @focus="focusDay = d.day" @keydown="move($event, d)">{{ i + 1 }}</button>
          </div>
        </div>
      </div>
      <ul class="mt-8 flex flex-wrap gap-x-6 gap-y-2 border-t border-line pt-5 text-caption text-ink-2" :aria-label="t.calendar.legend">
        <li><span class="day work">8</span>{{ KINDS.work }}</li>
        <li><span class="day half changed">8</span>{{ KINDS.half }}</li>
        <li><span class="day off">8</span>{{ t.holidays.rest_day }}</li>
        <li><span class="day off holiday">8</span>{{ t.calendar.publicHoliday }}</li>
        <li><span class="day off closed changed">8</span>{{ KINDS.closed }}</li>
        <li><span class="day work changed">8</span>{{ t.calendar.dot }}</li>
      </ul>
    </section>
  </div>

  <div ref="pop" popover role="dialog" :aria-label="editing ? t.calendar.edit(fmtDateLong(editing.day)) : undefined" :style="position"
    class="absolute inset-auto m-0 w-80 max-w-[calc(100vw-1rem)] rounded-card border border-line bg-surface p-4 text-ink shadow-xl">
    <template v-if="editing">
      <p class="font-semibold first-letter:uppercase">{{ fmtDateLong(editing.day) }}</p>
      <p class="mt-0.5 text-caption text-ink-2">{{ explain(editing) }}</p>
      <input ref="noteInput" v-model="note" class="field mt-3 w-full" maxlength="80" :placeholder="t.calendar.notePlaceholder" :aria-label="t.calendar.note" @keydown.enter="saveNote" />
      <div class="mt-3 flex flex-col gap-1.5">
        <button v-for="(label, kind) in KINDS" :key="kind" type="button" class="btn justify-start" :aria-pressed="editing.override === kind" :disabled="save.isPending.value" @click="set(kind)">{{ label }}</button>
      </div>
      <div v-if="editing.override" class="mt-3 flex justify-between text-caption">
        <button type="button" class="link" :disabled="save.isPending.value" @click="set(null)">{{ t.calendar.restore }}</button>
        <button v-if="note.trim() !== (editing.note ?? '')" type="button" class="link" :disabled="save.isPending.value" @click="saveNote">{{ t.calendar.saveNote }}</button>
      </div>
      <p v-if="save.isError.value" class="mt-3 text-caption text-danger-ink" role="alert">{{ save.error.value?.message }}</p>
    </template>
  </div>
</template>

<style scoped>
.day {
  position: relative; display: inline-flex; align-items: center; justify-content: center;
  aspect-ratio: 1; border-radius: 7px; font-size: 0.8125rem; font-variant-numeric: tabular-nums;
}
button.day:hover { box-shadow: inset 0 0 0 1.5px var(--ink); }
.work { background: var(--fill); color: var(--ink); }
.half { background: linear-gradient(135deg, var(--axis) 50%, var(--fill) 50%); color: var(--ink); font-weight: 600; }
.off { color: var(--ink-2); }
.holiday { color: var(--danger-ink); font-weight: 600; }
.closed { background: repeating-linear-gradient(135deg, var(--fill) 0 3px, transparent 3px 6px); }
.changed::after { content: ''; position: absolute; bottom: 3px; width: 4px; height: 4px; border-radius: 50%; background: currentColor; }
.today { outline: 2px solid var(--ink); outline-offset: 1px; }
.day:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
li { display: flex; align-items: center; gap: 0.5rem; }
li .day { width: 1.625rem; color: var(--ink); }
li .off:not(.holiday) { color: var(--ink-2); }
li .holiday { color: var(--danger-ink); }
</style>
