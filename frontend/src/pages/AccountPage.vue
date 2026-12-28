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
  <div class="flex flex-col gap-6">
    <BaseCard :title="t.auth.password">
      <PasswordForm />
    </BaseCard>
    <TwoFactorCard />
  </div>
</template>
