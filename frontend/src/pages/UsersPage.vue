<script setup lang="ts">
/* Who can sign in to the dashboard. They are not the Freshdesk agents. */
import { ref } from 'vue'
import { useCreateUser, useDeleteUser, useRemoveTotp, useResetPassword, useSetAdmin, useUsers } from '@/api/queries'
import type { NewPassword, User } from '@/api/types'
import AppIcon from '@/components/AppIcon.vue'
import BaseCard from '@/components/BaseCard.vue'
import DataTable, { type Column } from '@/components/DataTable.vue'
import FormRow from '@/components/FormRow.vue'
import PageHeader from '@/components/PageHeader.vue'
import RoleSelect from '@/components/RoleSelect.vue'
import { isAdmin, me } from '@/composables/useSession'
import { t } from '@/i18n'
import { fmtDateTime } from '@/lib/format'

const { data: users, error } = useUsers(() => isAdmin.value)
const create = useCreateUser()
const setAdmin = useSetAdmin()
const reset = useResetPassword()
const removeTotp = useRemoveTotp()
const remove = useDeleteUser()

const COLUMNS: Column<User>[] = [
  { key: 'name', label: t.users.name, sort: (u) => u.name },
  { key: 'role', label: t.users.role, tip: t.users.roleTip, wide: true, sort: (u) => (u.admin ? 0 : 1) },
  { key: 'last', label: t.users.lastSignIn, wide: true, sort: (u) => u.last_login_at },
  { key: 'actions', label: t.users.actions },
]
const lastLogin = (u: User) => (u.last_login_at ? fmtDateTime(u.last_login_at) : t.users.never)

const name = ref('')
const admin = ref(false)
/** The temporary password is only shown until another one is created or the page is left. */
const created = ref<NewPassword | null>(null)
const copied = ref(false)
function show(u: NewPassword) {
  created.value = u
  copied.value = false
}
function add() {
  create.mutate({ name: name.value, admin: admin.value }, {
    onSuccess: (u) => {
      show(u)
      name.value = ''
      admin.value = false
    },
  })
}
async function copy() {
  await navigator.clipboard.writeText(created.value!.password)
  copied.value = true
}
function renew(u: User) {
  if (confirm(t.users.confirmReset(u.name))) reset.mutate(u.id, { onSuccess: show })
}
function dropTotp(u: User) {
  if (confirm(t.users.confirmRemoveTotp(u.name))) removeTotp.mutate(u.id)
}
function destroy(u: User) {
  if (!confirm(t.users.confirmRemove(u.name))) return
  remove.mutate(u.id, { onSuccess: () => { if (created.value?.id === u.id) created.value = null } })
}
</script>

<template>
  <PageHeader :title="t.pages.users" :sub="t.users.sub" />
  <p v-if="!isAdmin" class="card px-6 py-14 text-center text-ink-2">{{ t.users.adminOnly }}</p>
  <div v-else class="flex flex-col gap-6">
    <BaseCard :title="t.users.add" :sub="t.users.addHint">
      <form class="@container" @submit.prevent="add">
        <div>
          <FormRow name="user-name" :label="t.auth.userName">
            <input id="user-name" v-model="name" class="field w-full" required maxlength="40" autocomplete="off" autocapitalize="none" spellcheck="false" /></FormRow>
          <FormRow name="user-role" :label="t.users.role" :tip="t.users.roleTip">
            <select id="user-role" v-model="admin" class="field w-full">
              <option :value="false">{{ t.roles.viewer }}</option>
              <option :value="true">{{ t.roles.admin }}</option>
            </select></FormRow>
        </div>
        <div class="mt-5 flex justify-end border-t border-line pt-4"><button class="btn btn-primary" :disabled="create.isPending.value">{{ t.users.submit }}</button></div>
      </form>
      <div v-if="created" class="@container mt-4 border-t border-line pt-5" role="status">
        <FormRow name="user-password" group :label="t.users.temporaryFor(created.name)" :help="t.users.temporaryHint">
          <div class="flex items-start gap-2">
            <code class="min-w-0 flex-1 rounded-control bg-fill px-3 py-1.5 text-lead font-semibold wrap-anywhere select-all">{{ created.password }}</code>
            <button type="button" class="btn" @click="copy">{{ copied ? t.users.copied : t.users.copy }}</button>
          </div>
        </FormRow>
      </div>
    </BaseCard>

    <BaseCard :title="t.pages.users">
      <p v-if="!users" class="text-ink-2">{{ error?.message ?? t.users.loading }}</p>
      <DataTable v-else class="[&_td]:align-middle" :caption="t.users.caption" :columns="COLUMNS" :rows="users" :row-key="(u) => u.id" :default-sort="{ key: 'name', dir: 1 }">
        <template #name="{ row: u }">
          <span class="font-semibold wrap-anywhere">{{ u.name }}</span><span v-if="u.id === me?.id" class="ml-1 text-ink-2">{{ t.users.you }}</span>
          <span v-if="u.totp" class="block text-caption text-ink-2">{{ t.users.totpOn }}</span>
          <span v-if="u.must_change" class="block text-caption text-ink-2">{{ t.users.mustChange }}</span>
          <span class="block text-caption text-ink-2 sm:hidden">{{ t.users.lastSignInAt(lastLogin(u)) }}</span>
          <RoleSelect v-if="u.id !== me?.id" class="mt-2 sm:hidden" :user="u" :disabled="setAdmin.isPending.value" @change="(admin) => setAdmin.mutate({ id: u.id, admin })" />
        </template>
        <template #role="{ row: u }">
          <template v-if="u.id === me?.id">{{ t.roles.admin }}</template>
          <RoleSelect v-else :user="u" :disabled="setAdmin.isPending.value" @change="(admin) => setAdmin.mutate({ id: u.id, admin })" />
        </template>
        <template #last="{ row: u }">{{ lastLogin(u) }}</template>
        <template #actions="{ row: u }">
          <!-- the arrow means "opens a page", as next to the agents. The negative margin puts the first icon under the title of the column -->
          <RouterLink v-if="u.id === me?.id" to="/account" class="icon-btn -ml-1.5 w-auto gap-0.5 px-1.5" :aria-label="t.pages.account" :data-tip="t.pages.account"><AppIcon name="user" /><AppIcon name="arrow" :size="12" /></RouterLink>
          <span v-else class="-ml-1.5 flex gap-1">
            <button type="button" class="icon-btn" :aria-label="t.users.resetFor(u.name)" :data-tip="t.users.reset" @click="renew(u)"><AppIcon name="key" /></button>
            <button v-if="u.totp" type="button" class="icon-btn" :aria-label="t.users.removeTotpFor(u.name)" :data-tip="t.users.removeTotp" @click="dropTotp(u)"><AppIcon name="shield" /></button>
            <button type="button" class="icon-btn" :aria-label="t.users.removeUser(u.name)" :data-tip="t.users.remove" @click="destroy(u)"><AppIcon name="trash" /></button>
          </span>
        </template>
      </DataTable>
    </BaseCard>
  </div>
</template>
