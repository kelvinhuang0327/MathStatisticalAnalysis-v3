import { onUnmounted, ref, shallowRef, watch } from 'vue'

export interface Options {
  windows: { id: string; label: string }[]
  categories: { category: string; groups: { groups: number; strategies: number }[] }[]
}

export interface Measured {
  code: string
  title: string
  rank: number | null
  reason: string | null
  evaluated: number
  missing: number
  successes: number | null
  rate: number | null
  difference: number | null
  expected: number | null
  structure_gain: number | null
  prediction_gain: number | null
  same_as: string | null
  luck_chance: number | null
  distinct_groups: number | null
}

export interface RankingPage {
  category: string
  groups: number
  window: string
  periods: number
  first: number
  last: number
  baseline: number
  margin: number
  beyond_luck: number
  rows: Measured[]
}

export interface CurvePoint {
  period: number
  evaluated: number
  rate: number
  baseline: number
}

export interface StrategyPage {
  code: string
  title: string
  about: string | null
  category: string
  groups: number
  windows: {
    window: string
    label: string
    periods: number
    baseline: number
    margin: number
    ranked: number
    result: Measured
  }[]
  curve: CurvePoint[]
  segments: { phase: string; first: number; last: number | null; note: string }[]
  related: { relation: string; groups: number; result: Measured }[]
}

export interface PeriodRecord {
  period: number
  date: string
  numbers: number[]
  second: number | null
  state: string
  success: boolean | null
  /** 事前固定或事後重算；挑選期是空的。 */
  origin: string | null
  groups: {
    numbers: number[]
    second: number | null
    hits: number
    second_hit: boolean
    success: boolean
  }[]
}

export interface GroupCount {
  groups: number
  strategies: number
}

export interface GroupLevel {
  groups: number
  strategies: number
  baseline: number
  expected: number | null
  structure_gain: number | null
  code: string | null
  title: string | null
  note: string | null
}

export interface LevelsPage {
  category: string
  periods: number
  levels: GroupLevel[]
}

export interface ProposedStrategy {
  code: string
  title: string
  reason: string | null
}

export interface Proposed {
  title: string
  code: string | null
  groups: number
  expected: number
  baseline: number
  structure_gain: number
  numbers: number[][]
  seconds?: number[] | null
  strategies?: ProposedStrategy[]
}

export interface NextPage {
  category: string
  source: string | null
  period: number | null
  closes_at: string | null
  fixed_at: string | null
  seen_until: number | null
  expired: boolean
  groups: number | null
  sizes: GroupCount[]
  skipped: Record<string, number>
  proposals: Proposed[]
}

export interface DrawNumber {
  period: number
  date: string
  numbers: number[]
  second: number | null
}

export interface HistoryPage {
  category: string
  records: DrawNumber[]
  more: boolean
  found: boolean | null
  message: string | null
}

export interface PreviousResultPage {
  category: string
  period: number | null
  date: string | null
  numbers: number[]
  second: number | null
  groups: number | null
  sizes: GroupCount[]
  strategies: number
  successes: number
  rate: number | null
  expected: number | null
  fixed: number
  missing: number
  missing_reasons: Record<string, number>
  winners: { code: string; title: string; groups: number }[]
  message: string | null
}

export interface Backfill {
  running: boolean
  stopping: boolean
  done: number
  total: number | null
  problems: string[]
  error: string | null
}

export interface PeriodContent {
  category: string
  period: number
  date: string
  numbers: number[]
  second: number | null
}

export interface Intake {
  added: Record<string, number>
  gaps: Record<string, number>
  conflicts: {
    category: string
    period: number
    fixed: boolean
    options: (PeriodContent & { source: string })[]
  }[]
  problems: string[]
}

export interface SystemStatus {
  version: string
  free_bytes: number
  database_bytes: number
  database_changed_at: string
  backup: { time: string; size: number; overdue: boolean; count: number; oldest: string } | null
  backup_unavailable: boolean
  parallel_day: number
  nightly: {
    result: string
    at: string | null
    reason: string
    overdue: boolean
    copy_result: string
    copy_result_at: string | null
    copy_last_success_at: string | null
    copy_overdue: boolean
  }
  tracking: {
    category: string
    periods: number
    fixed: number
    rate: number | null
    expected: number | null
    difference: number | null
  }[]
  categories: {
    category: string
    periods: number
    last: number | null
    last_date: string | null
    strategies: number
    scored: number
    missing: number
    next_period: number | null
    ahead: number
    waiting: number
  }[]
  work: { title: string; running: boolean }[]
  backfill: Backfill
  intake: Intake | null
}

const OFFLINE = '無法連線到本機服務。請確認執行 ./msa run 的視窗還開著。'

export async function read<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, options)
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new Error(OFFLINE)
  }
  if (response.ok) return (await response.json()) as T
  const body = (await response.json().catch(() => null)) as { detail?: unknown } | null
  throw new Error(
    typeof body?.detail === 'string' ? body.detail : `讀取失敗（代碼 ${response.status}）`,
  )
}

/** 開始或停止本機的工作。少了這個標頭，本機服務會拒絕。 */
export function send<T>(method: 'POST' | 'DELETE', path: string, content?: object): Promise<T> {
  return read<T>(path, {
    method,
    headers: { 'X-MSA': '1', 'Content-Type': 'application/json' },
    body: content ? JSON.stringify(content) : null,
  })
}

/** 路徑改變就重新讀取。讀取期間保留前一份內容；較慢的舊請求不會蓋掉新的結果。 */
export function useRequest<T>(path: () => string | null) {
  const data = shallowRef<T | null>(null)
  const problem = ref<string | null>(null)
  const loading = ref(false)
  let current: AbortController | null = null

  async function load() {
    current?.abort()
    const target = path()
    if (target === null) return
    const request = new AbortController()
    current = request
    loading.value = true
    problem.value = null
    try {
      const found = await read<T>(target, { signal: request.signal })
      if (request.signal.aborted) return
      data.value = found
    } catch (error) {
      if (request.signal.aborted) return
      data.value = null
      problem.value = error instanceof Error ? error.message : String(error)
    }
    loading.value = false
  }

  watch(path, load, { immediate: true })
  onUnmounted(() => current?.abort())
  return { data, problem, loading, load }
}
