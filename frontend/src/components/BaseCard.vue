<script setup lang="ts">
/* Card with title, subtitle, explanation ⓘ and actions on the right (slot `actions`). */
import InfoTip from './InfoTip.vue'
defineProps<{ title: string; sub?: string; tip?: string }>()
</script>
<template>
  <section class="card min-w-0 p-5 max-sm:p-4" :aria-label="title">
    <header class="mb-4 flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
      <div>
        <h2 class="flex items-center gap-2 text-lead font-semibold">{{ title }}<InfoTip v-if="tip" :text="tip" /></h2>
        <p v-if="sub" class="text-body text-ink-2">{{ sub }}</p>
      </div>
      <slot name="actions" />
    </header>
    <slot />
  </section>
</template>
