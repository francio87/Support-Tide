import { computed, ref } from 'vue'
import { api, ApiError } from '@/api/client'
import type { User } from '@/api/types'
import { t } from '@/i18n'
import { applyLanguage, type Language } from '@/i18n/language'

/** Who is signed in: undefined = the server has not been asked yet, null = nobody. Asked again after every 401 reply (queryClient.ts). */
export const me = ref<User | null>()
/** Hides the editing controls. The server always has the last word. */
export const isAdmin = computed(() => me.value?.admin ?? false)

const expired = (e: unknown) => e instanceof ApiError && e.status === 401

export async function loadMe() {
  me.value = await api<User>('api/me').catch((e) => {
    if (expired(e)) return null
    throw e
  })
  if (me.value) applyLanguage(me.value.language)
}

/** false = right password, but the 2FA code is missing */
export async function login(name: string, password: string, code?: string) {
  // the server refuses too, but by then the password has already travelled. The other forms with a password need a session, which over plain HTTP does not exist
  if (!window.isSecureContext) throw new Error(t.errors.https_required!({}))
  const reply = await api<User | { code_required: true }>('api/login', { method: 'POST', body: { name, password, code } })
  if ('code_required' in reply) return false
  me.value = reply
  applyLanguage(reply.language)
  return true
}

export async function changePassword(current: string, password: string) {
  me.value = await api<User>('api/me/password', { method: 'PUT', body: { current, new: password } })
}

/** Saved in the account: it follows the user on every computer. */
export async function setLanguage(language: Language) {
  await api('api/me/language', { method: 'PUT', body: { language } })
  applyLanguage(language)
}

export async function logout() {
  await api('api/logout', { method: 'POST', body: {} }).catch((e) => { if (!expired(e)) throw e })
  me.value = null
}
