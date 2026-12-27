const ENTITIES: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }

/** Names and ticket subjects are not trusted: always go through here before putting them into HTML. */
export const esc = (value: unknown) => String(value).replace(/[&<>"']/g, (c) => ENTITIES[c]!)

export interface TooltipRow { label: string; value: string; color?: string }

/** HTML for the `formatter` of ECharts tooltips, the only place in the app that produces HTML: every text is already escaped. */
export function tooltipHtml(title: string, rows: TooltipRow[], footer?: string): string {
  const body = rows.map(({ label, value, color }) =>
    `<div style="display:flex;align-items:center;gap:8px">${
      color ? `<span style="width:10px;height:3px;border-radius:2px;background:${esc(color)}"></span>` : ''
    }<b>${esc(value)}</b><span style="opacity:.75">${esc(label)}</span></div>`).join('')
  return `<div style="opacity:.75;margin-bottom:4px">${esc(title)}</div>${body}${
    footer ? `<div style="opacity:.75;margin-top:4px;max-width:260px;white-space:normal">${esc(footer)}</div>` : ''}`
}
