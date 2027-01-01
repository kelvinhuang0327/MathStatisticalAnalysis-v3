import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import type { Measured, Options, RankingPage, StrategyPage } from '../src/api'
import App from '../src/App.vue'

const OPTIONS: Options = {
  windows: [
    { id: '750', label: '近 750 期' },
    { id: 'all', label: '全期' },
  ],
  categories: [
    { category: 'B649', groups: [{ groups: 1, strategies: 1 }, { groups: 5, strategies: 14 }] },
    { category: 'P638', groups: [{ groups: 7, strategies: 1 }] },
  ],
}

function row(index: number, changes: Partial<Measured> = {}): Measured {
  return {
    code: `B-${String(index).padStart(4, '0')}`,
    title: `method ${index}`,
    rank: index,
    reason: null,
    evaluated: 750,
    missing: 0,
    successes: 200 - index,
    rate: (200 - index) / 750,
    difference: 0.02,
    expected: 0.15,
    structure_gain: 0.03,
    prediction_gain: -0.01,
    same_as: null,
    luck_chance: null,
    distinct_groups: null,
    ...changes,
  }
}

function page(rows: Measured[], beyond_luck = 0): RankingPage {
  return {
    category: 'B649', groups: 5, window: '750', periods: 750, first: 108000066, last: 115000011,
    baseline: 0.1455, margin: 0.0252, beyond_luck, rows,
  }
}

const ROWS = [
  ...Array.from({ length: 12 }, (_, index) =>
    row(index + 1, index === 0 ? { distinct_groups: 4.7 } : index === 1 ? { distinct_groups: 4.75 } : {}),
  ),
  row(13, { rank: 1, same_as: 'B-0001' }),
  row(14, {
    rank: null,
    rate: null,
    difference: null,
    reason: '期數不足 740 / 750（暖機 10 期）',
    distinct_groups: 4.7,
  }),
]

const DETAIL: StrategyPage = {
  code: 'B-0001', title: 'method 1', category: 'B649', groups: 5,
  windows: [
    { window: '750', label: '近 750 期', periods: 750, baseline: 0.1455, margin: 0.0252, ranked: 12, result: row(1, { luck_chance: 0.022, distinct_groups: 4.7 }) },
    {
      window: 'all', label: '全期', periods: 1943, baseline: 0.14, margin: 0.015, ranked: 3,
      result: row(1, { rank: null, rate: null, reason: '期數不足 1,900 / 1,943' }),
    },
  ],
  curve: [
    { period: 97000046, evaluated: 50, rate: 0.12, baseline: 0.14 },
    { period: 108000001, evaluated: 900, rate: 0.16, baseline: 0.141 },
    { period: 115000011, evaluated: 1993, rate: 0.17, baseline: 0.142 },
  ],
  segments: [{ phase: '保留期', first: 115000012, last: 115000111, note: '封存中，不顯示成績' }],
  related: [{ relation: '不同組數', groups: 7, result: row(30, { title: 'method 1 k7' }) }],
  about: '依近期次數取前六號。',
}

const CHANCE_NOTE =
  '就算所有策略都沒有預測能力，平均每 20 張排行也約有 1 張會出現這個標示，所以單看標示不能證明策略有效。'

const RECORDS = {
  records: [
    {
      period: 115000011, date: '2026-02-06', numbers: [1, 2, 3, 4, 5, 6], second: 9,
      state: '完成', success: true, origin: '事後重算',
      groups: [{ numbers: [1, 2, 3, 40, 41, 42], second: null, hits: 3, second_hit: false, success: true }],
    },
    { period: 115000010, date: '2026-02-03', numbers: [1, 2, 3, 4, 5, 6], second: 9, state: '暖機', success: null, origin: null, groups: [] },
  ],
  more: false,
}

let answers: Record<string, () => unknown>
let asked: string[]
let app: VueWrapper

beforeEach(() => {
  asked = []
  answers = {
    '/api/options': () => OPTIONS,
    '/api/ranking': () => page(ROWS),
    '/api/strategies/B-0001': () => DETAIL,
    '/api/strategies/B-0001/periods': () => RECORDS,
  }
  vi.stubGlobal('fetch', async (path: string) => {
    asked.push(path)
    const answer = answers[path.split('?')[0]!]
    if (!answer) return { ok: false, status: 404, json: async () => ({ detail: '沒有這個策略' }) }
    return { ok: true, status: 200, json: async () => answer() }
  })
  // jsdom 還沒有對話框的開關。
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute('open', '')
  }
  localStorage.clear()
  window.history.replaceState(null, '', '#/ranking')
})
afterEach(() => {
  app.unmount()
  vi.unstubAllGlobals()
})

async function start() {
  app = mount(App, { attachTo: document.body })
  await flushPromises()
}
const button = (text: string) => app.findAll('button').find((item) => item.text().includes(text))!
const names = () => app.findAll('table.ranking tbody button').map((item) => item.text())

test('先看到前 10 個，組合相同的收成一列，沒有名次的附原因', async () => {
  await start()
  expect(app.get('[role="region"][aria-label="沒有名次策略完整欄位"]').attributes('tabindex')).toBe('0')
  expect(names()).toHaveLength(10)
  expect(app.get('table.ranking tbody tr').text()).toContain('另有 1 個策略的組合相同')
  expect(app.text()).toContain('1 個策略沒有名次')
  expect(app.text()).toContain('期數不足 740 / 750（暖機 10 期）')
  expect(app.text()).toContain('750 期（108000066 – 115000011）')
  await app.get('details summary').trigger('click')
  expect(app.get('.unranked-metrics').text()).toContain('期望達標率')
  expect(app.get('.unranked-metrics').text()).toContain('期數不足 740 / 750（暖機 10 期）')
  await app.get('details summary').trigger('click')
  await button('顯示全部 13 個').trigger('click')
  expect(names()).toHaveLength(13)
  expect(app.text()).toContain('組合與 B-0001 相同')
})

test('換條件會重新讀取並記在網址，沒有同樣組數時改用最接近的', async () => {
  await start()
  expect(asked).toContain('/api/ranking?category=B649&groups=5&window=750')
  await app.get('input[name=window][value=all]').setValue()
  await app.get('input[name=category][value=P638]').setValue()
  await flushPromises()
  expect(asked[asked.length - 1]).toBe('/api/ranking?category=P638&groups=7&window=all')
  expect(window.location.hash).toContain('category=P638')
})

test('排行重點先顯示期望達標率與兩種增益，完整欄位可展開', async () => {
  await start()
  expect(app.get('.mobile-metrics').text()).toContain('期望達標率')
  expect(app.get('.mobile-metrics').text()).toContain('結構增益')
  expect(app.get('.mobile-metrics').text()).toContain('預測增益')
  expect(app.get('.mobile-metrics').text()).toContain('個百分點')
  expect(app.get('table.ranking thead').text()).not.toContain('結構增益')
  await button('顯示增益與修正後機率').trigger('click')
  expect(app.get('table.ranking thead').text()).toContain('期望達標率')
  expect(app.get('table.ranking thead').text()).toContain('結構增益')
  expect(app.get('table.ranking tbody tr').text()).toContain('▼−1.00')
})

test('排行與策略詳情都說明標示可能只靠運氣出現', async () => {
  await start()
  const rankingNote = app.get('.gain-explainer').text()
  expect(rankingNote).toContain(CHANCE_NOTE)
  expect(rankingNote.split(CHANCE_NOTE)).toHaveLength(2)

  await app.get('table.ranking tbody button').trigger('click')
  await flushPromises()
  const detailNote = app.get('dialog .gain-explainer').text()
  expect(detailNote).toContain(CHANCE_NOTE)
  expect(detailNote.split(CHANCE_NOTE)).toHaveLength(2)
})

test('只標示平均不同組合少於名目組數 95% 的策略', async () => {
  await start()
  expect(app.text()).toContain('的策略有重複的組合，重複的不會增加達標機會。')
  expect(app.get('.mobile-metrics').text()).toContain('實際不同的組合約 4.7 組')
  expect(app.get('table.ranking tbody tr').text()).toContain('實際不同的組合約 4.7 組')
  expect(app.get('table.ranking tbody tr:nth-child(2)').text()).not.toContain('實際不同的組合')
  expect(app.get('.unranked-metrics').text()).toContain('實際不同的組合約 4.7 組')
  expect(app.get('details table tbody tr').text()).toContain('實際不同的組合約 4.7 組')
  await app.get('table.ranking tbody button').trigger('click')
  await flushPromises()
  const drawer = app.get('dialog')
  expect(drawer.text()).toContain('這個策略有重複的組合，重複的不會增加達標機會。')
  expect(drawer.get('.mobile-metrics').text()).toContain('實際不同的組合約 4.7 組')
  expect(drawer.get('tbody tr').text()).toContain('實際不同的組合約 4.7 組')
})

test('標示被收起來時不說明，按顯示全部後才說明', async () => {
  const words = '重複的不會增加達標機會'
  answers['/api/ranking'] = () =>
    page([
      ...Array.from({ length: 11 }, (_, index) => row(index + 1)),
      row(12, { distinct_groups: 3 }),
    ])
  await start()
  expect(app.text()).not.toContain(words)
  await button('顯示全部').trigger('click')
  expect(app.text()).toContain('實際不同的組合約 3.0 組')
  expect(app.text()).toContain(words)
})

test('較慢的舊請求不會蓋掉新的結果', async () => {
  await start()
  let release = (_: unknown) => {}
  answers['/api/ranking'] = () => new Promise((resolve) => (release = resolve))
  await app.get('input[name=groups][value="1"]').setValue()
  await flushPromises()
  answers['/api/ranking'] = () => page([row(1, { title: 'newer' })])
  await app.get('input[name=window][value=all]').setValue()
  await flushPromises()
  release(page([row(1, { title: 'older' })]))
  await flushPromises()
  expect(names()).toEqual(['newer'])
})

test('沒有名次的策略在詳情與相關策略都說明原因', async () => {
  const reason = '設定用到之後才有的資料：查核期號 115000011'
  const result = row(1, { rank: null, reason })
  answers['/api/strategies/B-0001'] = () => ({
    ...DETAIL,
    windows: DETAIL.windows.map((item) => ({ ...item, result })),
    related: [{ relation: '結構版', groups: 5, result: row(30, { rank: null, reason: '另一個原因' }) }],
  })
  window.history.replaceState(null, '', '#/ranking?strategy=B-0001')
  await start()
  const text = app.get('dialog').text()
  expect(text.split(reason)).toHaveLength(2) // 各期間原因相同，只列一次
  expect(text).toContain(`沒有名次：${reason}`)
  expect(text).toContain('26.53%') // 成績照樣看得到
  expect(text).toContain('另一個原因')
})

test('詳情有各期間成績、走勢、分段與相關策略，按上一頁會關閉', async () => {
  await start()
  await app.get('table.ranking tbody button').trigger('click')
  await flushPromises()
  const drawer = app.get('dialog')
  expect(drawer.get('[role="region"][aria-label="相關策略完整欄位"]').attributes('tabindex')).toBe('0')
  expect(drawer.text()).toContain('依近期次數取前六號。')
  expect(drawer.text()).toContain('期數不足 1,900 / 1,943')
  expect(drawer.text()).toContain('封存中，不顯示成績')
  expect(drawer.text()).toContain('method 1 k7')
  expect(drawer.get('.mobile-metrics').text()).toContain('26.53%')
  expect(drawer.get('.mobile-metrics').text()).toContain('15.00%')
  expect(drawer.get('.mobile-metrics').text()).toContain('結構增益')
  expect(drawer.get('.mobile-metrics').text()).toContain('預測增益')
  expect(drawer.get('.mobile-metrics').text()).toContain('修正後運氣機率2.20%')
  expect(drawer.get('.mobile-metrics').text()).not.toContain('個百分點個百分點')
  expect(drawer.text()).toContain('兩種增益都不能單獨證明有預測能力')
  expect(drawer.get('tbody tr:last-child td').attributes('colspan')).toBe('8')
  await drawer.get('.chart').trigger('keydown', { key: 'ArrowLeft' })
  expect(drawer.get('.tip').text()).toContain('到 108000001，共 900 期')
  expect(asked.some((path) => path.includes('/periods'))).toBe(false)

  window.history.back()
  await vi.waitFor(() => expect(app.find('dialog').exists()).toBe(false))
})

test('逐期紀錄按了才讀取，展開後標出相符的號碼', async () => {
  window.history.replaceState(null, '', '#/ranking?strategy=B-0001')
  await start()
  await button('讀取逐期紀錄').trigger('click')
  await flushPromises()
  expect(app.get('[role="region"][aria-label="逐期紀錄完整欄位"]').attributes('tabindex')).toBe('0')
  expect(app.text()).toContain('✓ 達標 1 組')
  expect(app.text()).toContain('暖機')
  await button('看 1 組').trigger('click')
  expect(app.findAll('.ball.hit').map((item) => item.text())).toEqual(['1', '2', '3'])
})

test('沒有資料時說明原因，重新讀取後恢復', async () => {
  delete answers['/api/options']
  await start()
  expect(app.get('[role=alert]').text()).toContain('沒有這個策略')
  answers['/api/options'] = () => OPTIONS
  await button('重新讀取').trigger('click')
  await flushPromises()
  expect(names()).toHaveLength(10)
})

test('沒有低於 5% 的已知機率時說明未知值，不保證固定比例', async () => {
  await start()
  expect(app.text()).toContain('有策略缺少修正後運氣機率，無法判斷是否超過運氣範圍')
  expect(app.text()).toContain('± 表示隨機基準附近的約略浮動')
  expect(app.text()).toContain('低於 5% 才標示「超過運氣範圍」')
  expect(app.text()).toContain('平均每 20 張排行也約有 1 張')
  expect(app.findAll('.beyond-luck')).toHaveLength(0)
  expect(app.get('.table-help').text()).toContain('先按上方按鈕展開詳細欄位，再左右滑動')
  expect(app.get('.actions').element.compareDocumentPosition(app.get('.ranking-scroll').element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})

test('只標示修正後機率低於 5% 的策略，並於顯示增益時列出機率欄', async () => {
  answers['/api/ranking'] = () =>
    page(
      [
        row(1, { luck_chance: 0.049999 }),
        row(2, { luck_chance: 0.05 }),
        row(3, { luck_chance: 0.00005 }),
        row(4, { luck_chance: null }),
        row(5, { rank: 1, same_as: 'B-0001', luck_chance: 0.022 }),
      ],
      2,
    )
  await start()
  expect(app.text()).toContain('這張排行有 2 個策略的修正後運氣機率低於 5%。')
  expect(app.text()).toContain('至少一種只靠運氣就達到這個成績或更好的機率')
  const rows = app.findAll('table.ranking tbody tr')
  expect(rows[0]!.text()).toContain('超過運氣範圍')
  expect(rows[1]!.text()).not.toContain('超過運氣範圍')
  expect(rows[2]!.text()).toContain('超過運氣範圍')
  expect(rows[3]!.text()).not.toContain('超過運氣範圍')
  expect(app.get('table.ranking thead').text()).not.toContain('修正後運氣機率')
  const cards = app.get('.mobile-metrics').findAll('article')
  expect(cards[3]!.text()).not.toContain('超過運氣範圍')
  expect(cards[3]!.text()).toContain('運氣範圍無法判定')

  await button('顯示增益與修正後機率').trigger('click')
  expect(app.get('table.ranking thead').text()).toContain('修正後運氣機率')
  expect(rows[0]!.text()).toContain('<5%')
  expect(rows[0]!.text()).toContain('超過運氣範圍')
  expect(rows[1]!.text()).toContain('5.00%')
  expect(rows[2]!.text()).toContain('<0.01%')
  expect(rows[3]!.text()).toContain('無法判定')

  await button('顯示全部 5 個').trigger('click')
  const expanded = app.findAll('table.ranking tbody tr')
  expect(expanded[4]!.text()).toContain('超過運氣範圍')
})
