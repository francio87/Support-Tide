<script lang="ts">
export interface Column<T> {
  key: string
  label: string
  tip?: string
  /** numbers: right-aligned, and descending order on the first click */
  num?: boolean
  /** hidden on a phone: there its content must be repeated in another column */
  wide?: boolean
  /** value to sort by; without it the column cannot be sorted. Nulls always go last. */
  sort?: (row: T) => string | number | null
}
</script>
<script setup lang="ts" generic="T">
/* Table with sortable headers. The content of the cells is passed with the slots `#<key>="{ row }"`. */
import { computed, ref } from 'vue'
import { t } from '@/i18n'
import { locale } from '@/i18n/language'
import InfoTip from './InfoTip.vue'
const props = defineProps<{
  caption: string
  columns: Column<T>[]
  rows: T[]
  rowKey: (row: T) => string | number
  defaultSort?: { key: string; dir: 1 | -1 }
  emptyText?: string
  /** long lists: rows drawn at first, and added at every click. Sorting always covers all of them. */
  step?: number
}>()
defineSlots<Record<string, (p: { row: T }) => unknown>>()

const sort = ref(props.defaultSort)
function toggle(c: Column<T>) {
  sort.value = { key: c.key, dir: sort.value?.key === c.key ? (sort.value.dir === 1 ? -1 : 1) : c.num ? -1 : 1 }
}
const sorted = computed(() => {
  const by = props.columns.find((c) => c.key === sort.value?.key)?.sort
  if (!by || !sort.value) return props.rows
  const dir = sort.value.dir
  return props.rows.toSorted((ra, rb) => {
    const [a, b] = [by(ra), by(rb)]
    if (a === null || b === null) return a === b ? 0 : a === null ? 1 : -1
    return dir * (typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b), locale))
  })
})
const limit = ref(props.step ?? Infinity)
const ariaSort = (c: Column<T>) => (!c.sort ? undefined : sort.value?.key !== c.key ? 'none' : sort.value.dir === 1 ? 'ascending' : 'descending')
</script>
<template>
  <div class="-mx-5 overflow-x-auto px-5 max-sm:-mx-4 max-sm:px-4" tabindex="0" role="region" :aria-label="caption">
    <table class="w-full border-collapse text-left">
      <caption class="sr-only">{{ caption }}</caption>
      <thead>
        <tr class="border-b border-line text-ink-2">
          <th v-for="c in columns" :key="c.key" scope="col" :aria-sort="ariaSort(c)" class="py-2 pr-5 align-bottom font-medium whitespace-nowrap last:pr-0" :class="{ 'max-sm:hidden': c.wide }">
            <span class="flex items-center gap-1.5" :class="{ 'justify-end': c.num }">
              <button v-if="c.sort" type="button" class="font-medium hover:text-ink" :class="{ 'text-ink': sort?.key === c.key }" @click="toggle(c)">
                {{ c.label }}<span aria-hidden="true" class="ml-1 inline-block w-2.5">{{ sort?.key === c.key ? (sort.dir === 1 ? '↑' : '↓') : '' }}</span>
              </button>
              <template v-else>{{ c.label }}</template>
              <InfoTip v-if="c.tip" :text="c.tip" />
            </span>
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in sorted.slice(0, limit)" :key="rowKey(row)" class="border-b border-line last:border-0 hover:bg-page">
          <td v-for="c in columns" :key="c.key" class="py-3 pr-5 align-top last:pr-0" :class="{ 'text-right tabular-nums': c.num, 'max-sm:hidden': c.wide }">
            <slot :name="c.key" :row />
          </td>
        </tr>
        <tr v-if="!rows.length"><td :colspan="columns.length" class="py-10 text-center text-ink-2">{{ emptyText ?? t.activity.tableEmpty }}</td></tr>
      </tbody>
    </table>
    <!-- sticky: it stays in view when a wide table scrolls sideways -->
    <div v-if="step && rows.length > limit" class="sticky left-0 mt-4 text-center">
      <button type="button" class="btn" @click="limit += step">{{ t.activity.more(Math.min(step, rows.length - limit)) }}</button>
      <p class="mt-2 text-caption text-ink-2">{{ t.activity.shown(limit, rows.length) }}</p>
    </div>
  </div>
</template>
