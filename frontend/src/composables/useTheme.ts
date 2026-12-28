import { computed, reactive, ref, watch } from 'vue'
import { loadJSON, saveJSON } from '@/lib/storage'

export type ThemePref = 'system' | 'light' | 'dark'
type Mode = 'light' | 'dark'
/** The first of each is the default. The colors are in style.css, the names in i18n. */
export const THEMES = { light: ['slate', 'mist', 'paper'], dark: ['slate', 'deep', 'lighthouse'] } as const
export type ThemeName = (typeof THEMES)[Mode][number]

const media = matchMedia('(prefers-color-scheme: dark)')
const systemDark = ref(media.matches)
media.addEventListener('change', (e) => { systemDark.value = e.matches })

const stored = loadJSON<string>('support-tide.theme', 'system')
export const themePref = ref<ThemePref>(stored === 'light' || stored === 'dark' ? stored : 'system')

const saved = loadJSON<Partial<Record<Mode, unknown>> | null>('support-tide.themes', {})
const known = (mode: Mode): ThemeName => THEMES[mode].find((name) => name === saved?.[mode]) ?? THEMES[mode][0]
/** The theme used when the page is light, and the one used when it is dark. */
export const chosen = reactive<Record<Mode, ThemeName>>({ light: known('light'), dark: known('dark') })
watch(chosen, (v) => saveJSON('support-tide.themes', v))

/** With Auto, a theme of the other group would not be seen: it is shown until the picker closes. */
const preview = ref<Mode | null>(null)
export const endPreview = () => { preview.value = null }
watch(themePref, (v) => { endPreview(); saveJSON('support-tide.theme', v) }, { flush: 'sync' })

const wanted = computed<Mode>(() => (themePref.value === 'system' ? (systemDark.value ? 'dark' : 'light') : themePref.value))
/** What the page looks like now. */
export const shown = computed(() => preview.value ?? wanted.value)
export const previewing = computed(() => shown.value !== wanted.value)

export function chooseTheme(mode: Mode, name: ThemeName) {
  chosen[mode] = name
  if (themePref.value === 'system') preview.value = mode
  else themePref.value = mode
}
export const switchMode = () => { themePref.value = shown.value === 'dark' ? 'light' : 'dark' }

const theme = computed(() => `${shown.value}-${chosen[shown.value]}`)
watch(theme, (v) => { document.documentElement.dataset.theme = v }, { immediate: true, flush: 'sync' })

/** Colors of the current theme as hex values, for ECharts (the canvas cannot read CSS variables). */
export const tokens = computed(() => {
  void theme.value // recomputes when the theme changes
  const css = getComputedStyle(document.documentElement)
  const v = (name: string) => css.getPropertyValue(`--${name}`).trim()
  return {
    surface: v('surface'), ink: v('ink'), ink2: v('ink-2'), accent: v('accent'), grid: v('grid'), axis: v('axis'), others: v('others'),
    new: v('new'), old: v('old'),
    series: [1, 2, 3, 4, 5, 6, 7, 8].map((n) => v(`series-${n}`)),
  }
})
export type Tokens = typeof tokens.value
