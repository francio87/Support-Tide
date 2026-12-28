<script setup lang="ts">
/* Root of the page: the dashboard only appears to those who have signed in and already chosen their own password. */
import { ref, watch } from 'vue'
import App from '@/App.vue'
import { errors, queryClient } from '@/api/queryClient'
import { useAction } from '@/composables/useAction'
import { loadMe, login, logout, me } from '@/composables/useSession'
import { t } from '@/i18n'
import AppLogo from './AppLogo.vue'
import PasswordForm from './PasswordForm.vue'
import TooltipHost from './TooltipHost.vue'

const name = ref('')
const password = ref('')
const code = ref('')
const askCode = ref(false)
const { busy, error, run } = useAction()
// autofocus only works when the page loads, not when a field appears later
const vFocus = { mounted: (el: HTMLElement) => el.focus() }
const enter = () => run(async () => {
  askCode.value = !(await login(name.value, password.value, code.value || undefined))
  if (!askCode.value) password.value = code.value = ''
})
function back() {
  askCode.value = false
  password.value = code.value = error.value = ''
}
void run(loadMe)

// whoever signs in next must not find the data, or the errors, of the previous user
watch(me, (now) => {
  if (now) return
  queryClient.clear()
  for (const key of Object.keys(errors)) delete errors[key]
}, { flush: 'post' })
</script>

<template>
  <App v-if="me && !me.must_change" />
  <main v-else class="grid min-h-dvh place-items-center p-4">
    <div class="card w-full max-w-sm p-6">
      <h1 class="text-title font-semibold"><AppLogo class="mr-2 size-7 align-[-6px]" />Support Tide</h1>
      <template v-if="me">
        <p class="mt-1 mb-5 text-ink-2">{{ t.auth.hello(me.name) }}</p>
        <PasswordForm />
        <button type="button" class="link mt-4 text-caption" @click="run(logout)">{{ t.auth.signOut }}</button>
      </template>
      <form v-else-if="me === null && askCode" class="mt-5 flex flex-col gap-4" @submit.prevent="enter">
        <label class="flex flex-col gap-1.5">{{ t.auth.code }}
          <input v-model="code" class="field" name="code" autocomplete="one-time-code" autocapitalize="characters" spellcheck="false" required maxlength="40" v-focus /></label>
        <p class="text-caption text-ink-2">{{ t.auth.codeHint }}</p>
        <button class="btn btn-primary" :disabled="busy">{{ t.auth.signIn }}</button>
        <button type="button" class="link self-start text-caption" @click="back">{{ t.auth.back }}</button>
      </form>
      <form v-else-if="me === null" class="mt-5 flex flex-col gap-4" @submit.prevent="enter">
        <label class="flex flex-col gap-1.5">{{ t.auth.userName }}
          <input v-model="name" class="field" name="username" autocomplete="username" autocapitalize="none" spellcheck="false" required maxlength="40" v-focus /></label>
        <label class="flex flex-col gap-1.5">{{ t.auth.password }}
          <input v-model="password" type="password" class="field" name="password" autocomplete="current-password" required maxlength="128" /></label>
        <button class="btn btn-primary" :disabled="busy">{{ t.auth.signIn }}</button>
        <p class="text-caption text-ink-2">{{ t.auth.forgotten }}</p>
      </form>
      <button v-else-if="error" type="button" class="btn mt-5" :disabled="busy" @click="run(loadMe)">{{ t.auth.retry }}</button>
      <p v-else class="mt-1 text-ink-2">{{ t.shell.connecting }}</p>
      <p v-if="error" class="mt-4 rounded-control bg-danger-bg px-3 py-2 text-danger-ink wrap-anywhere" role="alert">{{ error }}</p>
    </div>
  </main>
  <TooltipHost />
</template>
