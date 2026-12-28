<script setup lang="ts">
/* Left column of the pages about the account and the server, where the others have the agents. The entries are those of the user menu. */
import { onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { isAdmin } from '@/composables/useSession'
import { t } from '@/i18n'
import AppIcon from './AppIcon.vue'

const route = useRoute()
const SECTIONS = Object.keys(t.settings.cards) as (keyof typeof t.settings.cards)[]
/** The part of the Settings on screen, also while scrolling. */
const current = ref(SECTIONS[0]!)
const card = (id: string) => document.getElementById(`settings-${id}`)
/** Where a click has brought the page: the last parts are too short to reach the top, and the clicked one must stay marked. */
let clickedAt = -1
function jump(id: typeof current.value) {
  card(id)?.scrollIntoView()
  current.value = id
  clickedAt = scrollY
}
function follow() {
  if (scrollY === clickedAt) return
  clickedAt = -1
  const atEnd = scrollY + innerHeight >= document.documentElement.scrollHeight - 1
  current.value = SECTIONS.findLast((id) => { const c = card(id); return c && (atEnd || c.getBoundingClientRect().top < 240) }) ?? SECTIONS[0]!
}
onMounted(() => addEventListener('scroll', follow, { passive: true }))
onUnmounted(() => removeEventListener('scroll', follow))
</script>

<template>
  <nav class="flex flex-col gap-5" :aria-label="t.shell.manage">
    <h2 class="text-lead font-semibold">{{ t.shell.manage }}</h2>
    <div>
      <p class="pb-1 text-caption text-ink-2">{{ t.shell.personal }}</p>
      <RouterLink to="/account" class="menu-item -mx-2 w-[calc(100%+1rem)] px-2" active-class="bg-fill font-semibold"><AppIcon name="user" />{{ t.pages.account }}</RouterLink>
    </div>
    <div v-if="isAdmin">
      <p class="pb-1 text-caption text-ink-2">{{ t.shell.server }}</p>
      <RouterLink to="/settings" class="menu-item -mx-2 w-[calc(100%+1rem)] px-2" active-class="bg-fill font-semibold"><AppIcon name="settings" />{{ t.pages.settings }}</RouterLink>
      <!-- the same mark as the open page in the header, turned upright -->
      <ul v-if="route.path === '/settings'" class="my-1.5 ml-2 border-l border-line">
        <li v-for="id in SECTIONS" :key="id">
          <button type="button" :aria-current="current === id ? 'location' : undefined" @click="jump(id)"
            class="relative block w-full py-1.5 pl-4 text-left text-ink-2 after:absolute after:inset-y-1 after:-left-px after:w-0.5 hover:text-ink aria-[current]:font-semibold aria-[current]:text-ink aria-[current]:after:bg-mark">{{ t.settings.cards[id] }}</button>
        </li>
      </ul>
      <RouterLink to="/users" class="menu-item -mx-2 w-[calc(100%+1rem)] px-2" active-class="bg-fill font-semibold"><AppIcon name="people" />{{ t.pages.users }}</RouterLink>
    </div>
  </nav>
</template>
