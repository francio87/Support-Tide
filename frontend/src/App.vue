<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed, onUnmounted, ref, useTemplateRef, watch } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import { errors } from '@/api/queryClient'
import { useAgents, useStatus } from '@/api/queries'
import AppIcon from '@/components/AppIcon.vue'
import AppLogo from '@/components/AppLogo.vue'
import BackfillDialog from '@/components/BackfillDialog.vue'
import ManageNav from '@/components/ManageNav.vue'
import OperatorSidebar from '@/components/OperatorSidebar.vue'
import QuotaRing from '@/components/QuotaRing.vue'
import ScopeToggle from '@/components/ScopeToggle.vue'
import ThemePicker from '@/components/ThemePicker.vue'
import TooltipHost from '@/components/TooltipHost.vue'
import { backfillDialog, backfillText } from '@/composables/useBackfill'
import { selected, setSelected } from '@/composables/useSelection'
import { isAdmin, logout, me, setLanguage } from '@/composables/useSession'
import { endPreview, shown, switchMode } from '@/composables/useTheme'
import { t } from '@/i18n'
import { language, LANGUAGES, type Language } from '@/i18n/language'
import { fmtDate, fmtTime, timezone } from '@/lib/format'
import { mayLeave } from '@/lib/unsaved'

const NAV = [
  { to: '/activity', label: t.pages.activity },
  { to: '/waiting', label: t.pages.waiting },
]
const ACTIVE = 'text-ink font-semibold after:bg-mark'

const { data: status, isError: offline } = useStatus()
const { data: agents } = useAgents()
watch(() => status.value?.timezone, (tz) => { if (tz) timezone.value = tz }, { immediate: true })

// drops from the selection the agents that no longer exist (only with a non-empty list)
watch(agents, (list) => {
  if (!list?.length) return
  const known = selected.value.filter((id) => list.some((a) => a.id === id))
  if (known.length !== selected.value.length) setSelected(known)
}, { immediate: true })

// A sync takes less than a second and is hardly ever seen running: when its time changes the circle spins for a moment anyway.
const justUpdated = ref(false)
let spin: ReturnType<typeof setTimeout> | undefined
const client = useQueryClient()
watch(() => status.value?.last_sync_at, (now, before) => {
  if (!now || before === undefined) return
  // the first sync fills every page; the others can bring new agents, or their names after a change of key
  void client.invalidateQueries(before ? { predicate: (q) => ['agents', 'settings'].includes(String(q.queryKey[0])) } : undefined)
  justUpdated.value = true
  clearTimeout(spin)
  spin = setTimeout(() => { justUpdated.value = false }, 1000)
})

const sync = computed(() => {
  const s = status.value
  if (offline.value) return { text: t.shell.unreachable, color: 'var(--critical)' }
  if (!s) return { text: t.shell.connecting, color: 'var(--axis)' }
  if (!s.configured) return { text: t.shell.notConfigured, color: 'var(--critical)' }
  const failed = !s.last_sync_ok && s.last_sync_at
  const text = s.last_sync_at ? t.shell.updatedAt(fmtTime(s.last_sync_at)) : t.shell.waitingFirstSync
  // before "Updating…": during a pause the sync still starts every minute, and stops at once
  if (s.api_quota?.paused_until && !failed) return { text: t.shell.paused(text), color: 'var(--warning)' }
  if (s.syncing || justUpdated.value) return { text: t.shell.updating, color: 'var(--accent)', spinning: true }
  return { text, color: failed ? 'var(--critical)' : s.last_sync_at ? 'var(--good)' : 'var(--axis)' }
})

const messages = computed(() => {
  const list = Object.values(errors)
  const s = status.value
  if (!s) return list
  if (!s.configured) list.push(t.shell.setupNeeded)
  else if (!s.last_sync_ok && s.last_error !== null) {
    list.push(s.last_error.includes('Freshdesk 401') ? t.shell.keyRejected
      : s.last_error.includes('Freshdesk 403 on the replies') ? t.shell.keyCannotRead
      : s.last_error.includes('The API key sees only some of the tickets') ? t.shell.keySeesPart : t.shell.syncFailed(s.last_error))
  }
  // stays until the import is resumed or the sync completes those days: with the window closed nobody would see the error
  const job = s.backfill
  if (isAdmin.value && job && !job.running && job.outcome === 'error' && !(job.from && s.complete_since && job.from >= s.complete_since)) {
    list.push(t.shell.importFailed(job.from ? fmtDate(job.from) : '', backfillText(job)))
  }
  const change = s.api_quota?.changed
  if (isAdmin.value && change && s.api_quota?.window_seconds && Date.now() - Date.parse(change.at) < 3 * 86_400_000) {
    list.push(t.shell.quota.changed(t.shell.quota.rate(change.total, change.window_seconds), t.shell.quota.rate(s.api_quota.total, s.api_quota.window_seconds)))
  }
  if (s.configured && s.agents_without_name.length) {
    list.push(t.shell.agentsWithoutName(s.agents_without_name, s.agents_error))
  }
  return list
})

// Below 900px the agents sidebar is a <dialog>: the browser handles focus, Esc and backdrop.
const media = matchMedia('(min-width: 900px)')
const wide = ref(media.matches)
const onResize = (e: MediaQueryListEvent) => { wide.value = e.matches }
media.addEventListener('change', onResize)
onUnmounted(() => media.removeEventListener('change', onResize))
const drawer = useTemplateRef('drawer')
const main = useTemplateRef('main')
const route = useRoute()
watch(() => route.path, () => drawer.value?.close())
/** About the account and the server: here choosing agents would change nothing, and the column on the left goes from one to the other. */
const manages = computed(() => ['/settings', '/account', '/users'].includes(route.path))
const usesOperators = computed(() => !manages.value && route.path !== '/calendar')
/** Last page open before the Calendar, with its period: clicking the icon again goes back to it. */
const lastPage = ref('/')
const onCalendar = computed(() => route.path === '/calendar')
watch(() => route.fullPath, (path) => { if (!onCalendar.value) lastPage.value = path }, { immediate: true })
const router = useRouter()
// whoever signs in next starts from the home page; if the session expires instead, the open page is still there
const exit = () => mayLeave() && logout().then(() => router.push('/')).catch((e: Error) => { errors.page = t.shell.signOutFailed(e.message) })
/** When saved, the page reloads in the new language. */
function changeLanguage(select: HTMLSelectElement) {
  const chosen = select.value as Language
  select.value = language // until the page reloads
  if (mayLeave()) setLanguage(chosen).catch((e: Error) => { errors.page = t.shell.languageNotSaved(e.message) })
}
const SOURCE = 'https://github.com/francio87/support-tide'
const closeMenu = (e: Event) => (e.currentTarget as HTMLElement).hidePopover()
</script>

<template>
  <button type="button" class="btn btn-primary sr-only z-50 focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:px-3" @click="main?.focus()">{{ t.shell.skipToContent }}</button>

  <header class="z-20 border-b border-line bg-shell min-[900px]:sticky min-[900px]:top-0">
    <div class="mx-auto flex max-w-[1520px] flex-wrap items-center gap-x-8 gap-y-2 px-6 py-3 max-sm:gap-x-3 max-sm:px-4 max-sm:pb-0">
      <!-- as wide as the agents below. Only the version of a trial image, which is longer, makes it wider: never the text of the updates, or the menu would move -->
      <div class="mr-auto max-sm:min-w-0 max-sm:flex-1 min-[900px]:mr-0 min-[900px]:min-w-52">
        <div class="text-lead leading-tight font-semibold tracking-tight"><RouterLink to="/activity" :title="t.shell.goHome"><AppLogo class="mr-1.5 size-5 align-[-4px]" />Support Tide</RouterLink> <span v-if="status" class="text-caption font-normal tracking-normal text-ink-2 max-sm:hidden">{{ status.version }}</span></div>
        <div class="flex items-center gap-1.5 text-caption text-ink-2 min-[900px]:w-0 min-[900px]:min-w-full">
          <span v-if="sync.spinning" class="size-3 shrink-0 animate-spin rounded-full border-2 border-line border-t-accent" />
          <span v-else class="size-1.5 shrink-0 rounded-full" :style="{ background: sync.color }" />
          <span aria-live="polite" class="truncate">{{ sync.text }}</span>
        </div>
      </div>
      <nav class="-mx-3 flex overflow-x-auto [scrollbar-width:none] max-[899px]:order-last max-[899px]:w-[calc(100%+1.5rem)]" :aria-label="t.shell.navigation">
        <RouterLink v-for="n in NAV" :key="n.to" :to="n.to" :active-class="ACTIVE" :class="{ [ACTIVE]: n.to === '/activity' && route.path.startsWith('/agent/') }"
          class="relative px-3 py-2.5 whitespace-nowrap text-ink-2 -outline-offset-2 after:absolute after:inset-x-3 after:-bottom-px after:h-0.5 hover:text-ink">{{ n.label }}</RouterLink>
      </nav>
      <div class="flex items-center gap-4 min-[900px]:ml-auto max-sm:gap-1.5">
        <button v-if="isAdmin && !offline && status?.backfill?.running" type="button" class="link text-caption max-[1150px]:hidden" aria-haspopup="dialog"
          :title="t.shell.importHint(backfillText(status.backfill))" @click="backfillDialog = ''">{{ t.backfill.inProgress }}</button>
        <span v-if="status && status.conversations_backlog > 0" class="text-caption text-ink-2 max-[1150px]:hidden"
          :title="t.shell.backlogHint">{{ t.importing.toRead(status.conversations_backlog) }}</span>
        <QuotaRing v-if="status?.api_quota?.total" :quota="status.api_quota" :importing="status.backfill?.running" />
        <RouterLink :to="onCalendar ? lastPage : '/calendar'" class="icon-btn size-9" :class="{ 'bg-fill text-ink': onCalendar }"
          :aria-label="onCalendar ? t.shell.closeCalendar : t.shell.calendar"
          :title="onCalendar ? t.shell.previousPage : t.shell.calendar"><AppIcon name="calendar" /></RouterLink>
        <div class="flex">
          <button type="button" class="icon-btn size-9" :aria-label="t.shell.switchTheme[shown]" :title="t.shell.switchTheme[shown]" @click="switchMode"><AppIcon :name="shown" /></button>
          <button type="button" class="icon-btn h-9 w-6" popovertarget="theme-menu" :aria-label="t.shell.chooseTheme" :title="t.shell.chooseTheme"><AppIcon name="down" :size="12" /></button>
        </div>
        <button type="button" class="icon-btn size-9" popovertarget="user-menu" :aria-label="t.shell.user(me?.name)" :title="me?.name"><AppIcon name="user" /></button>
      </div>
    </div>
  </header>

  <div class="mx-auto flex max-w-[1520px] items-start">
    <aside v-if="wide && (usesOperators || manages)" :aria-label="manages ? t.shell.manage : t.shell.agents" class="sticky top-16 max-h-[calc(100dvh-4rem)] w-68 shrink-0 overflow-y-auto py-7 pr-3 pl-6 [scrollbar-width:thin]">
      <ManageNav v-if="manages" />
      <OperatorSidebar v-else :agents />
    </aside>
    <dialog v-else-if="usesOperators" ref="drawer" :aria-label="t.shell.agents" class="m-0 h-dvh max-h-none w-[min(20rem,88vw)] bg-page p-5 text-ink shadow-xl" @click.self="drawer?.close()">
      <button type="button" class="btn mb-4 w-full" @click="drawer?.close()">{{ t.shell.showResults }}</button>
      <OperatorSidebar :agents />
    </dialog>

    <main ref="main" tabindex="-1" class="min-w-0 flex-1 px-6 py-7 outline-none max-sm:px-4 max-sm:py-5">
      <div role="alert">
        <ul v-if="messages.length" class="mb-6 rounded-card bg-danger-bg px-5 py-3.5 text-danger-ink">
          <li v-for="m in messages" :key="m" class="wrap-anywhere">{{ m }}</li>
        </ul>
      </div>
      <div v-if="!wide && usesOperators" class="mb-5 flex flex-wrap items-center gap-2">
        <button type="button" class="btn" @click="drawer?.showModal()">
          <AppIcon name="people" />{{ t.shell.agents }} <span class="text-ink-2 tabular-nums">{{ selected.length }}/8</span>
        </button>
        <ScopeToggle v-if="NAV.some((n) => n.to === route.path)" />
      </div>
      <RouterView />
    </main>
  </div>
  <!-- on the right it follows the edge of the content, at most 1520px wide -->
  <div id="user-menu" popover class="fixed inset-auto top-14 right-[max(1.5rem,calc(50vw-736px))] max-h-[calc(100dvh-4.5rem)] overflow-y-auto w-60 rounded-card border border-line bg-surface p-2 text-ink shadow-xl max-sm:right-4"
    @click="closeMenu" @change="closeMenu">
    <p class="px-3 py-2 wrap-anywhere"><b class="font-semibold">{{ me?.name }}</b><span class="block text-caption text-ink-2">{{ isAdmin ? t.roles.admin : t.roles.viewer }}</span></p>
    <RouterLink to="/account" class="menu-item" active-class="bg-fill"><AppIcon name="user" />{{ t.pages.account }}</RouterLink>
    <!-- click.stop: the menu closes on every click, but here one still has to choose -->
    <label class="menu-item py-1" @click.stop><AppIcon name="language" />{{ t.shell.language }}
      <select class="field ml-auto" :value="language" @change="changeLanguage($event.target as HTMLSelectElement)">
        <option v-for="(l, code) in LANGUAGES" :key="code" :value="code" :lang="code">{{ l.name }}</option>
      </select></label>
    <div v-if="isAdmin" role="group" aria-labelledby="server-menu" class="my-2 border-y border-line py-2">
      <p id="server-menu" class="px-3 pb-1 text-caption text-ink-2">{{ t.shell.server }}</p>
      <RouterLink to="/settings" class="menu-item" active-class="bg-fill"><AppIcon name="settings" />{{ t.pages.settings }}</RouterLink>
      <RouterLink to="/users" class="menu-item" active-class="bg-fill"><AppIcon name="people" />{{ t.pages.users }}</RouterLink>
      <button v-if="status?.configured" type="button" class="menu-item" aria-haspopup="dialog" @click="backfillDialog = ''"><AppIcon name="history" />{{ status.backfill?.running ? t.backfill.inProgress : t.backfill.title }}</button>
    </div>
    <button type="button" class="menu-item" @click="exit"><AppIcon name="exit" />{{ t.auth.signOut }}</button>
    <!-- required by the license: whoever uses the app from the network must find the source of the version they are using -->
    <p class="mt-2 border-t border-line px-3 pt-2.5 pb-1 text-caption text-ink-2">Support Tide {{ status?.version }} · <a class="link" :href="SOURCE" target="_blank" rel="noopener">{{ t.shell.source }}</a></p>
  </div>
  <div id="theme-menu" popover role="dialog" :aria-label="t.shell.chooseTheme" class="fixed inset-auto top-14 right-[max(1.5rem,calc(50vw-736px))] max-h-[calc(100dvh-4.5rem)] overflow-y-auto w-80 max-w-[calc(100vw-2rem)] rounded-card border border-line bg-surface p-4 text-ink shadow-xl max-sm:right-4"
    @toggle="$event.newState === 'closed' && endPreview()"><ThemePicker /></div>
  <BackfillDialog />
  <TooltipHost />
</template>
