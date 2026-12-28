import { expect, it } from 'vitest'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import QuotaDay from './QuotaDay.vue'

it('the day shows how much of the quota can be used, also with a night shift or always open', async () => {
  const day = async (...hours: [number, number]) => [...(await renderToString(h(QuotaDay, { hours, working: 40, off: 10 })))
    .matchAll(/data-tip="From (\d+):00 to (\d+):00 the dashboard can use up to (\d+)%/g)].map((m) => m.slice(1).join(' '))
  expect(await day(7, 20)).toEqual(['00 07 90', '07 20 60', '20 24 90'])
  expect(await day(22, 6)).toEqual(['00 06 60', '06 22 90', '22 24 60'])
  expect(await day(0, 24)).toEqual(['00 24 60'])
})
