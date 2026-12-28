<script setup lang="ts">
/* One entry of a form, in every page: what it is on the left, its control on the right, a thin line between entries as in the tables.
   It follows the width of the @container around it: in a narrow one, such as the sign-in card, the control goes below. */
defineProps<{
  label: string
  /** id of the control, which refers to the help with `aria-describedby="<name>-help"` */
  name: string
  help?: string
  /** several controls, or only text: there is no single field the label can point to */
  group?: boolean
}>()
</script>
<template>
  <div class="grid items-start gap-x-8 gap-y-2 border-b border-line py-4 first:pt-0 last:border-0 last:pb-0 @2xl:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
    <div class="min-w-0" :class="help ? '@2xl:pt-0.5' : '@2xl:pt-2'">
      <component :is="group ? 'span' : 'label'" :id="`${name}-label`" :for="group ? undefined : name" class="font-medium">{{ label }}</component>
      <p v-if="help" :id="`${name}-help`" class="mt-0.5 max-w-2xl text-caption text-ink-2 wrap-anywhere">{{ help }}</p>
      <slot name="under" />
    </div>
    <div class="min-w-0" :role="group ? 'group' : undefined" :aria-labelledby="group ? `${name}-label` : undefined" :aria-describedby="group && help ? `${name}-help` : undefined"><slot /></div>
  </div>
</template>
