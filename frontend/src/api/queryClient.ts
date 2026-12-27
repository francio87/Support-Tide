import { MutationCache, QueryCache, QueryClient } from '@tanstack/vue-query'
import { reactive } from 'vue'
import { loadMe } from '@/composables/useSession'
import { ApiError } from './client'

/** Errors to show in the banner, one per endpoint; they go away at the first successful reply. */
export const errors = reactive<Record<string, string>>({})

const report = (key: string, meta: Record<string, unknown> | undefined, e: Error) => {
  // session over: back to the sign-in page (AuthGate.vue). First we ask again who is signed in: turning on 2FA or changing password
  // replaces the session, and a reply sent a moment earlier would wipe the recovery codes just shown
  if (e instanceof ApiError && e.status === 401) loadMe().catch(() => {})
  else if (meta?.label) errors[key] = `${meta.label}: ${e.message}` // without a label the page shows it next to the button
}

export const queryClient = new QueryClient({
  queryCache: new QueryCache({
    onError: (e, q) => report(String(q.queryKey[0]), q.meta, e),
    onSuccess: (_d, q) => { delete errors[String(q.queryKey[0])] },
  }),
  mutationCache: new MutationCache({
    onError: (e, _v, _c, m) => report('write', m.meta, e),
    onSuccess: () => { delete errors.write },
  }),
  defaultOptions: {
    // "always": the server is often on localhost, reachable even without a network
    queries: { networkMode: 'always', retry: (failures, e) => failures < 1 && !(e instanceof ApiError && e.status === 401) },
    mutations: { networkMode: 'always' },
  },
})

// After changing filter or page the error is about data no longer shown, and a reply already in the cache does not go through onSuccess.
const cache = queryClient.getQueryCache()
cache.subscribe(({ type, query }) => {
  if (type !== 'observerRemoved') return
  const key = String(query.queryKey[0])
  if (!cache.findAll({ queryKey: [key], type: 'active' }).some((q) => q.state.status === 'error')) delete errors[key]
})
