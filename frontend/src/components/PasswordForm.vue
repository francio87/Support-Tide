<script setup lang="ts">
/* Changing one's own password, at the first sign-in and from "My account". The server checks the rules. */
import { ref } from 'vue'
import { useAction } from '@/composables/useAction'
import { changePassword, me } from '@/composables/useSession'
import { t } from '@/i18n'

const current = ref('')
const password = ref('')
const repeated = ref('')
const done = ref(false)
const { busy, error, run } = useAction()

const submit = () => run(async () => {
  done.value = false
  if (password.value !== repeated.value) throw new Error(t.auth.passwordForm.different)
  await changePassword(current.value, password.value)
  current.value = password.value = repeated.value = ''
  done.value = true
})
</script>

<template>
  <form class="flex flex-col gap-4" @submit.prevent="submit">
    <!-- for password managers: tells which user the new one belongs to -->
    <input type="text" class="hidden" autocomplete="username" :value="me?.name" readonly />
    <label class="flex flex-col gap-1.5">{{ t.auth.passwordForm.current }}
      <input v-model="current" type="password" class="field" autocomplete="current-password" required maxlength="128" /></label>
    <label class="flex flex-col gap-1.5">{{ t.auth.passwordForm.new }}
      <input v-model="password" type="password" class="field" autocomplete="new-password" required minlength="15" maxlength="128" aria-describedby="password-rules" />
      <span id="password-rules" class="text-caption text-ink-2">{{ t.auth.passwordForm.rules }}</span></label>
    <label class="flex flex-col gap-1.5">{{ t.auth.passwordForm.repeat }}
      <input v-model="repeated" type="password" class="field" autocomplete="new-password" required maxlength="128" /></label>
    <button class="btn btn-primary" :disabled="busy">{{ t.auth.passwordForm.submit }}</button>
    <p v-if="error" class="rounded-control bg-danger-bg px-3 py-2 text-danger-ink" role="alert">{{ error }}</p>
    <p v-if="done" role="status">{{ t.auth.passwordForm.done }}</p>
  </form>
</template>
