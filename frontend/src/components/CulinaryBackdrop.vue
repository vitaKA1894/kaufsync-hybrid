<script setup>
import { computed } from 'vue';

const props = defineProps({
  accent: {
    type: String,
    default: '#38bdf8'
  },
  secondaryAccent: {
    type: String,
    default: '#f59e0b'
  },
  variant: {
    type: String,
    default: 'list' // 'dashboard' | 'list'
  }
});

const sanitizeHex = (hex, fallback) => {
  const s = String(hex || '').trim();
  return /^#[0-9a-fA-F]{6}$/.test(s) ? s : fallback;
};

const safeAccent = computed(() => sanitizeHex(props.accent, '#38bdf8'));
const safeSecondary = computed(() => sanitizeHex(props.secondaryAccent, '#f59e0b'));

const auraStyle = computed(() => {
  const main = safeAccent.value;
  const sub = safeSecondary.value;
  if (props.variant === 'dashboard') {
    return {
      background: [
        `radial-gradient(ellipse 92% 42% at 18% -6%, ${main}21 0%, ${main}0b 46%, transparent 74%)`,
        `radial-gradient(ellipse 75% 38% at 88% 4%, ${sub}14 0%, transparent 66%)`,
        `radial-gradient(circle at 50% 96%, ${main}0d 0%, transparent 55%)`
      ].join(', ')
    };
  }
  return {
    background: [
      `radial-gradient(ellipse 96% 44% at 50% -6%, ${main}26 0%, ${main}0e 48%, transparent 76%)`,
      `radial-gradient(ellipse 70% 34% at 88% 12%, ${main}12 0%, transparent 64%)`
    ].join(', ')
  };
});

// Subtle hand-crafted monochrome culinary line-art tile (tomato, baguette, apple, leaf, coffee, bottle, cheese, carrot)
const CULINARY_PATTERN_SVG = `<svg xmlns='http://www.w3.org/2000/svg' width='260' height='260' viewBox='0 0 260 260' fill='none' stroke='rgba(241,245,249,0.048)' stroke-width='1.35' stroke-linecap='round' stroke-linejoin='round'>
  <!-- Apple & Leaf -->
  <path d='M36 42c-5 0-9 4-9 10 0 8 5 15 11 16 2 0 4-1 6-1s4 1 6 1c6-1 11-8 11-16 0-6-4-10-9-10-3 0-6 2-8 2s-5-2-8-2z'/>
  <path d='M44 43c0-5 2-8 5-10'/>
  <path d='M46 37c4-3 9-3 11 0-3 3-7 3-11 0z'/>
  <!-- Cheese Wedge -->
  <path d='M138 56l42-12-10-16-32 28z'/>
  <path d='M138 56v9l42-11v-10'/>
  <circle cx='154' cy='56' r='2.3'/>
  <circle cx='169' cy='52' r='1.8'/>
  <!-- Herb Sprig / Leaves -->
  <path d='M206 112c6-12 16-24 30-34'/>
  <path d='M214 98c-7-3-10-9-8-14 6 0 10 5 8 14z'/>
  <path d='M224 89c2-7 8-11 14-9-1 6-7 10-14 9z'/>
  <path d='M219 103c7 1 12-2 13-8-6-2-11 1-13 8z'/>
  <!-- Baguette / Artisan Loaf -->
  <g transform='rotate(-22 94 118)'>
    <rect x='64' y='108' width='60' height='20' rx='10'/>
    <path d='M78 111l5 10M92 110l5 11M106 111l5 10'/>
  </g>
  <!-- Coffee Cup & Steam -->
  <path d='M174 162h26v12a12 12 0 0 1-24 0v-12z'/>
  <path d='M200 165h4a4 4 0 0 1 0 8h-4'/>
  <path d='M170 189h34'/>
  <path d='M181 154c-2-3 2-6 0-9M191 154c-2-3 2-6 0-9'/>
  <!-- Tomato -->
  <circle cx='42' cy='188' r='14'/>
  <path d='M42 174c0-4 2-6 4-7M35 176l7 3 7-3M38 179l4-5 4 5'/>
  <!-- Glass Bottle -->
  <g transform='rotate(12 124 214)'>
    <path d='M119 183h10v10l6 8v34a4 4 0 0 1-4 4h-14a4 4 0 0 1-4-4v-34l6-8v-10z'/>
    <path d='M118 183h12M116 210h16v15h-16z'/>
  </g>
  <!-- Carrot -->
  <g transform='rotate(-30 220 222)'>
    <path d='M214 208c5-2 9-2 14 0l-5 29c-.5 2-3.5 2-4 0l-5-29z'/>
    <path d='M221 206c-1-5-4-8-6-9M221 206c0-6 0-9 1-11M222 206c2-5 5-7 7-8'/>
  </g>
</svg>`;

const patternStyle = {
  backgroundImage: `url("data:image/svg+xml,${encodeURIComponent(CULINARY_PATTERN_SVG)}")`,
  backgroundSize: '260px 260px',
  backgroundRepeat: 'repeat'
};
</script>

<template>
  <div class="ks-culinary-backdrop" aria-hidden="true">
    <div class="ks-culinary-aura" :style="auraStyle"></div>
    <div class="ks-culinary-lineart" :style="patternStyle"></div>
  </div>
</template>

<style scoped>
.ks-culinary-backdrop {
  position: fixed;
  inset: 0;
  pointer-events: none;
  z-index: -1;
  overflow: hidden;
}

.ks-culinary-aura,
.ks-culinary-lineart {
  position: absolute;
  inset: 0;
}
</style>
