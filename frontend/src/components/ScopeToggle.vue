<script setup lang="ts">
/* With no agents selected everyone is shown: there is nothing to choose. */
import { scope } from '@/composables/useScope'
import { selected } from '@/composables/useSelection'
import { t } from '@/i18n'
import SegmentedControl from './SegmentedControl.vue'
</script>
<template>
  <SegmentedControl v-if="selected.length" v-model="scope" :label="t.activity.scope" :options="[{ value: 'selected', label: t.activity.selectedAgents }, { value: 'all', label: t.activity.allAgents, short: t.waiting.all }]" />
</template>
