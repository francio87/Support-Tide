<script setup lang="ts">
/* Name of the agent with their color and the link to their page, on the same period if the URL has one. */
import { RouterLink, useRoute } from 'vue-router'
import { agentColor, selected } from '@/composables/useSelection'
defineProps<{ id: number; name: string; /** the whole row is clickable: the container must be `relative` */ stretch?: boolean }>()
const route = useRoute()
</script>
<template>
  <span class="inline-flex max-w-full min-w-0 items-center gap-2">
    <!-- with a selection everyone keeps the space, so the names start at the same point -->
    <span v-if="selected.length" class="swatch" :class="{ invisible: !selected.includes(id) }" :style="{ background: agentColor(id) }" />
    <RouterLink :to="{ path: `/agent/${id}`, query: { period: route.query.period, from: route.query.from, to: route.query.to } }"
      class="truncate underline-offset-3 hover:underline" :class="{ 'after:absolute after:inset-0': stretch }">{{ name }}</RouterLink>
  </span>
</template>
