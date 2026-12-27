<script setup lang="ts">
/* Notice about a period that starts before the verified data, with the button to import it.
   Some tickets may already be there before that day: we do not know if they all are. */
import { computed } from 'vue'
import { useStatus } from '@/api/queries'
import { backfillDialog } from '@/composables/useBackfill'
import { isAdmin } from '@/composables/useSession'
import { t } from '@/i18n'
import { fmtDate } from '@/lib/format'

const props = defineProps<{ /** first and last day of the period on screen */ from: string; to: string }>()
const { data: status } = useStatus()
const since = computed(() => status.value?.complete_since ?? null)
/** Freshdesk no longer lists archived tickets: before that day an import would not complete the data. */
const canImport = computed(() => Boolean(isAdmin.value && status.value?.configured && since.value && status.value.backfill_earliest < since.value))
</script>
<template>
  <div v-if="since && props.from < since" class="flex flex-wrap items-center gap-x-6 gap-y-3 rounded-card bg-fill px-5 py-3.5">
    <p class="min-w-0 flex-1 basis-60"><b class="font-semibold">{{ t.shell.incomplete.since(fmtDate(since)) }}</b> {{ since > props.to ? t.shell.incomplete.whole : t.shell.incomplete.partial }}</p>
    <button v-if="canImport" type="button" class="btn" aria-haspopup="dialog" @click="backfillDialog = props.from">{{ status?.backfill?.running ? t.backfill.inProgress : t.backfill.title }}</button>
  </div>
</template>
