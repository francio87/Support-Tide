<script setup lang="ts">
/* Auto, light or dark, and which theme to use for each. Every choice is applied at once: the page behind is the preview. */
import { useId } from 'vue'
import { chooseTheme, chosen, previewing, shown, themePref, THEMES } from '@/composables/useTheme'
import { t } from '@/i18n'
import SegmentedControl from './SegmentedControl.vue'

const id = useId()
const MODES = ['light', 'dark'] as const
const OPTIONS = (['system', ...MODES] as const).map((value) => ({ value, label: t.shell.themes[value] }))
</script>
<template>
  <div class="flex flex-col gap-4">
    <SegmentedControl v-model="themePref" class="w-full *:flex-1 *:justify-center" :label="t.shell.theme" :options="OPTIONS" />
    <fieldset v-for="mode in MODES" :key="mode">
      <legend class="mb-1.5 flex w-full items-baseline justify-between text-caption text-ink-2">{{ t.shell.themes[mode] }}<span v-if="shown === mode">{{ t.shell.themeInUse }}</span></legend>
      <div class="grid grid-cols-3 gap-2">
        <label v-for="name in THEMES[mode]" :key="name" class="group relative text-center text-caption">
          <!-- click and not change: with Auto, the one already chosen can still be shown -->
          <input type="radio" class="absolute inset-0 z-1 cursor-pointer appearance-none outline-none" :name="id + mode" :value="name" :checked="chosen[mode] === name" @click="chooseTheme(mode, name)" />
          <span class="block overflow-hidden rounded-control outline-1 outline-line forced-color-adjust-none group-hover:outline-axis group-has-checked:outline-2 group-has-checked:outline-offset-2 group-has-focus-visible:outline-4 group-has-focus-visible:outline-accent"
            :class="shown === mode ? 'group-has-checked:outline-accent' : 'group-has-checked:outline-ink-2'">
            <!-- a small dashboard: data-theme gives it the colors of its own theme -->
            <svg viewBox="0 0 96 60" class="block w-full" :data-theme="`${mode}-${name}`" aria-hidden="true">
              <path d="M0 0h97v61H0z" fill="var(--page)" /><path d="M0 0h97v9H25v52H0z" fill="var(--shell)" />
              <circle cx="6" cy="4.5" r="2" fill="var(--accent)" />
              <path d="M12 4.5h10" stroke="var(--ink)" stroke-width="2" />
              <path d="M5 16h14M5 22h11M5 28h13M5 34h9" stroke="var(--ink-2)" stroke-width="2" />
              <path d="M30 14h60v14H30zM30 32h60v24H30z" fill="var(--surface)" />
              <path d="M34 21h9M54 21h9M74 21h7" stroke="var(--ink)" stroke-width="6" />
              <path d="M34 38h22M34 44.5h10M34 51h15" stroke="var(--new)" stroke-width="4" /><path d="M57 38h26M45 44.5h30M50 51h12" stroke="var(--old)" stroke-width="4" />
            </svg>
          </span>
          <span class="mt-1.5 block text-ink-2 group-has-checked:font-medium group-has-checked:text-ink">{{ t.shell.themeNames[name] }}</span>
        </label>
      </div>
    </fieldset>
    <p v-if="themePref === 'system'" class="text-caption text-ink-2" aria-live="polite">{{ previewing ? t.shell.themePreview(t.shell.themeNames[chosen[shown]], shown === 'dark') : t.shell.themeAuto }}</p>
  </div>
</template>
