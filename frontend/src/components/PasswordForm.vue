<script setup lang="ts">
/* Changing one's own password, at the first sign-in and from "My account". The server checks the rules. */
import { ref } from 'vue'
import { useAction } from '@/composables/useAction'
import { changePassword, me } from '@/composables/useSession'
import { t } from '@/i18n'
import FormRow from './FormRow.vue'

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
  <form class="@container" @submit.prevent="submit">
    <!-- for password managers: tells which user the new one belongs to -->
    <input type="text" class="hidden" autocomplete="username" :value="me?.name" readonly />
    <div>
      <FormRow name="password-current" :label="t.auth.passwordForm.current">
        <input id="password-current" v-model="current" type="password" class="field w-full" autocomplete="current-password" required maxlength="128" /></FormRow>
      <FormRow name="password-new" :label="t.auth.passwordForm.new" :help="t.auth.passwordForm.rules" :tip="t.auth.passwordForm.rulesTip">
        <input id="password-new" v-model="password" type="password" class="field w-full" autocomplete="new-password" required minlength="15" maxlength="128" aria-describedby="password-new-help" /></FormRow>
      <FormRow name="password-repeat" :label="t.auth.passwordForm.repeat">
        <input id="password-repeat" v-model="repeated" type="password" class="field w-full" autocomplete="new-password" required maxlength="128" /></FormRow>
    </div>
    <div class="mt-5 flex flex-wrap items-center justify-end gap-3 border-t border-line pt-4">
      <p v-if="error" class="mr-auto rounded-control bg-danger-bg px-3 py-2 text-danger-ink" role="alert">{{ error }}</p>
      <p v-if="done" class="mr-auto" role="status">{{ t.auth.passwordForm.done }}</p>
      <button class="btn btn-primary @max-sm:w-full" :disabled="busy">{{ t.auth.passwordForm.submit }}</button>
    </div>
  </form>
</template>
