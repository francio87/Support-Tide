<script lang="ts">
import { computed, ref, shallowRef } from 'vue'
import { reloadIfUpdated } from '@/lib/update'

/** ECharts is two thirds of the code: it is downloaded on its own, so numbers and tables do not wait for it. */
const VChart = shallowRef<typeof import('./echarts').default>()
const missing = ref(false)
import('./echarts').then((file) => { VChart.value = file.default }, () => {
  missing.value = true // like a page that does not load, see router.ts
  void reloadIfUpdated()
})
</script>
<script setup lang="ts">
/* ECharts chart with theme, states (loading, error, empty) and reduced motion.
   `select` carries the parameters of the ECharts click: always offer an equivalent keyboard control too. */
import type { ECElementEvent, EChartsOption } from 'echarts'
import { tokens } from '@/composables/useTheme'
import { t } from '@/i18n'
import { chartTheme } from './theme'

const props = withDefaults(defineProps<{
  option: EChartsOption
  /** description for screen readers: what the chart shows */
  label: string
  height?: number
  /** first load, no data to show */
  loading?: boolean
  /** update in progress, the previous data stays visible */
  busy?: boolean
  error?: string | null
  empty?: boolean
  emptyText?: string
}>(), { height: 280, emptyText: t.activity.chartEmpty })
defineEmits<{ select: [event: ECElementEvent] }>()

const calm = matchMedia('(prefers-reduced-motion: reduce)').matches
const option = computed<EChartsOption>(() => ({
  animation: !calm, animationDuration: 300, animationDurationUpdate: 300, ...props.option,
  // on narrow screens the legend scrolls instead of wrapping over the chart (ECharts does not accept this from the theme)
  legend: props.option.legend && { type: 'scroll', ...props.option.legend } as EChartsOption['legend'],
}))
const theme = computed(() => chartTheme(tokens.value))
const message = computed(() => (props.error ? props.error : props.loading ? t.activity.loading : props.empty ? props.emptyText
  : missing.value ? t.shell.pageNotLoaded : VChart.value ? null : t.activity.loading))
</script>

<template>
  <div :style="{ height: `${height}px` }" :class="{ busy }">
    <p v-if="message" class="flex h-full items-center justify-center px-4 text-center text-ink-2">{{ message }}</p>
    <component :is="VChart" v-else :option :theme autoresize role="img" :aria-label="label" @click="(e: ECElementEvent) => $emit('select', e)" />
  </div>
</template>
