<script setup lang="ts">
import type { User } from '@/api/types'
import { t } from '@/i18n'
defineProps<{ user: User; disabled: boolean }>()
defineEmits<{ change: [admin: boolean] }>()
</script>
<template>
  <select class="field" :aria-label="t.users.roleOf(user.name)" :value="user.admin" :disabled @change="$emit('change', ($event.target as HTMLSelectElement).value === 'true')">
    <option :value="false">{{ t.roles.viewer }}</option>
    <option :value="true">{{ t.roles.admin }}</option>
  </select>
</template>
