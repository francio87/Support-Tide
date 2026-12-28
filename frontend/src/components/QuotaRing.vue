<script setup lang="ts">
/* API quota: arc = requests left, notch = where the updates stop. The color says how close it is: blue, yellow, red at the notch. */
import { computed } from 'vue'
import { t } from '@/i18n'
import { fmtInt, fmtTime } from '@/lib/format'
import type { ApiQuota } from '@/api/types'
const props = defineProps<{ quota: ApiQuota; importing?: boolean }>()

const SIZE = 28, STROKE = 4, MID = SIZE / 2, R = MID - STROKE, LENGTH = 2 * Math.PI * R
const clamp = (n: number) => Math.max(0, Math.min(1, n))
const fraction = computed(() => clamp(props.quota.remaining / props.quota.total))
const stopAngle = computed(() => 360 * clamp(props.quota.stop / props.quota.total))

const state = computed(() => {
  const q = props.quota
  // a refusal of the import counts too: it is the same account
  const refused = q.refused ? q.paused_until : q.import?.refused ? q.import.paused_until : null
  if (refused) return { color: 'var(--critical)', text: t.shell.quota.refusedUntil(fmtTime(refused)) }
  if (q.paused_until) return { color: 'var(--critical)', text: t.shell.quota.pausedUntil(fmtTime(q.paused_until)) }
  const left = q.remaining - q.stop
  // yellow from the last quarter, where the updates slow down in working hours (SLOW_FRACTION), also when only an import has used them
  const near = q.slow_interval || left < (q.total - q.stop) / 4
  return { color: left <= 0 ? 'var(--critical)' : near ? 'var(--warning)' : 'var(--accent)', text: q.slow_interval ? t.shell.quota.slowed : '' }
})
const label = computed(() => `${fmtInt(props.quota.remaining)}/${fmtInt(props.quota.total)}`)
const tip = computed(() => {
  const q = props.quota, text = t.shell.quota
  const until = q.window_end ? fmtTime(q.window_end) : ''
  const percent = (n: number) => Math.round(n * 100 / q.total)
  const lower = q.stop < Math.floor(q.total * q.reserve_percent / 100) // outside working hours
  const part = q.import?.sync_part
  return [
    [text.available(q.remaining, q.total, until), text.shared],
    [
      ...(lower ? [text.offHours, text.keepOffHours(q.stop, percent(q.stop))] : [text.keep(q.stop, percent(q.stop)), text.near]),
      lower && q.reserve > q.stop && text.gradual(q.reserve, percent(q.reserve), q.stop),
      text.stops(until),
      q.slow_interval && text.interval(Math.round(q.slow_interval)),
    ],
    props.importing ? [
      text.importing,
      q.import?.paused_until && !q.import.refused && !q.paused_until ? text.importPaused(fmtTime(q.import.paused_until)) : part && text.importKeeps(part, percent(part)),
    ] : [],
    [q.observed_at && text.readAt(fmtTime(q.observed_at))],
  ].map((lines) => lines.filter(Boolean).join('\n')).filter(Boolean).join('\n\n')
})
</script>
<template>
  <div tabindex="0" role="meter" aria-valuemin="0" :aria-valuemax="quota.total" :aria-valuenow="quota.remaining"
    :aria-label="t.shell.quota.meter(label, state.text, quota.stop)" :data-tip="tip"
    class="flex items-center gap-2 rounded-control text-caption text-ink-2">
    <svg :width="SIZE" :height="SIZE" :viewBox="`0 0 ${SIZE} ${SIZE}`" fill="none" class="shrink-0 -rotate-90 forced-color-adjust-none" aria-hidden="true">
      <circle :cx="MID" :cy="MID" :r="R" :stroke-width="STROKE" :stroke="state.color" opacity=".22" />
      <circle :cx="MID" :cy="MID" :r="R" :stroke-width="STROKE" :stroke="state.color" :stroke-dasharray="`${fraction * LENGTH} ${LENGTH}`" class="transition-[stroke-dasharray,stroke] duration-400" />
      <!-- the band of the header around it separates it from the arc, whatever the color -->
      <g :transform="`rotate(${stopAngle} ${MID} ${MID})`">
        <line :x1="MID + R - STROKE / 2 - 1" :x2="SIZE" :y1="MID" :y2="MID" stroke="var(--shell)" stroke-width="6" />
        <line :x1="MID + R - STROKE / 2 - 1" :x2="SIZE" :y1="MID" :y2="MID" stroke="var(--ink)" stroke-width="3" />
      </g>
    </svg>
    <span class="leading-tight tabular-nums max-sm:sr-only">
      <span class="block">{{ t.shell.quota.label }}</span>
      <span class="block text-ink" :class="{ 'font-semibold': state.text }">{{ label }}<template v-if="state.text"> · {{ state.text }}</template></span>
    </span>
  </div>
</template>
