<script setup lang="ts">
import { t } from '@/i18n'
/* Opens the ticket in Freshdesk in a new tab. */
defineProps<{ id: number; url: string; subject: string }>()
</script>
<template>
  <a :href="url" target="_blank" rel="noopener noreferrer" class="group inline-block" :title="t.agent.link.open(id)">
    <span class="mr-1 font-medium underline-offset-3 group-hover:underline">{{ subject || t.agent.link.noSubject }}</span>{{ ' ' }}<!-- without the space the number would stick to the last word, and neither could go to a new line -->
    <span class="text-caption whitespace-nowrap text-ink-2 tabular-nums">#{{ id }}</span>
  </a>
</template>
