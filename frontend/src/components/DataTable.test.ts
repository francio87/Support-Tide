import { expect, it } from 'vitest'
import { h, type Component } from 'vue'
import { renderToString } from 'vue/server-renderer'
import DataTable from './DataTable.vue'

it('a long table draws only its first rows, chosen after sorting all of them', async () => {
  const draw = (step?: number) => renderToString(h(DataTable as Component, {
    caption: '', columns: [{ key: 'n', label: 'N', sort: (n: number) => n }], rows: [3, 1, 4, 2], rowKey: (n: number) => n, defaultSort: { key: 'n', dir: -1 }, step,
  }, { n: ({ row }: { row: number }) => `row ${row}` }))
  const rows = (html: string) => html.match(/row \d/g)
  expect(rows(await draw(3))).toEqual(['row 4', 'row 3', 'row 2'])
  expect(await draw(3)).toContain('3 of 4 shown')
  expect(rows(await draw())).toEqual(['row 4', 'row 3', 'row 2', 'row 1'])
})
