<template>
  <div class="gain-explainer">
    <p><strong>結構增益</strong>看這種排法的期望達標率比同組數隨機排法高多少。</p>
    <p><strong>預測增益</strong>看實際達標率比這種排法自己的期望高多少。兩種增益都不能單獨證明有預測能力。</p>
    <p>
      ± 表示隨機基準附近的約略浮動。同時比較多種策略時，至少一種只靠運氣就達到這個成績或更好的機率，稱為<strong>修正後運氣機率</strong>。低於 5% 才標示「超過運氣範圍」，缺少機率時無法判定。
    </p>
    <p>就算所有策略都沒有預測能力，平均每 20 張排行也約有 1 張會出現這個標示，所以單看標示不能證明策略有效。</p>
  </div>
</template>

<style scoped>
.gain-explainer {
  margin: 0 0 16px;
  color: var(--ink-soft);
}

p {
  margin: 6px 0;
}

strong {
  color: var(--ink);
}
</style>
