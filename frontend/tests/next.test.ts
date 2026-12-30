import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import type { NextPage, Proposed, SystemStatus } from '../src/api'
import App from '../src/App.vue'
import { daysSince, points, size } from '../src/format'

const proposal = (title: string, expected: number, changes: Partial<Proposed> = {}): Proposed => ({
  title,
  code: 'B-0001',
  groups: 5,
  expected,
  baseline: 0.1455,
  structure_gain: expected - 0.1455,
  numbers: [
    [1, 2, 3, 4, 5, 26],
    [7, 8, 9, 10, 11, 12],
  ],
  ...changes,
})
const NEXT: NextPage = {
  category: 'B649',
  source: '舊系統',
  period: 116000001,
  scheduled_at: '2027-01-01T20:30:00+08:00',
  produced_at: '2026-12-29T14:07:12Z',
  seen_until: 115000118,
  expired: false,
  proposals: [
    proposal('low', 0.14),
    proposal('high', 0.153, { code: null }),
    proposal('single', 0.03, { groups: 1 }),
  ],
}
const STATUS: SystemStatus = {
  version: '0.1.0',
  free_bytes: 3.2e9,
  database_bytes: 111e6,
  database_changed_at: '2026-12-30T15:11:00Z',
  categories: [
    { category: 'B649', periods: 2093, last: 115000011, last_date: '2026-02-06', strategies: 409, scored: 492555 },
    { category: 'P638', periods: 0, last: null, last_date: null, strategies: 0, scored: 0 },
  ],
  work: [{ title: '把舊正式庫轉進新資料庫', running: false }],
}

let answers: Record<string, unknown>
let app: VueWrapper

beforeEach(() => {
  answers = {
    '/api/next?category=B649': NEXT,
    '/api/next?category=T539': { ...NEXT, category: 'T539', source: null, proposals: [] },
    '/api/status': STATUS,
  }
  vi.stubGlobal('fetch', async (path: string) => ({ ok: true, json: async () => answers[path] }))
})
afterEach(() => {
  app.unmount()
  vi.unstubAllGlobals()
})

async function start(hash: string) {
  window.history.replaceState(null, '', hash)
  app = mount(App)
  await flushPromises()
}

test('先顯示 5 組，期望達標率高的在前，並可複製', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  vi.stubGlobal('navigator', { clipboard: { writeText } })
  await start('#/next')
  expect(app.findAll('article h2').map((item) => item.text())).toEqual(['high', 'low'])
  expect(app.text()).toContain('第 116000001 期')
  expect(app.text()).toContain('只用到 115000118 期以前的資料')
  expect(app.find('.notice').exists()).toBe(false)
  await app.get('article button').trigger('click')
  await flushPromises()
  expect(writeText).toHaveBeenCalledWith('01 02 03 04 05 26\n07 08 09 10 11 12')
  expect(app.get('article button').text()).toBe('已複製')
})

test('過了更新時間會提醒，換組數只列同樣組數的組合', async () => {
  answers['/api/next?category=B649'] = { ...NEXT, expired: true }
  await start('#/next')
  expect(app.get('.notice').text()).toContain('已經過了更新時間')
  await app.get('input[name=groups][value="1"]').setValue()
  expect(app.findAll('article h2').map((item) => item.text())).toEqual(['single'])
})

test('還沒有產生的類別直接說明', async () => {
  await start('#/next?category=T539')
  expect(app.get('.empty').text()).toContain('T539 的下期組合尚未產生')
})

test('系統狀態列出資料、空間與中斷的工作，並提醒資料過舊', async () => {
  await start('#/status')
  const text = app.text()
  expect(text).toContain('115000011')
  expect(text).toContain('還沒有資料')
  expect(text).toContain('低於 5.0 GB')
  expect(text).toContain('111 MB')
  expect(text).toContain('已中斷，重新執行會接續')
  expect(app.get('.notice').text()).toContain('B649')
  expect(app.get('.notice').text()).not.toContain('P638')
})

test('數字格式', () => {
  expect([points(0.0231), points(-0.0231), points(0.00001)]).toEqual(['+2.31', '−2.31', '0.00'])
  expect(size(1.25e10)).toBe('12.5 GB')
  expect(daysSince('2026-12-20', new Date('2026-12-30T12:00:00').getTime())).toBe(10)
})
