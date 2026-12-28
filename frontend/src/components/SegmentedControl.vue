<script setup lang="ts" generic="T extends string">
/* Single choice among a few options (native radios: arrow keys and screen readers work by themselves). */
import { useId } from 'vue'
defineProps<{ label: string; options: { value: T; label: string; /** instead of label on a phone */ short?: string }[] }>()
const model = defineModel<T>({ required: true })
const name = useId()
</script>
<template>
  <div role="radiogroup" :aria-label="label" class="inline-flex max-w-full flex-wrap gap-0.5 rounded-control bg-fill p-0.5">
    <label v-for="o in options" :key="o.value"
      class="relative flex h-8 items-center rounded-[7px] px-3 whitespace-nowrap max-sm:px-2.5 text-ink-2 hover:text-ink has-checked:bg-raised has-checked:font-medium has-checked:text-raised-ink has-checked:shadow-[0_1px_3px_rgba(0,0,0,.14)] has-focus-visible:outline-2 has-focus-visible:-outline-offset-2 has-focus-visible:outline-accent">
      <input v-model="model" type="radio" class="absolute inset-0 cursor-pointer appearance-none outline-none" :name :value="o.value" />
      <template v-if="o.short"><span class="max-sm:hidden">{{ o.label }}</span><span class="sm:hidden">{{ o.short }}</span></template>
      <template v-else>{{ o.label }}</template>
    </label>
  </div>
</template>
