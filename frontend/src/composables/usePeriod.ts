import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { granularityOf, parsePeriod, resolvePeriod, type PeriodState } from '@/lib/period'
import { today } from './useNow'
import { patchQuery } from './useQueryPatch'

/** Chosen period, read and written only in the URL (?period&from&to). Without parameters it is today. */
export function usePeriod() {
  const route = useRoute()
  const state = computed(() => parsePeriod(route.query, today.value))
  const range = computed(() => resolvePeriod(state.value, today.value))
  const granularity = computed(() => granularityOf(state.value.unit, range.value))
  const set = (s: PeriodState) => patchQuery({
    period: s.unit === 'day' && !s.from ? undefined : s.unit, from: s.from ?? undefined, to: s.to ?? undefined,
  })
  return { state, range, granularity, set }
}
