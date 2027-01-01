import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, test, vi } from 'vitest'

import type { SystemStatus } from '../src/api'
import { moment } from '../src/format'
import StatusView from '../src/views/StatusView.vue'

const status: SystemStatus = {
  version: '0.1.0', free_bytes: 1e11, database_bytes: 1e8,
  database_changed_at: '2026-12-31T12:00:00+08:00',
  backup: null, backup_unavailable: false, parallel_day: 1,
  categories: [], work: [],
  nightly: {
    result: '沒有紀錄', at: null, reason: '還沒有自動更新的紀錄。', overdue: false,
    copy_result: '沒有另存', copy_result_at: null, copy_last_success_at: null, copy_overdue: false,
  },
  tracking: [],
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
  expect(view.text()).toContain('共 0 份')
  expect(view.text()).toContain('沒有另存')
  expect(view.text()).toContain('第 1 天，共 14 天')
  view.unmount()
})

test('顯示備份時間、大小及過期提醒，第十四天仍顯示進度', async () => {
  const view = await show({
    backup: { time: '2027-01-01T12:00:00+08:00', size: 12000000, overdue: true, count: 7, oldest: '2026-12-25T12:00:00+08:00' },
    parallel_day: 14,
  })
  expect(view.text()).toContain('12 MB')
  expect(view.text()).toContain('共 7 份')
  expect(view.text()).toContain('2026-12-25')
  expect(view.text()).toContain('2027-01-01')
  expect(view.text()).toContain('共 7 份，最早')
  expect(view.text()).toContain('備份已超過 2 天')
  expect(view.text()).toContain('第 14 天，共 14 天')
  view.unmount()
})

test('剛好兩天不提醒，第十五天可以比對', async () => {
  const view = await show({
    backup: { time: '2027-01-01T12:00:00+08:00', size: 12000000, overdue: false, count: 1, oldest: '2027-01-01T12:00:00+08:00' },
    parallel_day: 15,
  })
  expect(view.text()).toContain('共 1 份')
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

test.each([
  ['沒有紀錄', null, false],
  ['沒有跑完', '2027-01-01T22:00:00+08:00', false],
  ['失敗', '2027-01-01T22:00:00+08:00', true],
  ['成功', '2027-01-01T22:00:00+08:00', true],
])('自動更新：%s', async (result, at, overdue) => {
  const view = await show({
    nightly: {
      result,
      at,
      reason: '一句原因。',
      overdue,
      copy_result: '沒有另存',
      copy_result_at: null,
      copy_last_success_at: null,
      copy_overdue: false,
    },
  })
  expect(view.text()).toContain(result)
  expect(view.text()).toContain('一句原因。')
  expect(view.text().includes('超過 26 小時沒有更新')).toBe(overdue)
  view.unmount()
})

test('切換後追蹤列出數字與限制', async () => {
  const view = await show({
    tracking: [
      { category: 'B649', periods: 3, fixed: 2, rate: 0.5, expected: 0.4, difference: 0.1 },
      { category: 'P638', periods: 0, fixed: 0, rate: null, expected: null, difference: null },
    ],
  })
  const rows = view.findAll('tbody tr').map((row) => row.text().replace(/\s+/g, ''))
  expect(rows).toContain('B6493250.00%40.00%▲+10.00')
  expect(rows).toContain('P63800———')
  expect(view.text()).toContain('不能用來判斷策略有效')
  view.unmount()
})

test('更新到哪一期與還沒計算放在最前面', async () => {
  const view = await show()
  const heads = view.find('table').findAll('th').map((cell) => cell.text())
  expect(heads.slice(0, 3)).toEqual(['類別', '更新到', '還沒計算'])
  expect(view.get('[role="region"][aria-label="各類別資料完整欄位"]').attributes('tabindex')).toBe('0')
  expect(view.get('[role="region"][aria-label="切換後追蹤完整欄位"]').attributes('tabindex')).toBe('0')
  view.unmount()
})


test.each(['已另存並核對', '另存失敗', '沒有另存'])('顯示另存結果：%s', async (copy_result) => {
  const view = await show({ nightly: { ...status.nightly, copy_result } })
  expect(view.text()).toContain(copy_result)
  view.unmount()
})

test('顯示另存結果時間與超過兩天提醒', async () => {
  const resultAt = '2027-01-02T12:00:00+08:00'
  const view = await show({
    nightly: {
      ...status.nightly,
      copy_result: '已另存並核對，但舊的另存沒有清掉',
      copy_result_at: resultAt,
      copy_last_success_at: resultAt,
      copy_overdue: true,
    },
  })

  expect(view.text()).toContain('已另存並核對，但舊的另存沒有清掉')
  expect(view.text()).toContain(moment(resultAt))
  expect(view.text()).toContain('另存已超過 2 天')
  view.unmount()
})

test('另存失敗時顯示失敗時間和最近一次成功時間', async () => {
  const fakeDestination = 'fake-copy-destination'
  const resultAt = '2027-01-02T19:01:00+08:00'
  const lastSuccessAt = '2027-01-01T07:31:00+08:00'
  const view = await show({
    nightly: {
      ...status.nightly,
      copy_result: '另存失敗',
      copy_result_at: resultAt,
      copy_last_success_at: lastSuccessAt,
      copy_overdue: true,
      copy_destination: fakeDestination,
    } as SystemStatus['nightly'],
  })

  expect(view.text()).toContain('另存失敗')
  expect(view.text()).toContain(`最近一次成功：${moment(lastSuccessAt)}`)
  expect(view.text()).toContain('另存已超過 2 天')
  expect(view.text()).not.toContain(fakeDestination)
  const copy = view.findAll('dd').find((row) => row.text().includes('另存失敗'))
  expect(copy?.text()).toContain(
    `另存失敗，${moment(resultAt)}；最近一次成功：${moment(lastSuccessAt)}`,
  )
  view.unmount()
})
