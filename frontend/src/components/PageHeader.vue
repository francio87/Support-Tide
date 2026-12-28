<script setup lang="ts">
/* Page title, with a line of explanation, a smaller one for the details and actions on the right (default slot). */
defineProps<{ title: string; sub?: string; note?: string }>()
</script>
<template>
  <header class="mb-6 flex flex-wrap items-end justify-between gap-4">
    <div class="max-w-2xl">
      <h1 class="text-title font-semibold">{{ title }}</h1>
      <p v-if="sub" class="mt-1 text-ink-2">{{ sub }}</p>
      <p v-if="note" class="mt-0.5 text-caption text-ink-2">{{ note }}</p>
    </div>
    <slot />
  </header>
</template>
