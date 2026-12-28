import { expect, it, vi } from 'vitest'
import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import type { ApiQuota } from '@/api/types'

vi.stubGlobal('document', { addEventListener() {} }) // useNow.ts needs it as soon as it is imported
const { default: QuotaRing } = await import('./QuotaRing.vue')

const WORK: ApiQuota = { total: 3000, remaining: 2492, reserve: 1200, reserve_percent: 40, stop: 1200, paused_until: null, slow_interval: null, window_end: null, observed_at: null, import: null }
const NIGHT = { ...WORK, reserve: 1084, stop: 300 }
async function ring(quota: ApiQuota, importing = false) {
  const html = await renderToString(createSSRApp(QuotaRing, { quota, importing }))
  return { color: html.match(/stroke="var\(--(\w+)\)"/)![1], angle: Number(html.match(/rotate\((\d+)/)![1]), tip: html.match(/data-tip="([^"]*)"/)![1]! }
}

it('the ring turns yellow close to the notch and red at the notch, also when only an import uses the quota', async () => {
  const colors = async (quota: ApiQuota, left: number[]) => Promise.all(left.map(async (remaining) => (await ring({ ...quota, remaining })).color))
  expect(await colors(WORK, [1650, 1649, 1201, 1200])).toEqual(['accent', 'warning', 'warning', 'critical'])
  expect(await colors(NIGHT, [975, 974, 301, 300])).toEqual(['accent', 'warning', 'warning', 'critical'])
  expect(await colors({ ...NIGHT, slow_interval: 3 }, [1080])).toEqual(['warning'])
})

it('the notch is where the updates stop, and the text says the same', async () => {
  const work = await ring(WORK), night = await ring(NIGHT)
  expect([work.angle, night.angle]).toEqual([144, 36])
  expect(work.tip).toContain('keeps 1,200 of them free (40%)')
  expect(work.tip).not.toContain('Outside working hours')
  expect(night.tip).toContain('keeps 300 free (10%)')
  expect(night.tip).toContain('below 1,084 requests (36%)')
  expect((await ring({ ...NIGHT, reserve: 300 })).tip).not.toContain('little by little') // from 23:45 it has got there
})

it('the import is in the text only while it runs, with its pause', async () => {
  const own = { paused_until: null, slow_interval: null, sync_part: 300 }
  expect((await ring({ ...NIGHT, import: own })).tip).not.toContain('import')
  expect((await ring({ ...NIGHT, import: own }, true)).tip).toContain('another 300 requests free (10%)')
  expect((await ring({ ...NIGHT, import: { ...own, paused_until: '2026-12-28T23:00:00Z' } }, true)).tip).toContain('The import is paused until')
})
