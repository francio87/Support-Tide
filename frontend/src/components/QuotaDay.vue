<script setup lang="ts">
/* How much of the API quota the dashboard can use during a working day: it follows the fields of the Settings while they are being changed. */
import { computed } from 'vue'
import { t } from '@/i18n'
import { hour } from '@/lib/format'

const props = defineProps<{ /** from and to: 22 and 6 = until the next morning */ hours: [number, number]; /** % to keep free */ working: number; off: number }>()

const parts = computed(() => {
  const [from, to] = props.hours
  const [outer, inner] = from < to ? [props.off, props.working] : [props.working, props.off] // at night the working hours are at the two ends
  const [first, last] = [Math.min(from, to), Math.max(from, to)]
  return [{ from: 0, to: first, free: outer }, { from: first, to: last, free: inner }, { from: last, to: 24, free: outer }].filter((p) => p.to > p.from)
    .map((p) => ({ ...p, use: 100 - p.free, text: t.settings.day.part(hour(p.from), hour(p.to), 100 - p.free) }))
})
/** Not next to 00:00 or 24:00: on a phone the two would overlap. */
const marks = computed(() => parts.value.slice(1).map((p) => p.from).filter((h) => h > 3 && h < 21))
</script>
<template>
  <div role="img" :aria-label="parts.map((p) => p.text).join(' ')">
    <div class="flex h-18 gap-0.5 overflow-hidden rounded-control">
      <div v-for="p in parts" :key="p.from" class="relative flex min-w-0 flex-col justify-end bg-fill" :style="{ flex: p.to - p.from }" :data-tip="p.text">
        <div class="bg-(--heat-2)" :style="{ height: `${p.use}%` }" />
        <span v-if="p.to - p.from > 2" class="absolute bottom-1.5 left-2 text-caption tabular-nums">{{ p.use }}%</span>
      </div>
    </div>
    <div class="relative mt-1 flex justify-between text-caption text-ink-2 tabular-nums"><span>00:00</span>
      <span v-for="h in marks" :key="h" class="absolute -translate-x-1/2" :style="{ left: `${h / 0.24}%` }">{{ hour(h) }}</span><span>24:00</span></div>
    <div class="mt-1.5 flex flex-wrap gap-x-5 gap-y-1 text-caption text-ink-2">
      <span class="flex items-center gap-1.5"><i class="size-2.5 rounded-[3px] bg-(--heat-2)" />{{ t.settings.day.used }}</span>
      <span class="flex items-center gap-1.5"><i class="size-2.5 rounded-[3px] bg-fill shadow-[inset_0_0_0_1px_var(--axis)]" />{{ t.settings.day.free }}</span>
    </div>
  </div>
</template>
