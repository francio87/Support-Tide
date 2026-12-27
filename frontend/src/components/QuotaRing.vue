<script setup lang="ts">
/* API quota: arc = requests left, notch = threshold of the reserve. Four states: normal, slowed down, paused, refused by Freshdesk. */
import { computed } from 'vue'
import { t } from '@/i18n'
import { fmtInt, fmtTime } from '@/lib/format'
import type { ApiQuota } from '@/api/types'
const props = defineProps<{ quota: ApiQuota }>()

const SIZE = 24, STROKE = 4, MID = SIZE / 2, R = (SIZE - STROKE) / 2, LENGTH = 2 * Math.PI * R
const clamp = (n: number) => Math.max(0, Math.min(1, n))
const fraction = computed(() => clamp(props.quota.remaining / props.quota.total))
const reserveAngle = computed(() => 360 * clamp(props.quota.reserve / props.quota.total))

const state = computed(() => {
  const q = props.quota
  // a refusal of the import counts too: it is the same account
  const refused = q.refused ? q.paused_until : q.import?.refused ? q.import.paused_until : null
  if (refused) return { color: 'var(--critical)', text: t.shell.quota.refusedUntil(fmtTime(refused)) }
  if (q.paused_until) return { color: 'var(--critical)', text: t.shell.quota.pausedUntil(fmtTime(q.paused_until)) }
  if (q.slow_interval) return { color: 'var(--warning)', text: t.shell.quota.slowed }
  return { color: 'var(--accent)', text: '' }
})
const label = computed(() => `${fmtInt(props.quota.remaining)}/${fmtInt(props.quota.total)}`)
const tip = computed(() => {
  const q = props.quota
  return [
    t.shell.quota.available(q.window_end ? fmtTime(q.window_end) : ''),
    q.window_seconds ? t.shell.quota.limit(t.shell.quota.rate(q.total, q.window_seconds)) : '',
    t.shell.quota.reserve(Math.round(q.reserve * 100 / q.total), q.reserve),
    q.slow_interval ? t.shell.quota.interval(Math.round(q.slow_interval)) : '',
    t.shell.quota.notch,
    q.observed_at ? t.shell.quota.readAt(fmtTime(q.observed_at)) : '',
  ].filter(Boolean).join('\n')
})
</script>
<template>
  <div tabindex="0" role="meter" aria-valuemin="0" :aria-valuemax="quota.total" :aria-valuenow="quota.remaining"
    :aria-label="t.shell.quota.meter(label, state.text, quota.reserve)" :data-tip="tip"
    class="flex items-center gap-2 rounded-control text-caption text-ink-2">
    <svg :width="SIZE" :height="SIZE" :viewBox="`0 0 ${SIZE} ${SIZE}`" fill="none" class="shrink-0 -rotate-90 forced-color-adjust-none" aria-hidden="true">
      <circle :cx="MID" :cy="MID" :r="R" :stroke-width="STROKE" :stroke="state.color" opacity=".22" />
      <circle :cx="MID" :cy="MID" :r="R" :stroke-width="STROKE" :stroke="state.color" :stroke-dasharray="`${fraction * LENGTH} ${LENGTH}`" class="transition-[stroke-dasharray,stroke] duration-400" />
      <line :x1="SIZE - STROKE - 1" :x2="SIZE" :y1="MID" :y2="MID" stroke="var(--ink)" stroke-width="1.5" :transform="`rotate(${reserveAngle} ${MID} ${MID})`" />
    </svg>
    <span class="leading-tight tabular-nums max-sm:sr-only">
      <span class="block">{{ t.shell.quota.label }}</span>
      <span class="block text-ink" :class="{ 'font-semibold': state.text }">{{ label }}<template v-if="state.text"> · {{ state.text }}</template></span>
    </span>
  </div>
</template>
