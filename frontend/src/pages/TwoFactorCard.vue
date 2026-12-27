<script setup lang="ts">
/* Optional 2FA: each user turns it on and off. The key stays between server and browser, the QR code is drawn here. */
import { renderSVG } from 'uqr'
import { computed, ref } from 'vue'
import { api } from '@/api/client'
import type { TotpKey } from '@/api/types'
import BaseCard from '@/components/BaseCard.vue'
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
  <BaseCard :title="t.auth.twoFactor.title" :sub="t.auth.twoFactor.sub">
    <div v-if="step === 'codes'" class="flex flex-col gap-4">
      <p role="status"><b class="font-semibold">{{ t.auth.twoFactor.enabled }}</b> {{ t.auth.twoFactor.saveCodes }}</p>
      <ul class="grid grid-cols-2 gap-x-6 gap-y-1 rounded-control bg-fill px-4 py-3 font-mono select-all max-sm:grid-cols-1">
        <li v-for="c in recovery" :key="c">{{ c }}</li>
      </ul>
      <div class="flex flex-wrap gap-2">
        <button type="button" class="btn" @click="copy">{{ copied ? t.auth.twoFactor.copied : t.auth.twoFactor.copy }}</button>
        <a class="btn" :download="t.auth.twoFactor.fileName" :href="`data:text/plain;charset=utf-8,${encodeURIComponent(text)}`">{{ t.auth.twoFactor.download }}</a>
        <button type="button" class="btn btn-primary" @click="saved">{{ t.auth.twoFactor.saved }}</button>
      </div>
    </div>

    <form v-else-if="step === 'scan' && key" class="flex flex-col gap-4" @submit.prevent="confirmCode">
      <p>{{ t.auth.twoFactor.scan }}</p>
      <img :src="qr!" :alt="t.auth.twoFactor.qr" class="size-48 rounded-control bg-white" />
      <p class="text-caption text-ink-2">{{ t.auth.twoFactor.typeKey }} <code class="font-semibold text-ink wrap-anywhere select-all">{{ key.secret }}</code><br />
        {{ t.auth.twoFactor.onPhone }} <a class="link" :href="key.uri">{{ t.auth.twoFactor.openApp }}</a>.</p>
      <label class="flex flex-col gap-1.5">{{ t.auth.twoFactor.typeCode }}
        <input v-model="code" class="field" autocomplete="one-time-code" inputmode="numeric" required maxlength="7" v-focus /></label>
      <div class="flex gap-2">
        <button class="btn btn-primary" :disabled="busy">{{ t.auth.twoFactor.turnOn }}</button>
        <button type="button" class="btn" @click="go('start')">{{ t.auth.twoFactor.cancel }}</button>
      </div>
    </form>

    <form v-else-if="step === 'disable'" class="flex flex-col gap-4" @submit.prevent="disable">
      <label class="flex flex-col gap-1.5">{{ t.auth.password }}
        <input v-model="password" type="password" class="field" autocomplete="current-password" required maxlength="128" /></label>
      <label class="flex flex-col gap-1.5">{{ t.auth.twoFactor.anyCode }}
        <input v-model="code" class="field" autocomplete="one-time-code" autocapitalize="characters" spellcheck="false" required maxlength="40" /></label>
      <div class="flex gap-2">
        <button class="btn btn-primary" :disabled="busy">{{ t.auth.twoFactor.turnOff }}</button>
        <button type="button" class="btn" @click="go('start')">{{ t.auth.twoFactor.cancel }}</button>
      </div>
    </form>

    <div v-else-if="me?.totp" class="flex flex-col items-start gap-4">
      <p><b class="font-semibold">{{ t.auth.twoFactor.on }}</b> {{ t.auth.twoFactor.codesLeft(me.recovery_codes) }}</p>
      <button type="button" class="btn" @click="go('disable')">{{ t.auth.twoFactor.turnOff }}</button>
    </div>

    <form v-else class="flex flex-col gap-4" @submit.prevent="start">
      <label class="flex flex-col gap-1.5">{{ t.auth.twoFactor.confirmPassword }}
        <input v-model="password" type="password" class="field" autocomplete="current-password" required maxlength="128" /></label>
      <button class="btn btn-primary" :disabled="busy">{{ t.auth.twoFactor.next }}</button>
    </form>

    <p v-if="error" class="mt-4 rounded-control bg-danger-bg px-3 py-2 text-danger-ink" role="alert">{{ error }}</p>
  </BaseCard>
</template>
