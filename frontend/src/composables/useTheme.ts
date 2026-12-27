import { computed, ref, watch } from 'vue'
import { loadJSON, saveJSON } from '@/lib/storage'

export type ThemePref = 'system' | 'light' | 'dark'

const media = matchMedia('(prefers-color-scheme: dark)')
const systemDark = ref(media.matches)
media.addEventListener('change', (e) => { systemDark.value = e.matches })

const stored = loadJSON<string>('fd.theme', 'system')
export const themePref = ref<ThemePref>(stored === 'light' || stored === 'dark' ? stored : 'system')
watch(themePref, (v) => saveJSON('fd.theme', v))

const dark = computed(() => (themePref.value === 'system' ? systemDark.value : themePref.value === 'dark'))
watch(dark, (v) => { document.documentElement.dataset.theme = v ? 'dark' : 'light' }, { immediate: true, flush: 'sync' })

/** Colors of the current theme as hex values, for ECharts (the canvas cannot read CSS variables). */
export const tokens = computed(() => {
  void dark.value // recomputes when the theme changes
  const css = getComputedStyle(document.documentElement)
  const v = (name: string) => css.getPropertyValue(`--${name}`).trim()
  return {
    surface: v('surface'), ink: v('ink'), ink2: v('ink-2'), accent: v('accent'), grid: v('grid'), axis: v('axis'), others: v('others'),
    new: v('new'), old: v('old'),
    series: [1, 2, 3, 4, 5, 6, 7, 8].map((n) => v(`series-${n}`)),
  }
})
export type Tokens = typeof tokens.value
