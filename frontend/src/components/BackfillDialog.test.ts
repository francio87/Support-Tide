import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { expect, it, vi } from 'vitest'
import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'

vi.stubGlobal('document', { addEventListener() {} }) // useNow.ts needs it as soon as it is imported
const { default: BackfillDialog } = await import('./BackfillDialog.vue')

it('the main button never stops an import: while it runs it is Close', async () => {
  const main = async (running: boolean) => {
    const client = new QueryClient()
    client.setQueryData(['status', {}], { backfill: running ? { running, own: true, stopping: false, from: '2026-12-01', step: 1, done: null } : null })
    const html = await renderToString(createSSRApp(BackfillDialog).use(VueQueryPlugin, { queryClient: client }))
    return [...html.matchAll(/<button[^>]*class="([^"]*)"[^>]*>(.*?)<\/button>/gs)].map(([, style, inside]) => inside!.replace(/<[^>]*>/g, '').trim() + (style!.includes('btn-primary') ? ' (main)' : ''))
  }
  expect(await main(true)).toEqual(['Close (main)', 'Stop'])
  expect(await main(false)).toEqual(['Close', 'Import (main)'])
})
