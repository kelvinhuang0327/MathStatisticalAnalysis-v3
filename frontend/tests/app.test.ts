import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import App from '../src/App.vue'

const STATUS = {
  version: '0.1.0', free_bytes: 1e11, database_bytes: 1e8, database_changed_at: '2026-12-30T15:11:00Z',
  categories: [{ category: 'B649', periods: 1, last: 1, last_date: null, strategies: 1, scored: 1, missing: 0, next_period: null, ahead: 0, waiting: 0 }],
  work: [],
  backfill: { running: false, stopping: false, done: 0, total: null, problems: [], error: null },
  intake: null,
}
const healthy = { ok: true, json: async () => STATUS }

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
