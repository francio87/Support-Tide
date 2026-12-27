<script setup lang="ts">
/* Highlighted number. Goes inside a container with class `stat-row`. Default slot: instead of `sub`, when more than a text is needed. */
import AppIcon from './AppIcon.vue'
import InfoTip from './InfoTip.vue'
import { RouterLink, type RouteLocationRaw } from 'vue-router'
defineProps<{
  label: string
  /** already formatted with fmtInt / fmtDec / fmtDays */
  value: string
  sub?: string
  /** change from the previous period, from fmtDelta */
  delta?: string
  to?: RouteLocationRaw
  tip?: string
  color?: string
  /** something that needs attention */
  alert?: boolean
}>()
</script>
<template>
  <div class="relative p-5 max-sm:p-4" :class="{ 'hover:bg-fill': to }">
    <div class="flex items-center gap-2 text-ink-2">
      <span v-if="color" class="swatch" :style="{ background: color }" />
      <component :is="to ? RouterLink : 'span'" v-bind="to ? { to } : {}" :class="{ 'after:absolute after:inset-0': to }">{{ label }}</component>
      <AppIcon v-if="to" name="arrow" :size="14" />
      <InfoTip v-if="tip" :text="tip" class="z-1" />
    </div>
    <div class="mt-1.5 flex flex-wrap items-baseline gap-x-3">
      <span class="text-figure font-semibold" :class="{ 'text-danger-ink': alert }">{{ value }}</span>
      <span v-if="delta" class="text-body text-ink-2">{{ delta }}</span>
    </div>
    <p v-if="sub || $slots.default" class="mt-0.5 text-caption text-ink-2"><slot>{{ sub }}</slot></p>
  </div>
</template>
