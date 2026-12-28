<script setup lang="ts">
/* A single tooltip for the whole app (mounted in AuthGate.vue, so it also works before the dashboard opens): it follows any element with `data-tip`, even inside
   scrolling tables, where a nested tooltip would be cut off. */
import { nextTick, onMounted, onUnmounted, reactive, ref } from 'vue'

const box = ref<HTMLElement>()
const tip = reactive({ text: '', top: 0, left: 0 })
let target: Element | null = null

async function show(el: Element) {
  hide()
  target = el
  tip.text = el.getAttribute('data-tip') ?? ''
  if (!tip.text) return
  el.setAttribute('aria-describedby', 'tooltip')
  await nextTick()
  if (!box.value) return
  const r = el.getBoundingClientRect()
  const t = box.value.getBoundingClientRect()
  tip.top = r.top - t.height - 8 < 8 ? r.bottom + 8 : r.top - t.height - 8
  tip.left = Math.max(8, Math.min(r.left + r.width / 2 - t.width / 2, document.documentElement.clientWidth - t.width - 8))
}
function hide() {
  target?.removeAttribute('aria-describedby')
  target = null
  tip.text = ''
}
const find = (e: Event) => (e.target instanceof Element ? e.target.closest('[data-tip]') : null)
const onEnter = (e: Event) => {
  const el = find(e)
  if (el === target && (!el || el.getAttribute('data-tip') === tip.text)) return // the text can change under the mouse
  if (!el && e instanceof MouseEvent && !e.clientX && !e.clientY) return // after a tap Chrome says the mouse is in the corner: the text would close at once
  if (el) void show(el)
  else hide()
}
const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') hide() }

const events: [string, (e: never) => void, boolean?][] = [
  ['mouseover', onEnter], ['focusin', onEnter], ['focusout', hide], ['scroll', hide, true], ['keydown', onKey],
]
onMounted(() => events.forEach(([n, f, c]) => document.addEventListener(n, f as EventListener, c)))
onUnmounted(() => events.forEach(([n, f, c]) => document.removeEventListener(n, f as EventListener, c)))
</script>
<template>
  <div v-if="tip.text" id="tooltip" ref="box" role="tooltip" :style="{ top: `${tip.top}px`, left: `${tip.left}px` }"
    class="pointer-events-none fixed z-50 w-max max-w-[min(20rem,calc(100vw-1rem))] rounded-control bg-ink px-3 py-2 text-[13px] leading-snug whitespace-pre-line text-surface shadow-lg">{{ tip.text }}</div>
</template>
