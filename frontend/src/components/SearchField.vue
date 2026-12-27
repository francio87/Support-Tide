<script setup lang="ts">
/* Search field with its icon. The width is given by the class. */
import AppIcon from './AppIcon.vue'
defineProps<{ label: string; placeholder: string }>()
const model = defineModel<string>({ required: true })
</script>
<template>
  <div class="relative">
    <AppIcon name="search" class="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-ink-2" />
    <input v-model="model" type="search" class="field w-full pl-9 text-ellipsis" :placeholder :aria-label="label" />
  </div>
</template>
