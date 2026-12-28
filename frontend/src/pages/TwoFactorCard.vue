<script setup lang="ts">
/* Optional 2FA: each user turns it on and off. The key stays between server and browser, the QR code is drawn here. */
import { renderSVG } from 'uqr'
import { computed, ref } from 'vue'
import { api } from '@/api/client'
import type { TotpKey } from '@/api/types'
import BaseCard from '@/components/BaseCard.vue'
import FormRow from '@/components/FormRow.vue'
import { useAction } from '@/composables/useAction'
import { loadMe, me } from '@/composables/useSession'
import { t } from '@/i18n'

const step = ref<'start' | 'scan' | 'codes' | 'disable'>('start')
const password = ref('')
const code = ref('')
const key = ref<TotpKey | null>(null)
const recovery = ref<string[]>([])
const { busy, error, run } = useAction()
const copied = ref(false)
const vFocus = { mounted: (el: HTMLElement) => el.focus() }

// always black on white, even with the dark theme: many apps cannot read inverted colors
const qr = computed(() => key.value && `data:image/svg+xml,${encodeURIComponent(renderSVG(key.value.uri, { border: 3 }))}`)
const text = computed(() => t.auth.twoFactor.file(me.value?.name, recovery.value.join('\n')))

function go(to: typeof step.value) {
  step.value = to
  password.value = code.value = error.value = ''
}
const start = () => run(async () => {
  key.value = await api<TotpKey>('api/me/totp', { method: 'POST', body: { password: password.value } })
  go('scan')
})
const confirmCode = () => run(async () => {
  recovery.value = (await api<{ recovery_codes: string[] }>('api/me/totp', { method: 'PUT', body: { code: code.value } })).recovery_codes
  key.value = null
  copied.value = false
  go('codes')
  await loadMe()
})
const disable = () => run(async () => {
  await api('api/me/totp/disable', { method: 'POST', body: { password: password.value, code: code.value } })
  go('start')
  await loadMe()
})
async function copy() {
  await navigator.clipboard.writeText(text.value)
  copied.value = true
}
function saved() {
  recovery.value = []
  go('start')
}
</script>

<template>
  <BaseCard :title="t.auth.twoFactor.title" :sub="t.auth.twoFactor.sub" :tip="t.auth.twoFactor.tip">
    <div v-if="step === 'codes'" class="@container">
      <p class="mb-5" role="status"><b class="font-semibold">{{ t.auth.twoFactor.enabled }}</b> {{ t.auth.twoFactor.saveCodes }}</p>
      <div>
        <FormRow name="totp-codes" group :label="t.auth.twoFactor.recoveryCodes" :tip="t.auth.twoFactor.recoveryTip">
          <ul class="grid grid-cols-2 gap-x-6 gap-y-1 rounded-control bg-fill px-4 py-3 font-mono select-all max-sm:grid-cols-1">
            <li v-for="c in recovery" :key="c">{{ c }}</li>
          </ul>
        </FormRow>
      </div>
      <div class="mt-5 flex flex-wrap justify-end gap-3 border-t border-line pt-4">
        <button type="button" class="btn" @click="copy">{{ copied ? t.auth.twoFactor.copied : t.auth.twoFactor.copy }}</button>
        <a class="btn" :download="t.auth.twoFactor.fileName" :href="`data:text/plain;charset=utf-8,${encodeURIComponent(text)}`">{{ t.auth.twoFactor.download }}</a>
        <button type="button" class="btn btn-primary" @click="saved">{{ t.auth.twoFactor.saved }}</button>
      </div>
    </div>

    <form v-else-if="step === 'scan' && key" class="@container" @submit.prevent="confirmCode">
      <div>
        <FormRow name="totp-key" group :label="t.auth.twoFactor.scan">
          <template #under><p class="mt-2 text-ink-2">{{ t.auth.twoFactor.typeKey }} <code class="font-semibold text-ink wrap-anywhere select-all">{{ key.secret }}</code><br />
            {{ t.auth.twoFactor.onPhone }} <a class="link" :href="key.uri">{{ t.auth.twoFactor.openApp }}</a>.</p></template>
          <img :src="qr!" :alt="t.auth.twoFactor.qr" class="size-48 rounded-control bg-white" />
        </FormRow>
        <FormRow name="totp-code" :label="t.auth.twoFactor.typeCode">
          <input id="totp-code" v-model="code" class="field w-full" autocomplete="one-time-code" inputmode="numeric" required maxlength="7" v-focus /></FormRow>
      </div>
      <div class="mt-5 flex justify-end gap-3 border-t border-line pt-4">
        <button type="button" class="btn" @click="go('start')">{{ t.auth.twoFactor.cancel }}</button>
        <button class="btn btn-primary" :disabled="busy">{{ t.auth.twoFactor.turnOn }}</button>
      </div>
    </form>

    <form v-else-if="step === 'disable'" class="@container" @submit.prevent="disable">
      <div>
        <FormRow name="totp-password" :label="t.auth.password">
          <input id="totp-password" v-model="password" type="password" class="field w-full" autocomplete="current-password" required maxlength="128" /></FormRow>
        <FormRow name="totp-code" :label="t.auth.twoFactor.anyCode">
          <input id="totp-code" v-model="code" class="field w-full" autocomplete="one-time-code" autocapitalize="characters" spellcheck="false" required maxlength="40" /></FormRow>
      </div>
      <div class="mt-5 flex justify-end gap-3 border-t border-line pt-4">
        <button type="button" class="btn" @click="go('start')">{{ t.auth.twoFactor.cancel }}</button>
        <button class="btn btn-primary" :disabled="busy">{{ t.auth.twoFactor.turnOff }}</button>
      </div>
    </form>

    <div v-else-if="me?.totp" class="@container">
      <FormRow name="totp" group :label="t.auth.twoFactor.on" :help="t.auth.twoFactor.codesLeft(me.recovery_codes)" :tip="t.auth.twoFactor.newCodes">
        <button type="button" class="btn" @click="go('disable')">{{ t.auth.twoFactor.turnOff }}</button>
      </FormRow>
    </div>

    <form v-else class="@container" @submit.prevent="start">
      <FormRow name="totp" group :label="t.auth.twoFactor.off" :help="t.auth.twoFactor.confirmPassword">
        <div class="flex gap-2">
          <input v-model="password" type="password" class="field w-full min-w-0" :placeholder="t.auth.password" :aria-label="t.auth.password" autocomplete="current-password" required maxlength="128" />
          <button class="btn btn-primary" :disabled="busy">{{ t.auth.twoFactor.next }}</button>
        </div>
      </FormRow>
    </form>

    <p v-if="error" class="mt-4 rounded-control bg-danger-bg px-3 py-2 text-danger-ink" role="alert">{{ error }}</p>
  </BaseCard>
</template>
