<script setup lang="ts">
/* One entry of a form, in every page: its name on the left, next to it the control with a sentence below, a thin line between entries as in the tables.
   What is long or hard to understand goes in the ⓘ, so that names and controls stand out from the text.
   It follows the width of the @container around it: in a narrow one, such as the sign-in card, the control goes below the name. */
import InfoTip from './InfoTip.vue'
defineProps<{
  label: string
  /** id of the control, which refers to the help with `aria-describedby="<name>-help"` */
  name: string
  /** one short sentence, always visible */
  help?: string
  /** the rest, in the ⓘ next to the name */
  tip?: string
  /** several controls, or only text: there is no single field the label can point to */
  group?: boolean
}>()
</script>
<template>
  <div class="grid items-start gap-x-16 gap-y-3 border-b border-line py-5 first:pt-0 last:border-0 last:pb-0 @2xl:grid-cols-[16rem_minmax(0,1fr)]">
    <!-- the padding puts the name on the line of the text inside a field -->
    <div class="min-w-0 @2xl:pt-2">
      <component :is="group ? 'span' : 'label'" :id="`${name}-label`" :for="group ? undefined : name" class="font-semibold" :class="tip && 'pr-6'">{{ label }}</component>
      <!-- it sits in the padding of the last word, so it never goes to a new line alone -->
      <InfoTip v-if="tip" :text="tip" class="-ml-4 align-middle" />
    </div>
    <div class="min-w-0" :role="group ? 'group' : undefined" :aria-labelledby="group ? `${name}-label` : undefined" :aria-describedby="group && help ? `${name}-help` : undefined">
      <div class="flex flex-wrap items-start gap-x-5 gap-y-2">
        <div class="w-full max-w-104 min-w-0"><slot /></div>
        <slot name="side" />
      </div>
      <p v-if="help" :id="`${name}-help`" class="mt-2 max-w-2xl text-pretty text-ink-2 wrap-anywhere">{{ help }}</p>
      <slot name="under" />
    </div>
  </div>
</template>
