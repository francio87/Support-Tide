import { unsaved } from './unsaved'

/* A tab left open while the dashboard is updated reloads by itself. The names of the built files change
   with their content, so it is enough to compare those of the page with those the server publishes now. */
const assets = (html: string) => (html.match(/assets\/[\w.-]+/g) ?? []).sort().join()
const mine = assets(document.head.innerHTML) // read at once: later the page adds more. Empty with `npm run dev`

export async function reloadIfUpdated() {
  if (!mine || document.hidden || unsaved.value) return
  // filters and selection are in the URL and the browser, but half-written text would be lost: try again later
  if (document.activeElement?.matches('input:not([type=checkbox], [type=radio]), select') || document.querySelector('dialog[open], :popover-open')) return
  const response = await fetch('./', { cache: 'no-store' }).catch(() => null)
  const current = response?.ok ? assets(await response.text()) : ''
  // only once per version: if the server sent inconsistent files the page would not reload forever
  if (!current || current === mine || sessionStorage.getItem('support-tide.reloaded') === current) return
  sessionStorage.setItem('support-tide.reloaded', current)
  location.reload()
}

setInterval(reloadIfUpdated, 60_000)
document.addEventListener('visibilitychange', reloadIfUpdated)
