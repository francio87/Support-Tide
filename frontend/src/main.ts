import './style.css'
import './lib/update'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createApp } from 'vue'
import { queryClient } from './api/queryClient'
import AuthGate from './components/AuthGate.vue'
import { language } from './i18n/language'
import { router } from './router'

document.documentElement.lang = language
createApp(AuthGate).use(router).use(VueQueryPlugin, { queryClient }).mount('#app')
