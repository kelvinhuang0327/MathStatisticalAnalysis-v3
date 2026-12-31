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
  free_bytes: 1.2e9,
  database_bytes: 111e6,
  database_changed_at: '2026-12-30T15:11:00Z',
  categories: [
    { category: 'B649', periods: 2093, last: 115000011, last_date: '2026-02-06', strategies: 409, scored: 492555, missing: 351353, next_period: 115000012, ahead: 0, waiting: 409 },
    { category: 'P638', periods: 0, last: null, last_date: null, strategies: 0, scored: 0, missing: 0, next_period: null, ahead: 0, waiting: 0 },
  ],
  work: [{ title: '把舊正式庫轉進新資料庫', running: false }],
  backfill: { running: false, stopping: false, done: 0, total: null, problems: [], error: null },
  intake: null,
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
  expect(text).toContain('空間偏少')
  expect(text).toContain('111 MB')
  expect(text).toContain('已中斷，重新執行會接續')
  expect(app.get('.notice').text()).toContain('B649')
  expect(app.get('.notice').text()).not.toContain('P638')
})

test('補算可以開始、看進度與停止', async () => {
  vi.useFakeTimers()
  const sent: string[] = []
  vi.stubGlobal('fetch', async (path: string, options: RequestInit = {}) => {
    if (options.method) {
      sent.push(`${options.method} ${path} ${JSON.stringify(options.headers)}`)
      const running = options.method === 'POST'
      answers['/api/status'] = {
        ...STATUS,
        backfill: { ...STATUS.backfill, running, done: 1200, total: 351353 },
      }
    }
    return { ok: true, json: async () => answers[path] }
  })
  await start('#/status')
  expect(app.text()).toContain('還有 351,353 筆沒有計算，下一期還有 409 個策略沒有事前固定。')
  const press = async (name: string) => {
    await app.findAll('button').find((button) => button.text() === name)!.trigger('click')
    await flushPromises()
  }
  await press('補算')
  expect(app.text()).toContain('已完成 1,200 /')
  answers['/api/status'] = {
    ...STATUS,
    backfill: { ...STATUS.backfill, running: true, done: 5000, total: 351353 },
  }
  await vi.advanceTimersByTimeAsync(2100)
  expect(app.text()).toContain('已完成 5,000 /')
  await press('停止')
  expect(app.text()).not.toContain('已完成')
  const headers = '{"X-MSA":"1","Content-Type":"application/json"}'
  expect(sent).toEqual([
    `POST /api/backfill ${headers}`,
    `DELETE /api/backfill ${headers}`,
  ])
  vi.useRealTimers()
})

test('全部算過、只剩下一期還沒固定時，仍然可以補算', async () => {
  const [first, second] = STATUS.categories as [SystemStatus['categories'][0], SystemStatus['categories'][0]]
  const button = () => app.findAll('button').find((item) => item.text() === '補算')!
  answers['/api/status'] = { ...STATUS, categories: [{ ...first, missing: 0 }, second] }
  await start('#/status')
  expect(button().attributes('disabled')).toBeUndefined()
  expect(app.text()).not.toContain('筆沒有計算')
  app.unmount()
  answers['/api/status'] = {
    ...STATUS, categories: [{ ...first, missing: 0, ahead: 409, waiting: 0 }, second],
  }
  await start('#/status')
  expect(button().attributes('disabled')).toBeDefined()
  expect(app.text()).toContain('每一期都算過了')
  const cells = app.findAll('tbody tr')[0]!.findAll('td').map((cell) => cell.text())
  expect(cells.slice(-2)).toEqual(['115000012', '409'])
})

test('沒有補算的策略會列出原因', async () => {
  answers['/api/status'] = {
    ...STATUS,
    backfill: { ...STATUS.backfill, done: 5, total: 9, problems: ['B649 x：重算的結果和存好的不同，沒有補算'] },
  }
  await start('#/status')
  expect(app.text()).toContain('有 1 個問題')
  expect(app.text()).toContain('重算的結果和存好的不同')
})

const option = (source: string, numbers: number[]) => ({
  category: 'B649', period: 115000113, date: '2026-12-11', numbers, second: 7, source,
})

test('更新到最新：列出新增、缺期與不同的內容，選了才會送出', async () => {
  const sent: [string, unknown][] = []
  vi.stubGlobal('fetch', async (path: string, options: RequestInit = {}) => {
    if (options.method) sent.push([path, JSON.parse(String(options.body ?? 'null'))])
    if (path === '/api/update')
      answers['/api/status'] = {
        ...STATUS,
        intake: {
          added: { B649: 7, T539: 0 },
          gaps: { T539: 115000300 },
          problems: ['連不上官方網站'],
          conflicts: [
            {
              category: 'B649', period: 115000113, fixed: false,
              options: [option('目前使用的', [1, 2, 3, 4, 5, 6]), option('官方網站', [1, 2, 3, 4, 5, 8])],
            },
          ],
        },
      }
    return { ok: true, json: async () => answers[path] }
  })
  const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValue(true)
  vi.stubGlobal('confirm', confirm)
  await start('#/status')
  await app.findAll('button').find((button) => button.text() === '更新到最新')!.trigger('click')
  await flushPromises()
  const text = app.text()
  expect(text).toContain('新增 B649 7 期。')
  expect(text).toContain('T539 缺第 115000300 期')
  expect(text).toContain('連不上官方網站')
  expect(text).toContain('官方網站：2026-12-11　1、2、3、4、5、8 ＋ 7')
  const pick = async (index: number) => {
    await app.findAll('fieldset button')[index]!.trigger('click')
    await flushPromises()
  }
  await pick(1) // 取消確認就不送出
  expect(sent.length).toBe(1)
  await pick(1)
  await pick(0) // 保留目前的不必確認
  expect(confirm).toHaveBeenCalledTimes(2)
  const { source: _, ...chosen } = option('', [1, 2, 3, 4, 5, 8])
  expect(sent[1]).toEqual(['/api/choices', chosen])
})

test('手動輸入先檢查號碼的個數', async () => {
  const sent: unknown[] = []
  vi.stubGlobal('fetch', async (path: string, options: RequestInit = {}) => {
    if (options.method) sent.push(JSON.parse(String(options.body)))
    return { ok: true, json: async () => answers[path] }
  })
  await start('#/status')
  expect((app.get('input[name=period]').element as HTMLInputElement).value).toBe('115000012')
  await app.get('input[name=date]').setValue('2026-02-10')
  await app.get('input[name=numbers]').setValue('1 2 3 4 5')
  await app.get('input[name=second]').setValue('7')
  await app.get('form').trigger('submit')
  await flushPromises()
  expect(app.text()).toContain('B649 要輸入 6 個號碼')
  expect(sent).toEqual([])
  await app.get('input[name=numbers]').setValue('1, 2、3 4 5 06')
  await app.get('form').trigger('submit')
  await flushPromises()
  expect(sent).toEqual([
    { category: 'B649', period: 115000012, date: '2026-02-10', numbers: [1, 2, 3, 4, 5, 6], second: 7 },
  ])
})

test('數字格式', () => {
  expect([points(0.0231), points(-0.0231), points(0.00001)]).toEqual(['+2.31', '−2.31', '0.00'])
  expect(size(1.25e10)).toBe('12.5 GB')
  expect(daysSince('2026-12-20', new Date('2026-12-30T12:00:00').getTime())).toBe(10)
})
