<script setup lang="ts">
import { t } from '@/i18n'
type Tag = keyof typeof t.tags
/* Label of a worked ticket; `colleague` adds the colleague's name. */
defineProps<{ kind: Tag; colleague?: string | null }>()
const COLORS: Partial<Record<Tag, string>> = { new: 'var(--new)', old: 'var(--old)' }
</script>
<template>
  <span class="inline-flex items-center gap-1.5 rounded-full bg-fill px-2.5 py-0.5 text-caption font-medium whitespace-nowrap">
    <span v-if="COLORS[kind]" class="size-2 rounded-full" :style="{ background: COLORS[kind] }" />
    {{ t.tags[kind] }}<template v-if="colleague">: {{ colleague }}</template>
  </span>
</template>
