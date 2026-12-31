import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, test, vi } from 'vitest'

import type { Intake, SystemStatus } from '../src/api'
import StatusView from '../src/views/StatusView.vue'

const status: SystemStatus = {
  version: '0.1.0', free_bytes: 1e11, database_bytes: 1e8,
  database_changed_at: '2026-12-31T12:00:00+08:00',
  backup: null, backup_unavailable: false, parallel_day: 1,
  categories: [], work: [],
  backfill: { running: false, stopping: false, done: 0, total: null, problems: [], error: null },
  intake: null,
}

afterEach(() => vi.unstubAllGlobals())

async function show(changes: Partial<SystemStatus> = {}) {
  vi.stubGlobal('fetch', async () => ({ ok: true, json: async () => ({ ...status, ...changes }) }))
  const view = mount(StatusView)
  await flushPromises()
  return view
}

test('沒有備份與並行第一天', async () => {
  const view = await show()
  expect(view.text()).toContain('還沒有備份')
  expect(view.text()).toContain('第 1 天，共 14 天')
  view.unmount()
})

test('顯示備份時間、大小及過期提醒，第十四天仍顯示進度', async () => {
  const view = await show({
    backup: { time: '2027-01-01T12:00:00+08:00', size: 12000000, overdue: true },
    parallel_day: 14,
  })
  expect(view.text()).toContain('12 MB')
  expect(view.text()).toContain('2027-01-01')
  expect(view.text()).toContain('備份已超過 2 天')
  expect(view.text()).toContain('第 14 天，共 14 天')
  view.unmount()
})

test('剛好兩天不提醒，第十五天可以比對', async () => {
  const view = await show({
    backup: { time: '2027-01-01T12:00:00+08:00', size: 12000000, overdue: false },
    parallel_day: 15,
  })
  expect(view.text()).not.toContain('備份已超過 2 天')
  expect(view.text()).toContain('已滿 14 天，可以執行比對')
  view.unmount()
})

test('讀不到備份資料夾時其餘狀態仍顯示', async () => {
  const view = await show({ backup_unavailable: true })
  expect(view.text()).toContain('無法讀取備份資料夾')
  expect(view.text()).toContain('第 1 天，共 14 天')
  expect(view.text()).toContain('資料庫')
  view.unmount()
})

test('跨程序待處理衝突會顯示並停用更新、手動加入與補算', async () => {
  const intake: Intake = {
    added: {},
    gaps: {},
    problems: [],
    conflicts: [
      {
        category: 'T539',
        period: 115000102,
        fixed: false,
        options: [
          {
            category: 'T539',
            period: 115000102,
            date: '2026-12-31',
            numbers: [1, 2, 3, 4, 5],
            second: null,
            source: '官方網站',
          },
        ],
      },
    ],
  }
  const view = await show({ intake })

  expect(view.text()).toContain('有期次內容尚待處理')
  expect(view.get('button').text()).toBe('更新到最新')
  expect(view.get('button').element).toHaveProperty('disabled', true)
  const conflictChoice = view.findAll('button').find((button) => button.text() === '用這個')
  expect(conflictChoice?.element).toHaveProperty('disabled', false)
  const backfill = view.findAll('button').find((button) => button.text() === '補算')
  expect(backfill?.element).toHaveProperty('disabled', true)

  await view.get('summary').trigger('click')
  await flushPromises()
  const manual = view.findAll('button').find((button) => button.text() === '加入')
  expect(manual?.element).toHaveProperty('disabled', true)
  view.unmount()
})
