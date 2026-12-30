/** 0.36412 → 36.41% */
export function percent(value: number | null): string {
  return value === null ? '—' : `${(value * 100).toFixed(2)}%`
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
