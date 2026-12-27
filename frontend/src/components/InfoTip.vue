<script setup lang="ts">
/* ⓘ with an explanation, by mouse, touch and keyboard. For a tooltip on other elements the `data-tip` attribute is enough. */
import { t } from '@/i18n'
defineProps<{ text: string }>()
</script>
<template>
  <button type="button" :data-tip="text" :aria-label="t.activity.explanation(text)"
    class="relative inline-flex size-4 shrink-0 cursor-help items-center justify-center rounded-full border border-axis text-[10px] leading-none font-semibold text-ink-2 after:absolute after:-inset-1.5 hover:border-ink hover:text-ink">i</button>
</template>
