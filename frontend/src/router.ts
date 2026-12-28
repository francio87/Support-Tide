import { createRouter, createWebHashHistory } from 'vue-router'
import { errors } from '@/api/queryClient'
import { t } from '@/i18n'
import { reloadIfUpdated } from '@/lib/update'

export const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/activity', component: () => import('@/pages/ActivityPage.vue'), meta: { title: t.pages.activity } },
    { path: '/waiting', component: () => import('@/pages/WaitingPage.vue'), meta: { title: t.pages.waiting } },
    { path: '/calendar', component: () => import('@/pages/CalendarPage.vue'), meta: { title: t.pages.calendar } },
    { path: '/settings', component: () => import('@/pages/SettingsPage.vue'), meta: { title: t.pages.settings } },
    { path: '/account', component: () => import('@/pages/AccountPage.vue'), meta: { title: t.pages.account } },
    { path: '/users', component: () => import('@/pages/UsersPage.vue'), meta: { title: t.pages.users } },
    { path: '/agent/:id(\\d+)', component: () => import('@/pages/AgentPage.vue'), meta: { title: t.pages.agent } },
    { path: '/:rest(.*)*', redirect: '/activity' },
  ],
  scrollBehavior: (to, from, saved) => saved ?? (to.path === from.path ? false : { top: 0 }),
})

router.afterEach((to, from, failure) => {
  if (failure) return // e.g. whoever stays to save the changes: the page is still the one before
  document.title = `${to.meta.title} · Support Tide`
  if (to.path !== from.path) { delete errors.write; delete errors.page }
})

// e.g. the app was updated while the page was open: the files of the previous version are gone
router.onError(() => {
  errors.page = t.shell.pageNotLoaded
  void reloadIfUpdated()
})
