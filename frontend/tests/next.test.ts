import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import type { HistoryPage, NextPage, PreviousResultPage, Proposed, SystemStatus } from '../src/api'
import App from '../src/App.vue'
import { daysSince, points, size } from '../src/format'

const proposal = (title: string, expected: number, changes: Partial<Proposed> = {}): Proposed => ({
  title,
  code: `B-${title}`,
  groups: 5,
  expected,
  baseline: 0.1455,
  structure_gain: expected - 0.1455,
  numbers: [
    [1, 2, 3, 4, 5, 26],
    [7, 8, 9, 10, 11, 12],
  ],
  seconds: null,
  strategies: [{ code: `B-${title}`, title, reason: null }],
  ...changes,
})
const NEXT: NextPage = {
  category: 'B649',
  source: '資料庫',
  period: 116000001,
  closes_at: '2027-01-01T20:00:00+08:00',
  fixed_at: '2026-12-31T10:00:00+08:00',
  seen_until: 115000118,
  expired: false,
  groups: 5,
  sizes: [
    { groups: 1, strategies: 1 },
    { groups: 5, strategies: 3 },
  ],
  skipped: {},
  proposals: [
    proposal('high', 0.153, {
      strategies: [
        { code: 'B-0001', title: 'alpha', reason: null },
        { code: 'B-0002', title: 'beta', reason: '參數用到未來資料：測試原因' },
      ],
    }),
    proposal('low', 0.14),
  ],
}
const STATUS: SystemStatus = {
  version: '0.1.0',
  free_bytes: 1.2e9,
  database_bytes: 111e6,
  database_changed_at: '2026-12-30T15:11:00Z',
  backup: null,
  backup_unavailable: false,
  parallel_day: 1,
  nightly: {
    result: '成功', at: '2026-12-30T22:05:00+08:00', reason: '完成。', overdue: false,
    copy_result: '沒有另存', copy_result_at: null, copy_last_success_at: null, copy_overdue: false,
  },
  tracking: [],
  categories: [
    { category: 'B649', periods: 2093, last: 115000011, last_date: '2026-02-06', strategies: 409, scored: 492555, missing: 351353, next_period: 115000012, ahead: 0, waiting: 409 },
    { category: 'P638', periods: 0, last: null, last_date: null, strategies: 0, scored: 0, missing: 0, next_period: null, ahead: 0, waiting: 0 },
  ],
  work: [{ title: '補算缺少的期數', running: false }],
  backfill: { running: false, stopping: false, done: 0, total: null, problems: [], error: null },
  intake: null,
}

const previous = (
  category: string,
  groups: number | null,
  changes: Partial<PreviousResultPage> = {},
): PreviousResultPage => ({
  category,
  period: category === 'T539' ? null : 116000001,
  date: category === 'T539' ? null : '2027-01-01',
  numbers: category === 'P638' ? [1, 2, 3, 7, 8, 9] : [1, 2, 3, 4, 5, 6],
  second: category === 'P638' ? 2 : category === 'B649' ? 7 : null,
  groups,
  sizes: [{ groups: groups ?? 5, strategies: 1 }],
  strategies: 1,
  successes: 1,
  rate: 1,
  expected: 0.375,
  fixed: 1,
  missing: 0,
  missing_reasons: {},
  winners: [{ code: `${category[0]}-0001`, title: 'sample strategy', groups: groups ?? 1 }],
  message: category === 'T539' ? '還沒有切換後的期次。' : null,
  ...changes,
})

const historyPage = (
  category: string,
  records: HistoryPage['records'],
  changes: Partial<HistoryPage> = {},
): HistoryPage => ({ category, records, more: false, found: null, message: null, ...changes })

let answers: Record<string, unknown>
let app: VueWrapper

beforeEach(() => {
  answers = {
    '/api/next?category=B649': NEXT,
    '/api/next?category=B649&groups=1': {
      ...NEXT,
      groups: 1,
      proposals: [proposal('single', 0.03, { groups: 1 })],
    },
    '/api/next?category=P638': {
      ...NEXT,
      category: 'P638',
      groups: 2,
      sizes: [{ groups: 2, strategies: 1 }],
      proposals: [
        proposal('pair', 0.05, {
          groups: 2,
          seconds: [2, 7],
          strategies: [{ code: 'P-0001', title: 'pair', reason: null }],
        }),
      ],
    },
    '/api/next?category=T539': {
      ...NEXT,
      category: 'T539',
      source: null,
      fixed_at: null,
      groups: null,
      sizes: [],
      proposals: [],
    },
    '/api/status': STATUS,
    '/api/previous-result?category=B649': previous('B649', null, {
      strategies: 528,
      successes: 93,
      rate: 93 / 528,
      expected: 0.208,
      fixed: 528,
      winners: [{ code: 'B-0001', title: '達標策略', groups: 1 }],
    }),
    '/api/previous-result?category=B649&groups=5': previous('B649', 5, { strategies: 76, successes: 15 }),
    '/api/previous-result?category=P638': previous('P638', null),
    '/api/previous-result?category=T539': previous('T539', null),
    '/api/history?category=B649': historyPage(
      'B649',
      [{ period: 116000001, date: '2027-01-01', numbers: [1, 2, 3, 4, 5, 6], second: 7 }],
      { more: true },
    ),
    '/api/history?category=B649&period=100000025': historyPage('B649', [
      { period: 100000025, date: '2011-01-01', numbers: [8, 9, 10, 11, 12, 13], second: 14 },
    ], { found: true }),
    '/api/history?category=B649&before=116000001': historyPage('B649', [
      { period: 115000118, date: '2026-12-31', numbers: [7, 8, 9, 10, 11, 12], second: 13 },
    ]),
    '/api/levels?category=B649': {
      category: 'B649',
      periods: 750,
      levels: [
        { groups: 5, strategies: 10, baseline: 0.145, expected: 0.153, structure_gain: 0.008, code: 'B-0005', title: 'B 五組排法', note: null },
        { groups: 18, strategies: 4, baseline: 0.38, expected: 0.499, structure_gain: 0.119, code: 'B-0018', title: 'B 十八組排法', note: null },
        { groups: 19, strategies: 6, baseline: 0.39, expected: 0.501, structure_gain: 0.111, code: 'B-0019', title: 'B 十九組排法', note: null },
        { groups: 23, strategies: 3, baseline: 0.41, expected: 0.503, structure_gain: 0.093, code: 'B-0023', title: 'B 二十三組排法', note: null },
      ],
    },
    '/api/levels?category=P638': {
      category: 'P638',
      periods: 750,
      levels: [
        { groups: 5, strategies: 3, baseline: 0.5, expected: 0.543, structure_gain: 0.043, code: 'P-0005', title: 'P 五組排法', note: null },
        { groups: 9, strategies: 2, baseline: 0.72, expected: 0.8194, structure_gain: 0.0994, code: 'P-0009', title: 'P 九組排法', note: null },
      ],
    },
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

test('顯示期號、截止與固定時間、合併策略與無名次原因，並可複製', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  vi.stubGlobal('navigator', { clipboard: { writeText } })
  await start('#/next')
  const text = app.text()
  expect(text).toContain('第 116000001 期')
  expect(text).toContain('截止')
  expect(text).toContain('固定，只用到 115000118 期以前的資料')
  expect(text).toContain('沒有策略能預測下一期')
  expect(text).toContain('2 個策略的組合相同')
  expect(text).toContain('alpha')
  expect(text).toContain('beta')
  expect(text).toContain('參數用到未來資料：測試原因')
  expect(text).not.toContain('舊系統')
  expect(app.findAll('.notice').some((notice) => notice.text().includes('已過截止時間'))).toBe(false)
  await app.get('article button').trigger('click')
  await flushPromises()
  expect(writeText).toHaveBeenCalledWith('01 02 03 04 05 26\n07 08 09 10 11 12')
  expect(app.get('article button').text()).toBe('已複製')
})

test('只在 1 到 3 月、而且會加開的類別，提醒日期可能提早', async () => {
  const words = '春節加開時可能提早'
  await start('#/next')
  expect(app.text()).toContain(words)
  app.unmount()
  await start('#/next?category=P638')
  expect(app.text()).toContain('第 116000001 期')
  expect(app.text()).not.toContain(words)
  app.unmount()
  answers['/api/next?category=B649'] = { ...NEXT, closes_at: '2027-04-02T20:00:00+08:00' }
  await start('#/next')
  expect(app.text()).toContain('第 116000001 期')
  expect(app.text()).not.toContain(words)
})

test('P638 顯示與複製都包含第二區', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  vi.stubGlobal('navigator', { clipboard: { writeText } })
  await start('#/next?category=P638')
  expect(app.text()).toContain('＋02')
  expect(app.text()).toContain('＋07')
  await app.get('article button').trigger('click')
  await flushPromises()
  expect(writeText).toHaveBeenCalledWith('01 02 03 04 05 26 ＋ 02\n07 08 09 10 11 12 ＋ 07')
})

test('超過 10 列先顯示 10 列，按顯示更多才會展開', async () => {
  const many = Array.from({ length: 12 }, (_, index) =>
    proposal(`s${String(index + 1).padStart(2, '0')}`, 0.2 - index * 0.001),
  )
  answers['/api/next?category=B649'] = { ...NEXT, proposals: many }
  await start('#/next')
  expect(app.findAll('article.proposal')).toHaveLength(10)
  await app.findAll('button').find((b) => b.text().includes('顯示更多'))!.trigger('click')
  await flushPromises()
  expect(app.findAll('article.proposal')).toHaveLength(12)
  await app.findAll('button').find((b) => b.text().includes('只看前 10 列'))!.trigger('click')
  await flushPromises()
  expect(app.findAll('article.proposal')).toHaveLength(10)
})

test('過截止時間、跳過狀態、分開顯示，換組數會重新讀取', async () => {
  answers['/api/next?category=B649'] = {
    ...NEXT,
    expired: true,
    skipped: { 失敗: 2, 組數不同: 1 },
  }
  await start('#/next')
  const notices = app.findAll('.notice').map((node) => node.text())
  expect(notices[0]).toContain('已過截止時間')
  expect(notices[0]).toContain('已固定的組合')
  expect(notices[1]).toContain('失敗 2 個、組數不同 1 個')
  await app.get('input[name=groups][value="1"]').setValue()
  await flushPromises()
  expect(app.findAll('article h2').map((item) => item.text())).toEqual(['single'])
})

test('還沒固定的類別引導到系統狀態頁更新', async () => {
  await start('#/next?category=T539')
  const empty = app.get('.empty').text()
  expect(empty).toContain('還沒有事前固定的組合')
  expect(empty).toContain('系統狀態')
  expect(empty).toContain('更新到最新')
  expect(app.text()).toContain('還沒有切換後的期次。')
})

test('上一期結果列出單期數字、固定提醒與達標策略詳情連結', async () => {
  await start('#/next')
  await flushPromises()
  expect(app.find('.result-panel').text()).toContain('選定 5 組')
  expect(app.find('.result-panel').text()).toContain('15 / 76')
  await app.findAll('button').find((button) => button.text() === '查看全部組數')!.trigger('click')
  await flushPromises()
  const text = app.text()
  expect(app.find<HTMLInputElement>('input[value="5"]').element.checked).toBe(true)
  expect(text).toContain('上一期結果')
  expect(text).toContain('只有一期，達標多半是碰巧，不能用來挑策略。')
  expect(text).toContain('有成績策略528')
  expect(text).toContain('93 / 528')
  expect(text).toContain('20.80%')
  expect(text).toContain('B-0001 · 達標策略')
  expect(
    app
      .findAll('a')
      .some((link) => link.attributes('href')?.includes('groups=1&strategy=B-0001')),
  ).toBe(true)
})

test('歷期號碼可以展開、找期號與繼續載入，不出現策略成績', async () => {
  await start('#/next')
  await app.findAll('button').find((button) => button.text() === '展開歷期號碼')!.trigger('click')
  await flushPromises()
  expect(app.find('.history-panel').text()).toContain('第 116000001 期')
  expect(app.find('.history-panel').text()).not.toContain('達標數')

  await app.get('#history-period').setValue('100000025')
  await app.get('form.history-search').trigger('submit')
  await flushPromises()
  expect(app.find('.history-panel').text()).toContain('第 100000025 期')
  expect(app.find('.history-panel').text()).toContain('2011-01-01')
  expect(app.find('.history-panel').text()).not.toContain('達標率')

  await app.findAll('button').find((button) => button.text() === '回到最新')!.trigger('click')
  await flushPromises()
  await app.findAll('button').find((button) => button.text() === '載入較早期次')!.trigger('click')
  await flushPromises()
  expect(app.text()).toContain('第 115000118 期')
})

test('重複查同一期、輸入錯誤後回到最新，號碼都不會消失', async () => {
  await start('#/next')
  const panel = () => app.find('.history-panel').text()
  await app.findAll('button').find((button) => button.text() === '展開歷期號碼')!.trigger('click')
  await flushPromises()
  await app.get('#history-period').setValue('100000025')
  for (let time = 0; time < 2; time += 1) {
    await app.get('form.history-search').trigger('submit')
    await flushPromises()
    expect(panel()).toContain('第 100000025 期')
  }
  for (let time = 0; time < 2; time += 1) {
    await app.findAll('button').find((button) => button.text() === '回到最新')?.trigger('click')
    await flushPromises()
    expect(panel()).toContain('第 116000001 期')
    await app.get('#history-period').setValue('0')
    await app.get('form.history-search').trigger('submit')
    await flushPromises()
    expect(panel()).toContain('請輸入有效期號。')
  }
})

test('找不到的歷期號碼說明原因，沒有策略時顯示原因', async () => {
  answers['/api/next?category=B649&groups=5'] = NEXT
  answers['/api/previous-result?category=B649&groups=5'] = previous('B649', 5, {
    strategies: 0,
    successes: 0,
    rate: null,
    expected: null,
    fixed: 0,
    missing: 0,
    winners: [],
    message: '5 組沒有啟用中的策略。',
  })
  answers['/api/history?category=B649&period=999999999'] = historyPage('B649', [], {
    found: false,
    message: '找不到 B649 第 999999999 期。',
  })
  await start('#/next?groups=5')
  await app.findAll('button').find((button) => button.text() === '展開歷期號碼')!.trigger('click')
  await app.get('#history-period').setValue('999999999')
  await app.get('form.history-search').trigger('submit')
  await flushPromises()
  expect(app.find('.result-panel').text()).toContain('5 組沒有啟用中的策略。')
  expect(app.find('.history-panel').text()).toContain('找不到 B649 第 999999999 期。')
})

test('組數對照收合時不讀取，展開後顯示期望值、目標組數與目前組數', async () => {
  const requested: string[] = []
  vi.stubGlobal('fetch', async (path: string) => {
    requested.push(path)
    return { ok: true, json: async () => answers[path] }
  })
  await start('#/next')
  expect(requested).not.toContain('/api/levels?category=B649')

  await app.get('button.toggle').trigger('click')
  await flushPromises()
  expect(requested).toContain('/api/levels?category=B649')
  expect(app.text()).toContain('這是排法的期望值，不是預測；實際結果會上下浮動。')
  expect(app.text()).toContain('最少 19 組，期望達標率 50.10%')
  expect(app.text()).toContain('B 十九組排法（B-0019）')
  expect(app.findAll('tbody tr').find((row) => row.text().includes('5 組'))?.attributes('aria-current')).toBe('true')

  await app.findAll('tbody tr').find((row) => row.text().includes('19 組'))!.trigger('click')
  await flushPromises()
  expect(app.findAll('tbody tr').find((row) => row.text().includes('19 組'))?.attributes('aria-current')).toBe('true')
  expect(requested).toContain('/api/next?category=B649&groups=19')
})

test('組數對照回報不合法與達不到的目標，不送出查詢', async () => {
  const requested: string[] = []
  vi.stubGlobal('fetch', async (path: string) => {
    requested.push(path)
    return { ok: true, json: async () => answers[path] }
  })
  await start('#/next')
  await app.get('button.toggle').trigger('click')
  await flushPromises()
  const input = app.get('input[name=target-rate]')
  await input.setValue('abc')
  expect(app.text()).toContain('請輸入有效的數字。')
  await input.setValue('0')
  expect(app.text()).toContain('達標率範圍是 1% 到 99.9%。')
  await input.setValue('99.9')
  expect(app.text()).toContain('目前最高是 50.30%（23 組）')
  expect(requested.filter((path) => path.startsWith('/api/levels?'))).toEqual([
    '/api/levels?category=B649',
  ])
})

test('總組數 10 顯示三類彩種的集中與分散機率，並分別標出最佳目標', async () => {
  const targetProbability = {
    B649: { concentrated: 0.293, distributed: 0.27 },
    P638: { concentrated: 0.848, distributed: 0.715 },
    T539: { concentrated: 0.816, distributed: 0.702 },
  } as const

  for (const [category, rates] of Object.entries(targetProbability)) {
    const oneGroupRate = 1 - (1 - rates.distributed) ** (1 / 10)
    answers[`/api/levels?category=${category}`] = {
      category,
      periods: 750,
      levels: [
        { groups: 1, strategies: 1, baseline: 0, expected: oneGroupRate, structure_gain: null, code: null, title: null, note: null },
        { groups: 10, strategies: 1, baseline: 0, expected: rates.concentrated, structure_gain: null, code: null, title: null, note: null },
      ],
    }
    await start(`#/next${category === 'B649' ? '' : `?category=${category}`}`)
    await app.get('button.toggle').trigger('click')
    await flushPromises()

    const plans = app.findAll('.plan-option')
    const concentrated = plans.find((card) => card.text().includes('每期 10 組，共 1 期'))!
    const distributed = plans.find((card) => card.text().includes('每期 1 組，共 10 期'))!
    expect(concentrated.findAll('dd')[1]!.text()).toBe(`${(rates.concentrated * 100).toFixed(1)}%`)
    expect(distributed.findAll('dd')[1]!.text()).toBe(`${(rates.distributed * 100).toFixed(1)}%`)
    expect(concentrated.text()).toContain('至少一次最高')
    expect(distributed.text()).toContain('平均期數最高')

    app.unmount()
  }
})

test('固定種子的 20 個總組數輸入都符合獨立試算', async () => {
  const levelRates = Array.from({ length: 20 }, (_, index) =>
    index === 6 ? null : 0.025 + index * 0.022,
  )
  answers['/api/levels?category=B649'] = {
    category: 'B649',
    periods: 750,
    levels: levelRates.map((expected, index) => ({
      groups: index + 1,
      strategies: 1,
      baseline: 0,
      expected,
      structure_gain: null,
      code: null,
      title: null,
      note: null,
    })),
  }
  await start('#/next')
  await app.get('button.toggle').trigger('click')
  await flushPromises()

  let seed = 0x2acaaa2
  const totals = Array.from({ length: 20 }, () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
    return (seed % 100) + 1
  })
  const input = app.get('input[name=total-groups]')
  for (const total of totals) {
    await input.setValue(String(total))
    const expected = levelRates.flatMap((probability, index) => {
      const groups = index + 1
      if (probability === null || total % groups !== 0) return []
      const periods = total / groups
      return [[
        `每期 ${groups} 組，共 ${periods} 期`,
        `${(probability * 100).toFixed(1)}%`,
        `${((1 - (1 - probability) ** periods) * 100).toFixed(1)}%`,
        `${(periods * probability).toFixed(2)} 期`,
      ]]
    })
    const actual = app.findAll('.plan-option').map((card) => [
      card.find('h4').text(),
      ...card.findAll('dd').map((cell) => cell.text()),
    ])
    expect(actual, `總組數 ${total}`).toEqual(expected)
  }
})

test('總組數試算說明空白、零、小數和過大輸入', async () => {
  await start('#/next')
  await app.get('button.toggle').trigger('click')
  await flushPromises()
  const input = app.get('input[name=total-groups]')

  await input.setValue('')
  expect(app.text()).toContain('請輸入總組數（1 到 1,000,000 的整數）。')
  await input.setValue('0')
  expect(app.text()).toContain('總組數至少要 1。')
  await input.setValue('2.5')
  expect(app.text()).toContain('總組數必須是整數，請移除小數。')
  await input.setValue('1000001')
  expect(app.text()).toContain('總組數不可超過 1,000,000。')
})

test('組數對照切換類別時隱藏舊資料並重新讀取', async () => {
  await start('#/next')
  await app.get('button.toggle').trigger('click')
  await flushPromises()

  let release!: () => void
  const waiting = new Promise<void>((resolve) => {
    release = resolve
  })
  const requested: string[] = []
  vi.stubGlobal('fetch', async (path: string) => {
    requested.push(path)
    if (path === '/api/levels?category=P638') await waiting
    return { ok: true, json: async () => answers[path] }
  })
  await app.get('input[name=category][value=P638]').setValue(true)
  await flushPromises()
  expect(requested).toContain('/api/levels?category=P638')
  expect(app.text()).toContain('讀取中…')
  expect(app.text()).not.toContain('B 二十三組排法')

  release()
  await flushPromises()
  expect(app.text()).toContain('P 九組排法（P-0009）')
  expect(app.text()).not.toContain('B 二十三組排法')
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
