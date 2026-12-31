import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import App from '../src/App.vue'
import GroupLevels from '../src/components/GroupLevels.vue'

const STATUS = {
  version: '0.1.0', free_bytes: 1e11, database_bytes: 1e8, database_changed_at: '2026-12-30T15:11:00Z',
  categories: [{ category: 'B649', periods: 1, last: 1, last_date: null, strategies: 1, scored: 1, missing: 0, next_period: null, ahead: 0, waiting: 0 }],
  work: [],
  backfill: { running: false, stopping: false, done: 0, total: null, problems: [], error: null },
  intake: null,
}
const healthy = { ok: true, json: async () => STATUS }

function observeCards() {
  const enter = new Map<Element, Set<() => void>>()
  class Observer {
    private readonly callbacks = new Map<Element, () => void>()

    constructor(private readonly callback: IntersectionObserverCallback) {}
    observe(target: Element) {
      const callback = () =>
        this.callback(
          [{ target, isIntersecting: true } as IntersectionObserverEntry],
          this as unknown as IntersectionObserver,
        )
      this.callbacks.set(target, callback)
      const callbacks = enter.get(target) ?? new Set()
      callbacks.add(callback)
      enter.set(target, callbacks)
    }
    unobserve(target: Element) {
      const callbacks = enter.get(target)
      const callback = this.callbacks.get(target)
      if (callbacks && callback) {
        callbacks.delete(callback)
        if (!callbacks.size) enter.delete(target)
      }
      this.callbacks.delete(target)
    }
    disconnect() {
      for (const target of this.callbacks.keys()) this.unobserve(target)
    }
  }
  vi.stubGlobal('IntersectionObserver', Observer)
  return (element: Element) => enter.get(element)?.forEach((callback) => callback())
}

function levels(category: string) {
  return {
    category,
    periods: 750,
    levels: [
      {
        groups: 5,
        strategies: 8,
        baseline: 0.1455,
        expected: 0.2232,
        structure_gain: 0.0777,
        code: `${category[0]}-0001`,
        title: 'disjoint method',
        note: null,
      },
      {
        groups: 7,
        strategies: 4,
        baseline: 0.18,
        expected: 0.28,
        structure_gain: 0.1,
        code: `${category[0]}-0002`,
        title: 'another method',
        note: null,
      },
      {
        groups: 10,
        strategies: 2,
        baseline: 0.2,
        expected: null,
        structure_gain: null,
        code: null,
        title: null,
        note: '目前沒有完整策略',
      },
    ],
  }
}

function ranking(category: string, groups: number, expected: number, rate: number) {
  return {
    category,
    groups,
    window: '750',
    periods: 750,
    first: 1,
    last: 750,
    baseline: 0.1455,
    margin: 0.02,
    fingerprint: 'test',
    beyond_luck: 0,
    rows: [
      { code: 'OTHER', expected, rate: 0.98 },
      { code: `${category[0]}-${groups === 5 ? '0001' : '0002'}`, expected, rate },
    ],
  }
}

function jsonResponse(body: unknown) {
  return { ok: true, json: async () => body }
}

beforeEach(() => {
  localStorage.clear()
  window.location.hash = ''
})
afterEach(() => vi.unstubAllGlobals())

async function open(hash: string) {
  window.location.hash = hash
  window.dispatchEvent(new HashChangeEvent('hashchange'))
  await flushPromises()
}

test('先顯示策略排行，並能切換到其他頁', async () => {
  const app = mount(App)
  expect(app.get('h1').text()).toBe('策略排行')
  await open('#/next')
  expect(app.get('h1').text()).toBe('下期組合')
  expect(app.get('[aria-current]').text()).toBe('下期組合')
  app.unmount()
})

test('預設深色，切換後會記住', async () => {
  const app = mount(App)
  expect(document.documentElement.dataset.theme).toBe('dark')
  await app.get('button').trigger('click')
  expect(document.documentElement.dataset.theme).toBe('light')
  app.unmount()
  mount(App).unmount()
  expect(document.documentElement.dataset.theme).toBe('light')
})

test('沒有資料才說明首次轉入與還原，重新讀取時改顯示目前的錯誤', async () => {
  const request = vi.fn()
    .mockResolvedValueOnce({
      ok: false, status: 404, json: async () => ({ detail: '還沒有資料。先轉入舊系統的結果。' }),
    })
    .mockRejectedValue(new TypeError('offline'))
  vi.stubGlobal('fetch', request)
  const app = mount(App)
  await flushPromises()
  const alert = () => app.get('[role=alert]').text()
  expect(alert()).toContain('轉入舊系統的結果')
  expect(alert()).toContain('從備份還原')
  await app.get('[role=alert] button').trigger('click')
  await flushPromises()
  expect(alert()).toContain('無法連線')
  expect(alert()).not.toContain('轉入')
  app.unmount()
})

test('連線失敗時說明原因，重新連線後恢復', async () => {
  const request = vi.fn().mockRejectedValue(new TypeError('offline'))
  vi.stubGlobal('fetch', request)
  const app = mount(App)
  await open('#/status')
  expect(app.get('[role=alert]').text()).toContain('無法連線')
  request.mockResolvedValue(healthy)
  await app.get('[role=alert] button').trigger('click')
  await flushPromises()
  expect(app.find('[role=alert]').exists()).toBe(false)
  expect(app.text()).toContain('B649')
  app.unmount()
})

test('組數對照先顯示各組數的期望達標率、結構增益與策略名稱', async () => {
  vi.stubGlobal('fetch', async () => ({
    ok: true,
    json: async () => ({
      category: 'B649',
      periods: 750,
      levels: [
        {
          groups: 5,
          strategies: 8,
          baseline: 0.1455,
          expected: 0.2232,
          structure_gain: 0.0777,
          code: 'B-0001',
          title: 'disjoint method',
          note: null,
        },
      ],
    }),
  }))
  const view = mount(GroupLevels, { props: { category: 'B649', selectedGroups: 5 } })
  await view.get('button.toggle').trigger('click')
  await flushPromises()
  const summary = view.get('.group-metrics').text()
  expect(summary).toContain('5 組')
  expect(summary).toContain('22.32%')
  expect(summary).toContain('+7.77 個百分點')
  expect(summary).toContain('disjoint method（B-0001）')
  expect(summary).toContain('8 個策略')
  expect(summary).not.toContain('完整策略')
  expect(view.get('.table-help').text()).toContain('左右滑動')
  view.unmount()
})

test('組數對照只載入可見卡片並核對實際達標率資料', async () => {
  const enter = observeCards()
  const asked: string[] = []
  vi.stubGlobal('fetch', async (input: string) => {
    const path = String(input)
    asked.push(path)
    if (path === '/api/levels?category=B649') return jsonResponse(levels('B649'))
    if (path === '/api/ranking?category=B649&groups=5&window=750') {
      return jsonResponse(ranking('B649', 5, 0.2232, 0.184))
    }
    if (path === '/api/ranking?category=B649&groups=7&window=750') {
      return jsonResponse({ ...ranking('B649', 5, 0.28, 0.5), groups: 5 })
    }
    throw new Error(`unexpected request ${path}`)
  })

  const view = mount(GroupLevels, { props: { category: 'B649', selectedGroups: 5 } })
  await view.get('button.toggle').trigger('click')
  await flushPromises()
  const cards = view.findAll('.group-metrics .metric-card')
  expect(asked).toEqual(['/api/levels?category=B649'])
  expect(cards[2].text()).toContain('沒有可對照的完整策略')

  enter(cards[0].get('.metric-actual').element)
  await flushPromises()
  expect(asked).toContain('/api/ranking?category=B649&groups=5&window=750')
  expect(asked.filter((path) => path.includes('/api/ranking?'))).toHaveLength(1)
  expect(cards[0].text()).toContain('實際達標率18.40%')

  enter(cards[1].get('.metric-actual').element)
  await flushPromises()
  expect(cards[1].text()).toContain('排行資料和組數對照不一致')
  expect(cards[1].text()).not.toContain('50.00%')
  expect(cards[1].text()).not.toContain('0.00%')
  expect(cards[0].text()).toContain('18.40%')
  view.unmount()
})

test('無法觀察卡片時可手動載入，重試遇到缺值不顯示零', async () => {
  vi.stubGlobal('IntersectionObserver', undefined)
  const page = ranking('B649', 5, 0.2232, 0.184)
  const request = vi.fn()
    .mockResolvedValueOnce(jsonResponse(levels('B649')))
    .mockRejectedValueOnce(new TypeError('offline'))
    .mockResolvedValueOnce(jsonResponse({ ...page, rows: [{ code: 'B-0001', expected: 0.2232, rate: null }] }))
  vi.stubGlobal('fetch', request)
  const view = mount(GroupLevels, { props: { category: 'B649', selectedGroups: 5 } })
  await view.get('button.toggle').trigger('click')
  await flushPromises()
  const actual = view.get('.metric-actual')
  expect(request).toHaveBeenCalledTimes(1)
  await actual.get('button').trigger('click')
  await flushPromises()
  expect(actual.text()).toContain('無法連線')
  await actual.get('button').trigger('click')
  await flushPromises()
  expect(actual.text()).toContain('目前沒有實際達標率資料')
  expect(actual.text()).not.toContain('0.00%')
  view.unmount()
})

test('組數對照切換類別或收起時取消舊請求並清掉舊卡資料', async () => {
  const enter = observeCards()
  const signals: AbortSignal[] = []
  vi.stubGlobal('fetch', (input: string, options?: RequestInit) => {
    const path = String(input)
    if (path.startsWith('/api/levels?category=')) {
      const category = path.endsWith('P638') ? 'P638' : 'B649'
      return Promise.resolve(jsonResponse(levels(category)))
    }
    signals.push(options?.signal as AbortSignal)
    if (path === '/api/ranking?category=P638&groups=5&window=750') {
      return Promise.resolve(jsonResponse(ranking('P638', 5, 0.2232, 0.36)))
    }
    return new Promise(() => undefined)
  })

  const view = mount(GroupLevels, { props: { category: 'B649', selectedGroups: 5 } })
  await view.get('button.toggle').trigger('click')
  await flushPromises()
  let cards = view.findAll('.group-metrics .metric-card')
  enter(cards[0].get('.metric-actual').element)
  await flushPromises()
  expect(signals).toHaveLength(1)
  const oldCategorySignal = signals[0]

  await view.setProps({ category: 'P638' })
  await flushPromises()
  expect(oldCategorySignal.aborted).toBe(true)
  cards = view.findAll('.group-metrics .metric-card')
  expect(cards[0].text()).not.toContain('18.40%')
  enter(cards[0].get('.metric-actual').element)
  await flushPromises()
  expect(cards[0].text()).toContain('實際達標率36.00%')

  enter(cards[1].get('.metric-actual').element)
  await flushPromises()
  const pendingSignal = signals[1]
  expect(pendingSignal.aborted).toBe(false)
  await view.get('button.toggle').trigger('click')
  expect(pendingSignal.aborted).toBe(true)
  view.unmount()
})
