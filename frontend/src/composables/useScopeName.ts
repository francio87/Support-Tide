import { computed } from 'vue'
import { useAgents, useGroups } from '@/api/queries'
import { t } from '@/i18n'
import { locale } from '@/i18n/language'
import { selectedGroups } from '@/lib/groups'
import { scopedAgents } from './useScope'

/** Whose numbers are on screen: the chosen groups, the name of the only agent or how many they are. undefined = everyone. */
export function useScopeName() {
  const { data: agents } = useAgents()
  const { data: groups } = useGroups()
  return computed(() => {
    const ids = scopedAgents.value
    if (!ids) return undefined
    const { groups: found, others } = selectedGroups(groups.value ?? [], ids, agents.value?.map((a) => a.id))
    if (!found.length) return ids.length === 1 ? agents.value?.find((a) => a.id === ids[0])?.name ?? t.shell.scope.oneAgent : t.shell.scope.agents(ids.length)
    const names = [...found.map((g) => g.name), ...(others ? [t.shell.scope.others(others)] : [])]
    return t.shell.scope.groups(found.length, new Intl.ListFormat(locale).format(names))
  })
}
