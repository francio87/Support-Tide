<script setup lang="ts">
/* Length, arrows and return to the current period. The values are read with usePeriod(). */
import { computed, useTemplateRef } from 'vue'
import { today } from '@/composables/useNow'
import { usePeriod } from '@/composables/usePeriod'
import { t } from '@/i18n'
import { locale } from '@/i18n/language'
import { changeUnit, goTo, movePeriod, periodTitle, UNITS, type Unit } from '@/lib/period'
import { parseDay } from '@/lib/format'
import AppIcon from './AppIcon.vue'
import SegmentedControl from './SegmentedControl.vue'

const { state, range, set } = usePeriod()
const units = (Object.keys(UNITS) as Unit[]).map((value) => ({ value, label: UNITS[value], short: value === 'custom' ? t.activity.picker.customShort : undefined }))

const current = computed(() => state.value.unit !== 'custom' && state.value.from === null)
const title = computed(() => periodTitle(state.value.unit, range.value.from))
/** "Thu, 24 Dec 2026": on a phone the day in full would wrap. */
const shortTitle = computed(() => (state.value.unit === 'day'
  ? parseDay(range.value.from).toLocaleDateString(locale, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }) : title.value))

const picker = useTemplateRef('picker')
function pickDay(e: Event) {
  const el = e.target as HTMLInputElement
  if (el.value && el.validity.valid) set(goTo(state.value.unit, el.value, today.value))
}
// while typing, the field goes through empty or absurd dates (year 0002): only valid ones are applied
function pickEnd(e: Event, end: 'from' | 'to') {
  const el = e.target as HTMLInputElement
  if (el.value && el.validity.valid) set({ unit: 'custom', ...range.value, [end]: el.value })
}
const restore = (e: Event, end: 'from' | 'to') => { (e.target as HTMLInputElement).value = range.value[end] }
</script>
<template>
  <div class="flex max-w-full flex-wrap items-center gap-x-4 gap-y-3 max-sm:w-full" role="group" :aria-label="t.activity.picker.period">
    <SegmentedControl :model-value="state.unit" :label="t.activity.picker.length" :options="units" @update:model-value="(u) => set(changeUnit(state, u, today))" />
    <div v-if="state.unit === 'custom'" class="flex flex-wrap items-center gap-2 text-ink-2">
      <label>{{ t.activity.picker.from }} <input type="date" class="field" min="2000-01-01" :max="range.to" :value="range.from" @change="(e) => pickEnd(e, 'from')" @blur="(e) => restore(e, 'from')" /></label>
      <label>{{ t.activity.picker.to }} <input type="date" class="field" :min="range.from" :max="today" :value="range.to" @change="(e) => pickEnd(e, 'to')" @blur="(e) => restore(e, 'to')" /></label>
    </div>
    <div v-else class="flex flex-wrap items-center gap-2 max-sm:w-full">
      <button type="button" class="btn w-9 px-0" :aria-label="t.activity.picker.previous[state.unit]" :title="t.activity.picker.previous[state.unit]" @click="set(movePeriod(state, -1, today))"><AppIcon name="left" /></button>
      <!-- the native date field, transparent, sits under the text: the button opens its calendar -->
      <span class="relative max-sm:flex-1">
        <input ref="picker" type="date" tabindex="-1" aria-hidden="true" class="pointer-events-none absolute inset-0 size-full opacity-0" min="2000-01-01" :max="today" :value="state.from ?? today" @change="pickDay" />
        <button type="button" class="btn relative w-full sm:min-w-60" :title="t.activity.picker.pick" @click="picker?.showPicker()">
          <AppIcon name="calendar" /><span class="sr-only">{{ t.activity.picker.shown }} </span><span aria-live="polite" class="whitespace-nowrap"><span class="inline-block first-letter:uppercase max-sm:hidden">{{ title }}</span><span class="inline-block first-letter:uppercase sm:hidden">{{ shortTitle }}</span></span>
        </button>
      </span>
      <button type="button" class="btn w-9 px-0" :aria-label="t.activity.picker.next[state.unit]" :title="t.activity.picker.next[state.unit]" :disabled="current" @click="set(movePeriod(state, 1, today))"><AppIcon name="right" /></button>
      <button v-if="!current" type="button" class="btn" @click="set(goTo(state.unit, today, today))">{{ t.activity.picker.current[state.unit] }}</button>
    </div>
  </div>
</template>
