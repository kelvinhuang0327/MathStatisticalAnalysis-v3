<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'

import type { CurvePoint } from '../api'
import { percent, points as signed } from '../format'

const props = defineProps<{ curve: CurvePoint[] }>()

const HEIGHT = 220
const PAD = { top: 12, right: 12, bottom: 28, left: 48 }
const frame = ref<HTMLElement | null>(null)
const width = ref(640)
const at = ref<number | null>(null)
let watcher: ResizeObserver | null = null

onMounted(() => {
  if (!frame.value || typeof ResizeObserver === 'undefined') return
  watcher = new ResizeObserver(([entry]) => {
    if (entry) width.value = Math.max(entry.contentRect.width, 240)
  })
  watcher.observe(frame.value)
})
onUnmounted(() => watcher?.disconnect())

const last = computed(() => props.curve[props.curve.length - 1]!)
const range = computed(() => {
  const values = props.curve.flatMap((point) => [point.rate, point.baseline])
  const low = Math.min(...values)
  const high = Math.max(...values)
  const step = [0.005, 0.01, 0.02, 0.05, 0.1, 0.2].find((s) => (high - low) / s <= 4) ?? 0.25
  const bottom = Math.max(0, Math.floor(low / step) * step)
  const top = Math.max(Math.ceil(high / step) * step, bottom + step)
  const ticks: number[] = []
  for (let tick = bottom; tick <= top + step / 2; tick += step) ticks.push(tick)
  return { bottom, top, ticks, digits: step < 0.01 ? 1 : 0 }
})
const x = (point: CurvePoint) => {
  const first = props.curve[0]!.evaluated
  const span = last.value.evaluated - first || 1
  return PAD.left + ((point.evaluated - first) / span) * (width.value - PAD.left - PAD.right)
}
const y = (value: number) => {
  const { bottom, top } = range.value
  return PAD.top + ((top - value) / (top - bottom)) * (HEIGHT - PAD.top - PAD.bottom)
}
const line = (key: 'rate' | 'baseline') =>
  props.curve.map((point) => `${x(point).toFixed(1)},${y(point[key]).toFixed(1)}`).join(' ')
const shown = computed(() => (at.value === null ? null : (props.curve[at.value] ?? null)))

function follow(event: PointerEvent) {
  const left = event.clientX - (frame.value?.getBoundingClientRect().left ?? 0)
  let best = 0
  props.curve.forEach((point, index) => {
    if (Math.abs(x(point) - left) < Math.abs(x(props.curve[best]!) - left)) best = index
  })
  at.value = best
}
function step(by: number) {
  const end = props.curve.length - 1
  at.value = Math.min(end, Math.max(0, (at.value ?? end) + by))
}
</script>

<template>
  <p class="legend">
    <span><i class="key" aria-hidden="true" />累積達標率 {{ percent(last.rate) }}</span>
    <span><i class="key dashed" aria-hidden="true" />基準 {{ percent(last.baseline) }}</span>
  </p>
  <div
    ref="frame"
    class="chart"
    tabindex="0"
    role="group"
    aria-label="累積達標率走勢。用左右方向鍵逐點查看，下方有相同內容的表格。"
    @pointermove="follow"
    @pointerleave="at = null"
    @blur="at = null"
    @keydown.left.prevent="step(-1)"
    @keydown.right.prevent="step(1)"
  >
    <svg :width="width" :height="HEIGHT" aria-hidden="true">
      <g v-for="tick in range.ticks" :key="tick">
        <line class="grid" :x1="PAD.left" :x2="width - PAD.right" :y1="y(tick)" :y2="y(tick)" />
        <text class="tick" :x="PAD.left - 8" :y="y(tick) + 4" text-anchor="end">
          {{ (tick * 100).toFixed(range.digits) }}%
        </text>
      </g>
      <text class="tick" :x="PAD.left" :y="HEIGHT - 8">{{ curve[0]!.period }}</text>
      <text class="tick" :x="width - PAD.right" :y="HEIGHT - 8" text-anchor="end">
        {{ last.period }}
      </text>
      <polyline class="reference" :points="line('baseline')" />
      <polyline class="series" :points="line('rate')" />
      <line
        v-if="shown"
        class="cross"
        :x1="x(shown)"
        :x2="x(shown)"
        :y1="PAD.top"
        :y2="HEIGHT - PAD.bottom"
      />
      <circle class="dot" r="4" :cx="x(shown ?? last)" :cy="y((shown ?? last).rate)" />
    </svg>
    <div
      v-if="shown"
      class="tip"
      role="status"
      :style="
        x(shown) > width / 2
          ? { right: `${width - x(shown) + 12}px` }
          : { left: `${x(shown) + 12}px` }
      "
    >
      <strong>{{ percent(shown.rate) }}</strong> 達標率<br />
      <strong>{{ percent(shown.baseline) }}</strong> 基準<br />
      <span>到 {{ shown.period }}，共 {{ shown.evaluated.toLocaleString() }} 期</span>
    </div>
  </div>
  <details>
    <summary>用表格看走勢</summary>
    <div class="scroll">
      <table>
        <thead>
          <tr>
            <th scope="col">到第幾期</th>
            <th scope="col" class="number">累積期數</th>
            <th scope="col" class="number">達標率</th>
            <th scope="col" class="number">基準</th>
            <th scope="col" class="number">差值</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="point in curve" :key="point.period">
            <td>{{ point.period }}</td>
            <td class="number">{{ point.evaluated.toLocaleString() }}</td>
            <td class="number">{{ percent(point.rate) }}</td>
            <td class="number">{{ percent(point.baseline) }}</td>
            <td class="number">{{ signed(point.rate - point.baseline) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </details>
</template>
