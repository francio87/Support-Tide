import { ref } from 'vue'
import type { Backfill } from '@/api/types'
import { t } from '@/i18n'
import { fmtDate, fmtInt } from '@/lib/format'

/** The "Import history" window: null = closed, otherwise the suggested day ('' = none, the user picks it). */
export const backfillDialog = ref<string | null>(null)

/** How much of the replies has been read; undefined for the ticket list, whose total is not known. */
export const backfillFraction = ({ step, done, total }: Backfill) =>
  (step === 2 && done !== null && total ? Math.min(1, done / total) : undefined)

/** "3m 20s", "1h 05m" */
function duration(seconds: number) {
  const pad = (n: number) => String(n).padStart(2, '0')
  const [h, m, s] = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, Math.floor(seconds) % 60]
  return h ? `${h}h ${pad(m)}m` : m ? `${m}m ${pad(s)}s` : `${s}s`
}

/** Progress or result of an import, on one line. '' if there is nothing to say: just started. */
export function backfillText(job: Backfill): string {
  const { step, done, total, day, seconds_left, result, error } = job
  if (error) return error
  if (result) {
    const added = t.importing.added(result.tickets, result.replies)
    if (result.checked === null || result.verified === null) return added
    return t.importing.done(result.checked, result.tickets || result.replies ? added : null, result.verified)
  }
  if (done === null) return ''
  if (step === 2 && !done) return t.importing.toRead(total ?? 0)
  const fraction = backfillFraction(job)
  return [
    fraction === undefined ? t.importing.tickets(done) : `${fmtInt(done)}/${fmtInt(total!)} ${Math.floor(fraction * 100)}%`,
    day && fmtDate(day),
    seconds_left !== null && t.importing.left(duration(seconds_left)),
  ].filter(Boolean).join(' · ')
}
