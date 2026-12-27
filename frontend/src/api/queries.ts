/* One composable per endpoint. The parameters are a function, so the query follows the filters;
   if the function returns null the query is suspended. During an update `data` stays the previous one
   (`isPlaceholderData` = true). No polling while the page is hidden: that is the default of vue-query. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'
import { today } from '@/composables/useNow'
import { t } from '@/i18n'
import { api, queryString, type Params } from './client'
import type {
  Agent, Calendar, DayKind, FoundAgents, Global, Granularity, Group, Handovers, Heatmap, LongTickets, Metric, NewPassword, SettingChanges, Settings, Status, Today, User,
  Waiting, Work, WorkTickets,
} from './types'

const MINUTE = 60_000
type Range = { from: string; to: string }
/** agents missing = everyone */
type Scoped = { agents?: number[] }
type PeriodParams = Range & Scoped & { granularity: Granularity; metric: Metric }

function useGet<T>(endpoint: string, label: string, params: () => Params | null = () => ({}), poll: (data?: T) => number | false = () => false) {
  const current = computed(params)
  return useQuery({
    queryKey: [endpoint, current],
    queryFn: ({ signal }) => api<T>(`api/${endpoint}${queryString(current.value ?? {})}`, { signal }),
    enabled: computed(() => current.value !== null),
    refetchInterval: (query) => poll(query.state.data),
    // coming back to the page asks again only what the timer would have asked by now, the rest after 5 minutes
    staleTime: (query) => poll(query.state.data) || 5 * MINUTE,
    placeholderData: keepPreviousData,
    shallow: true, // the answers are only read: no proxy around every row
    meta: { label },
  })
}

/** One minute only if the range reaches today: past days do not change. */
const pollIfToday = (to: string | null | undefined) => (!to || to >= today.value ? MINUTE : false)

export const useStatus = (poll: (data?: Status) => number = (s) => (s?.syncing ? 2000 : MINUTE / 2)) => useGet<Status>('status', t.queries.status, undefined, poll)
export const useAgents = () => useGet<Agent[]>('agents', t.queries.agents, undefined, () => 5 * MINUTE)
export const useGroups = () => useGet<Group[]>('groups', t.queries.groups)

/** date missing = today */
export const useToday = (p: () => (Scoped & { date?: string | null }) | null) =>
  useGet<Today>('today', t.queries.today, p, () => pollIfToday(p()?.date))
export const useWork = (p: () => Range & Scoped & { granularity: Granularity }) =>
  useGet<Work>('work', t.queries.work, p, () => pollIfToday(p().to))
export const useWorkTickets = (p: () => (Range & { agent: number }) | null) =>
  useGet<WorkTickets>('work/tickets', t.queries.workTickets, p, () => pollIfToday(p()?.to))
export const useLongTickets = (p: () => Range & Scoped) =>
  useGet<LongTickets>('work/long', t.queries.longTickets, p, () => pollIfToday(p().to))
export const useHandovers = (p: () => Range) => useGet<Handovers>('handovers', t.queries.handovers, p, () => pollIfToday(p().to))
export const useHeatmap = (p: () => (Range & Scoped & { metric: Metric | 'created' }) | null) =>
  useGet<Heatmap>('heatmap', t.queries.heatmap, p, () => pollIfToday(p()?.to))
export const useGlobal = (p: () => PeriodParams | null) =>
  useGet<Global>('global', t.queries.global, p, () => pollIfToday(p()?.to))
export const useWaiting = () => useGet<Waiting>('waiting', t.queries.waiting, undefined, () => MINUTE)
export const useCalendar = (year: () => number) => useGet<Calendar>('calendar', t.queries.calendar, () => ({ year: year() }))

/** active: only an administrator can read users and settings */
export const useUsers = (active: () => boolean) => useGet<User[]>('users', t.queries.users, () => (active() ? {} : null))
export const useSettings = (active: () => boolean) => useGet<Settings>('settings', t.queries.settings, () => (active() ? {} : null))

/** Address to download the CSV of the period. */
export const exportUrl = (p: PeriodParams) => `api/export.csv${queryString(p)}`

/** Creates (without id) or updates a group. */
export function useSaveGroup() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, ...body }: { id?: number; name?: string; ids?: number[] }) =>
      api<Group>(id === undefined ? 'api/groups' : `api/groups/${id}`, { method: id === undefined ? 'POST' : 'PUT', body }),
    onSettled: () => client.invalidateQueries({ queryKey: ['groups'] }),
    meta: { label: t.queries.groupNotSaved },
  })
}
export function useDeleteGroup() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => api<unknown>(`api/groups/${id}`, { method: 'DELETE' }),
    onSettled: () => client.invalidateQueries({ queryKey: ['groups'] }),
    meta: { label: t.queries.groupNotDeleted },
  })
}

export function useStartBackfill() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (from: string) => api<unknown>('api/backfill', { method: 'POST', body: { from } }),
    onSettled: () => client.invalidateQueries({ queryKey: ['status'] }),
    meta: { label: t.queries.importNotStarted },
  })
}
export function useStopBackfill() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api<unknown>('api/backfill', { method: 'DELETE' }),
    onSettled: () => client.invalidateQueries({ queryKey: ['status'] }),
    meta: { label: t.queries.importNotStopped },
  })
}

/** kind null = back to the normal rule. */
export function useSaveDay() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ day, kind, note }: { day: string; kind: DayKind | null; note: string | null }) =>
      kind ? api<unknown>(`api/calendar/${day}`, { method: 'PUT', body: { kind, note } }) : api<unknown>(`api/calendar/${day}`, { method: 'DELETE' }),
    // the calendar affects averages, typical day and waits: everything is read again
    onSuccess: () => client.invalidateQueries(),
    meta: { label: t.queries.dayNotSaved },
  })
}

export function useSaveSettings() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: SettingChanges) => api<Settings>('api/settings', { method: 'PUT', body }),
    // bots, ticket links and time zone change every page
    onSuccess: () => client.invalidateQueries(),
    meta: { label: t.queries.settingsNotSaved },
  })
}

/** Tries the key and reads the agents now. With entries not saved yet nothing is saved: the agents are only in the answer. */
export function useRefreshAgents() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (unsaved: SettingChanges) => api<FoundAgents>('api/agents/refresh', { method: 'POST', body: unsaved }),
    // even after an error: the server may have saved why
    onSettled: () => client.invalidateQueries(),
  })
}

function useUserMutation<V, R = unknown>(label: string, mutationFn: (v: V) => Promise<R>) {
  const client = useQueryClient()
  return useMutation({ mutationFn, onSettled: () => client.invalidateQueries({ queryKey: ['users'] }), meta: { label } })
}
export const useCreateUser = () => useUserMutation(t.queries.userNotCreated, (body: { name: string; admin: boolean }) => api<NewPassword>('api/users', { method: 'POST', body }))
export const useSetAdmin = () => useUserMutation(t.queries.roleNotChanged, ({ id, admin }: { id: number; admin: boolean }) => api(`api/users/${id}`, { method: 'PUT', body: { admin } }))
export const useResetPassword = () => useUserMutation(t.queries.passwordNotReset, (id: number) => api<NewPassword>(`api/users/${id}/password`, { method: 'POST', body: {} }))
export const useDeleteUser = () => useUserMutation(t.queries.userNotDeleted, (id: number) => api(`api/users/${id}`, { method: 'DELETE' }))
export const useRemoveTotp = () => useUserMutation(t.queries.totpNotRemoved, (id: number) => api(`api/users/${id}/totp`, { method: 'DELETE' }))
