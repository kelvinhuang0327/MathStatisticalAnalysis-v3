/** 0.36412 → 36.41% */
export function percent(value: number | null): string {
  return value === null ? '—' : `${(value * 100).toFixed(2)}%`
}

/** 四捨五入到一位小數，剛好一半時取偶數，與 Python 的 round 保持一致。 */
export function oneDecimal(value: number): string {
  const scaled = value * 10
  const lower = Math.floor(scaled)
  const fraction = scaled - lower
  const tolerance = Number.EPSILON * Math.max(1, Math.abs(scaled)) * 4
  const rounded =
    Math.abs(fraction - 0.5) <= tolerance
      ? lower % 2 === 0
        ? lower
        : lower + 1
      : Math.round(scaled)
  return (rounded / 10).toFixed(1)
}

/** 修正後的運氣機率顯示；null 代表不能判定，5% 附近保留原本兩位小數。 */
export function probability(value: number | null): string {
  if (value === null) return '無法判定'
  if (value < 0.0001) return '<0.01%'
  if (value < 0.05 && (value * 100).toFixed(2) === '5.00') return '<5%'
  return percent(value)
}

/** 0.0231 → +2.31。單位是百分點。 */
export function points(value: number | null): string {
  if (value === null) return '—'
  const text = Math.abs(value * 100).toFixed(2)
  if (text === '0.00') return text
  return `${value > 0 ? '+' : '−'}${text}`
}

export function direction(value: number | null): 'above' | 'below' | 'level' {
  if (value === null || Math.abs(value * 100) < 0.005) return 'level'
  return value > 0 ? 'above' : 'below'
}

/** 2027-01-01T20:30:00+08:00 → 2027-01-01 20:30（這台電腦的時區） */
export function moment(value: string): string {
  const time = new Date(value)
  const two = (part: number) => String(part).padStart(2, '0')
  return (
    `${time.getFullYear()}-${two(time.getMonth() + 1)}-${two(time.getDate())} ` +
    `${two(time.getHours())}:${two(time.getMinutes())}`
  )
}

export function daysSince(date: string, now = Date.now()): number {
  return Math.floor((now - new Date(`${date}T00:00:00`).getTime()) / 86_400_000)
}

/** 容量用十進位，和 Finder 顯示的相同。 */
export function size(bytes: number): string {
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`
}
