<script setup lang="ts">
/* Import history: choosing the day, progress, stopping, result. Closing it does not stop the import. */
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref, useTemplateRef, watch } from 'vue'
import { useStartBackfill, useStatus, useStopBackfill } from '@/api/queries'
import { backfillDialog, backfillFraction, backfillText } from '@/composables/useBackfill'
import { t } from '@/i18n'
import { fmtDate, fmtTime, isoDay, parseDay } from '@/lib/format'
import AppIcon from './AppIcon.vue'

const client = useQueryClient()
const { data: status } = useStatus((s) => (!s?.backfill?.running ? 30_000 : backfillDialog.value === null ? 5000 : 2000))
const start = useStartBackfill()
const stop = useStopBackfill()
const job = computed(() => status.value?.backfill ?? null)
const running = computed(() => job.value?.running ?? false)
const stopping = computed(() => job.value?.stopping || stop.isPending.value)
const quota = computed(() => {
  const q = status.value?.api_quota?.import
  if (q?.paused_until && q.refused) return t.backfill.quotaRefused(fmtTime(q.paused_until))
  if (q?.paused_until) return t.backfill.quotaPaused(fmtTime(q.paused_until))
  return q?.slow_interval ? t.backfill.quotaSlowed : ''
})

const earliest = computed(() => status.value?.backfill_earliest ?? '')
const max = computed(() => {
  const since = status.value?.complete_since
  if (!since) return ''
  const d = parseDay(since)
  d.setDate(d.getDate() - 1)
  return isoDay(d)
})
const from = ref('')
/** A stopped or failed import only picks up where it left off with the same date. */
const unfinished = computed(() => {
  const b = job.value
  return b && !b.running && b.outcome !== 'done' && b.from && b.from <= max.value ? b.from : null
})
/** The first allowed day moves on every day: an import to resume may have started before it. */
const min = computed(() => (unfinished.value && unfinished.value < earliest.value ? unfinished.value : earliest.value))
/** Freshdesk lists nothing older: there is nothing left to import. */
const nothingLeft = computed(() => Boolean(max.value && max.value < min.value))

const dialog = useTemplateRef('dialog')
/** The "completed" result only matters to those who saw the import running. */
const completed = ref(false)
watch(backfillDialog, (day) => {
  if (day === null) return
  completed.value = false
  start.reset()
  stop.reset()
  from.value = unfinished.value ?? (!day ? '' : day < min.value ? min.value : day > max.value ? max.value : day)
  dialog.value?.showModal()
  void client.invalidateQueries({ queryKey: ['status'] })
})
watch(running, (now, before) => {
  if (now || !before) return
  completed.value = job.value?.outcome === 'done'
  if (unfinished.value) from.value = unfinished.value
  void client.invalidateQueries() // past days do not refresh by themselves
})
const error = computed(() => (start.error.value ?? stop.error.value)?.message)
</script>

<template>
  <dialog ref="dialog" aria-labelledby="backfill-title" class="m-auto w-[min(30rem,calc(100vw-2rem))] rounded-card bg-surface p-6 text-ink shadow-xl max-sm:p-5" @close="backfillDialog = null" @click.self="dialog?.close()">
    <h2 id="backfill-title" class="text-lead font-semibold">{{ t.backfill.title }}</h2>

    <template v-if="running && job">
      <p class="mt-1 text-ink-2">{{ t.backfill.running(job.from ? fmtDate(job.from) : '') }}</p>
      <p id="backfill-step" class="mt-5 font-medium">{{ stopping ? t.backfill.stopping : t.backfill.steps[job.step] }}</p>
      <!-- without a total the bar keeps moving: Freshdesk does not say how many tickets there are -->
      <progress class="progress mt-2" aria-labelledby="backfill-step" :value="backfillFraction(job)" max="1" />
      <p class="mt-2 min-h-5 text-caption text-ink-2 tabular-nums">{{ backfillText(job) }}</p>
      <p v-if="quota && !stopping" class="mt-1 text-caption text-ink-2">{{ quota }}</p>
      <p v-if="!job.own" class="mt-3 text-caption text-ink-2">{{ t.backfill.notOurs }}</p>
    </template>

    <template v-else-if="completed && job">
      <p class="mt-3" role="status"><b class="font-semibold">{{ t.backfill.completed }}</b> {{ backfillText(job) }}.</p>
    </template>

    <p v-else-if="nothingLeft && status?.complete_since" class="mt-3">{{ t.backfill.nothingLeft(fmtDate(status.complete_since)) }}</p>

    <form v-else id="backfill-form" @submit.prevent="start.mutate(from)">
      <p v-if="unfinished && job" class="mt-3 rounded-control px-3 py-2 wrap-anywhere" :class="job.outcome === 'error' ? 'bg-danger-bg text-danger-ink' : 'bg-fill'" role="status">
        {{ job.outcome === 'error' ? t.backfill.failed(backfillText(job)) : t.backfill.stopped }}
        {{ t.backfill.resumes }}
      </p>
      <p v-if="status?.complete_since" class="mt-3">{{ t.backfill.verifiedSince }} <b class="font-semibold">{{ fmtDate(status.complete_since) }}</b>{{ t.backfill.chooseEarlier }}</p>
      <label class="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1.5">{{ t.backfill.from }}
        <input v-model="from" type="date" class="field" required :min :max /></label>
      <p class="mt-3 text-ink-2">{{ t.backfill.hint }}</p>
      <p v-if="earliest" class="mt-2 text-caption text-ink-2">{{ t.backfill.earliest(fmtDate(earliest)) }}</p>
    </form>

    <p v-if="error" class="mt-3 text-caption text-danger-ink" role="alert">{{ error }}</p>
    <div class="mt-6 flex justify-end gap-2">
      <!-- while it runs the main button is Close: whoever presses without reading must not stop the import -->
      <button type="button" class="btn" :class="{ 'btn-primary': running }" @click="dialog?.close()"><AppIcon v-if="running" name="close" />{{ t.backfill.close }}</button>
      <button v-if="running" type="button" class="btn" :disabled="stopping || !job?.own" @click="stop.mutate()"><AppIcon name="stop" />{{ t.backfill.stop }}</button>
      <button v-else-if="!completed && !nothingLeft" form="backfill-form" class="btn btn-primary" :disabled="start.isPending.value">{{ unfinished === from ? t.backfill.resume : t.backfill.start }}</button>
    </div>
  </dialog>
</template>
