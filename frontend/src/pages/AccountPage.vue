<script setup lang="ts">
import BaseCard from '@/components/BaseCard.vue'
import PageHeader from '@/components/PageHeader.vue'
import PasswordForm from '@/components/PasswordForm.vue'
import { isAdmin, me } from '@/composables/useSession'
import { t } from '@/i18n'
import TwoFactorCard from './TwoFactorCard.vue'
</script>

<template>
  <PageHeader :title="t.pages.account" :sub="t.account.sub(me?.name, isAdmin ? t.roles.admin : t.roles.viewer)" />
  <div class="grid max-w-4xl grid-cols-2 items-start gap-6 max-[899px]:grid-cols-1">
    <BaseCard :title="t.auth.password">
      <PasswordForm />
    </BaseCard>
    <TwoFactorCard />
  </div>
</template>
