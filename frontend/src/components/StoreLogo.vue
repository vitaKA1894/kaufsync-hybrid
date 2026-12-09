<script setup>
import { computed } from 'vue';
import { getStoreTheme } from '../utils/storeMonogram';

const props = defineProps({
  name: {
    type: String,
    default: ''
  },
  storeKey: {
    type: String,
    default: ''
  },
  size: {
    type: [Number, String],
    default: 40
  }
});

const theme = computed(() => getStoreTheme(props.name, props.storeKey));

const numSize = computed(() => {
  const n = Number(props.size);
  return Number.isFinite(n) && n > 0 ? n : 40;
});

const wrapperStyle = computed(() => ({
  width: `${numSize.value}px`,
  height: `${numSize.value}px`
}));
</script>

<template>
  <div
    class="store-emblem-badge"
    :data-store-emblem="theme.emblemId"
    :style="wrapperStyle"
    :title="name || theme.displayName"
  >
    <svg
      viewBox="0 0 48 48"
      width="100%"
      height="100%"
      fill="none"
      aria-hidden="true"
    >
      <!-- ALDI -->
      <template v-if="theme.emblemId === 'aldi'">
        <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill="#0b2948" stroke="#0ea5e9" stroke-width="2" />
        <path d="M8 38.5 22 25h8L16 38.5H8Z" fill="#0ea5e9" opacity="0.28" />
        <path d="M23 39.5 35 28h5.5L29 39.5H23Z" fill="#f97316" opacity="0.92" />
        <path d="M18.5 11.5a5.5 5.5 0 0 1 11 0" stroke="#f97316" stroke-width="2.1" stroke-linecap="round" opacity="0.9" />
        <text x="23" y="30" text-anchor="middle" fill="#e0f2fe" font-size="21" font-weight="900" font-family="Inter, system-ui, sans-serif">A</text>
      </template>

      <!-- DM -->
      <template v-else-if="theme.emblemId === 'dm'">
        <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill="#232056" stroke="#818cf8" stroke-width="2" />
        <path d="M3 34c8.5-4.5 17 2.5 25-1.5 5.5-2.8 11.5-2 17 .5V40c0 3.6-2.9 6.5-6.5 6.5h-29C5.9 46.5 3 43.6 3 40v-6Z" fill="#fb7185" opacity="0.34" />
        <path d="M3 38.5c10-3 18.5 2 27.5-1 5-1.7 10-.5 14.5 1.8v.7c0 3.6-2.9 6.5-6.5 6.5h-29C5.9 46.5 3 43.6 3 40v-1.5Z" fill="#fbbf24" opacity="0.32" />
        <!-- Soft botanical care droplet -->
        <path d="M37.2 8.5c2 2.4 3 4.2 3 5.6a3 3 0 1 1-6 0c0-1.4 1-3.2 3-5.6Z" fill="#fb7185" opacity="0.95" />
        <circle cx="11.5" cy="12" r="1.6" fill="#c7d2fe" opacity="0.65" />
        <text x="23.5" y="30" text-anchor="middle" fill="#eef2ff" font-size="18.5" font-weight="900" letter-spacing="-0.8" font-family="Inter, system-ui, sans-serif">dm</text>
      </template>

      <!-- EDEKA -->
      <template v-else-if="theme.emblemId === 'edeka'">
        <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill="#172554" stroke="#eab308" stroke-width="2" />
        <!-- Playful market awning scallops -->
        <path d="M6 10.5h36v3.2a3.6 3.6 0 0 1-7.2 0 3.6 3.6 0 0 1-7.2 0 3.6 3.6 0 0 1-7.2 0 3.6 3.6 0 0 1-7.2 0 3.6 3.6 0 0 1-7.2 0v-3.2Z" fill="#eab308" opacity="0.92" />
        <!-- Fresh leaf cue -->
        <path d="M33.5 36.5c1.2-4.8 4.8-7.4 8.8-6.4-.8 4.8-4.5 7.4-8.8 6.4Z" fill="#4ade80" opacity="0.92" />
        <text x="23" y="36" text-anchor="middle" fill="#fde047" font-size="22" font-weight="900" font-family="Inter, system-ui, sans-serif">E</text>
      </template>

      <!-- KAUFLAND -->
      <template v-else-if="theme.emblemId === 'kaufland'">
        <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill="#6b141a" stroke="#dc2626" stroke-width="2" />
        <rect x="7" y="7" width="34" height="34" rx="8" stroke="#fca5a5" stroke-width="1.35" stroke-opacity="0.45" />
        <!-- Mini shopping basket cue bottom-right -->
        <path d="M32 34.5h9l-1.4 5h-6.2l-1.4-5Zm2.2-2.2 2.3-2.3 2.3 2.3" stroke="#fca5a5" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" opacity="0.88" />
        <text x="22.5" y="31.5" text-anchor="middle" fill="#ffffff" font-size="22.5" font-weight="900" font-family="Inter, system-ui, sans-serif">K</text>
      </template>

      <!-- LIDL -->
      <template v-else-if="theme.emblemId === 'lidl'">
        <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill="#1d4ed8" stroke="#3b82f6" stroke-width="2" />
        <!-- Sunny yellow medallion + crimson accent arc -->
        <circle cx="24" cy="24" r="15.5" fill="#facc15" />
        <path d="M12.5 14a15.5 15.5 0 0 1 21-1.5" stroke="#ef4444" stroke-width="2.5" stroke-linecap="round" />
        <circle cx="35.5" cy="34.5" r="2.2" fill="#ef4444" />
        <text x="24" y="31.5" text-anchor="middle" fill="#172554" font-size="22" font-weight="900" font-family="Inter, system-ui, sans-serif">L</text>
      </template>

      <!-- METRO -->
      <template v-else-if="theme.emblemId === 'metro'">
        <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill="#0f3f4c" stroke="#14b8a6" stroke-width="2" />
        <path d="M8 9.5h32M8 38.5h32" stroke="#facc15" stroke-width="2" stroke-linecap="round" opacity="0.88" />
        <!-- Wholesale crate mini emblem top-right -->
        <rect x="31.5" y="11.5" width="8" height="5.5" rx="1.2" stroke="#facc15" stroke-width="1.4" opacity="0.85" />
        <text x="23" y="31.5" text-anchor="middle" fill="#f0fdfa" font-size="18.5" font-weight="900" letter-spacing="-0.6" font-family="Inter, system-ui, sans-serif">Me</text>
      </template>

      <!-- MUELLER -->
      <template v-else-if="theme.emblemId === 'mueller'">
        <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill="#6b230f" stroke="#fb923c" stroke-width="2" />
        <path d="M4 34c11-4 23-2 40-12v18c0 3.6-2.9 6.5-6.5 6.5h-27C6.9 46.5 4 43.6 4 40v-6Z" fill="#f472b6" opacity="0.2" />
        <!-- Stylized 4-petal blossom -->
        <circle cx="36" cy="11.5" r="2" fill="#fde047" />
        <circle cx="39.5" cy="15" r="2" fill="#f472b6" />
        <circle cx="36" cy="18.5" r="2" fill="#fde047" />
        <circle cx="32.5" cy="15" r="2" fill="#f472b6" />
        <circle cx="36" cy="15" r="1.6" fill="#fff7ed" />
        <text x="22" y="33" text-anchor="middle" fill="#ffedd5" font-size="21.5" font-weight="900" font-family="Inter, system-ui, sans-serif">M</text>
      </template>

      <!-- NETTO -->
      <template v-else-if="theme.emblemId === 'netto'">
        <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill="#683808" stroke="#f59e0b" stroke-width="2" />
        <!-- Red price tag corner accent -->
        <path d="M29 39.5 41 27.5V40c0 2.5-2 4.5-4.5 4.5H29v-5Z" fill="#ef4444" opacity="0.92" />
        <circle cx="37.5" cy="39.5" r="1.7" fill="#fef3c7" />
        <!-- Basket handle cue -->
        <path d="M12 14h24l-2 4H14l-2-4Z" fill="#f59e0b" opacity="0.35" />
        <text x="23" y="33" text-anchor="middle" fill="#fef3c7" font-size="22" font-weight="900" font-family="Inter, system-ui, sans-serif">N</text>
      </template>

      <!-- PENNY -->
      <template v-else-if="theme.emblemId === 'penny'">
        <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill="#66112d" stroke="#f43f5e" stroke-width="2" />
        <!-- Coin & market-bag accent -->
        <circle cx="36" cy="35" r="6" fill="#facc15" />
        <circle cx="36" cy="35" r="3" stroke="#881337" stroke-width="1.3" />
        <path d="M12 13.5a5 5 0 0 1 10 0" stroke="#facc15" stroke-width="1.9" stroke-linecap="round" opacity="0.88" />
        <text x="22" y="33" text-anchor="middle" fill="#fff1f2" font-size="22" font-weight="900" font-family="Inter, system-ui, sans-serif">P</text>
      </template>

      <!-- REWE -->
      <template v-else-if="theme.emblemId === 'rewe'">
        <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill="#6b1418" stroke="#ef4444" stroke-width="2" />
        <!-- Bag handle silhouette -->
        <path d="M18 13.5a6 6 0 0 1 12 0" stroke="#fca5a5" stroke-width="2" stroke-linecap="round" opacity="0.82" />
        <!-- Fresh leaf duo -->
        <path d="M32.5 14c1.5-4 5.2-6 8.5-4.5-1.2 3.8-4.8 5.6-8.5 4.5Z" fill="#22c55e" />
        <path d="M32 14.5c2.8.8 4.8 3.2 4.3 6.2-3.2-.6-5-3-4.3-6.2Z" fill="#4ade80" />
        <text x="23" y="34" text-anchor="middle" fill="#ffffff" font-size="22" font-weight="900" font-family="Inter, system-ui, sans-serif">R</text>
      </template>

      <!-- ROSSMANN -->
      <template v-else-if="theme.emblemId === 'rossmann'">
        <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill="#5e1439" stroke="#ec4899" stroke-width="2" />
        <circle cx="24" cy="25" r="16" stroke="#fda4af" stroke-width="1.4" stroke-opacity="0.38" />
        <!-- Botanical twin-leaf crest -->
        <path d="M24 12.5c-2.5-3.4-6.4-4-8.8-2.2 1.2 3.2 4.8 4.4 8.8 2.2Z" fill="#fda4af" />
        <path d="M24 12.5c2.5-3.4 6.4-4 8.8-2.2-1.2 3.2-4.8 4.4-8.8 2.2Z" fill="#f9a8d4" />
        <text x="24" y="32.5" text-anchor="middle" fill="#fdf2f8" font-size="18.5" font-weight="900" letter-spacing="-0.6" font-family="Inter, system-ui, sans-serif">Ro</text>
      </template>

      <!-- SELGROS -->
      <template v-else-if="theme.emblemId === 'selgros'">
        <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill="#5e1222" stroke="#e11d48" stroke-width="2" />
        <path d="M9 12V9h10M39 36v3H29" stroke="#fbbf24" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
        <!-- Bulk box cube icon -->
        <path d="M35.5 10.5 40 13v5l-4.5 2.5L31 18v-5l4.5-2.5Zm0 0V15m-4.5-2 4.5 2.3L40 13" stroke="#fbbf24" stroke-width="1.35" stroke-linejoin="round" opacity="0.9" />
        <text x="22" y="33" text-anchor="middle" fill="#fff1f2" font-size="22" font-weight="900" font-family="Inter, system-ui, sans-serif">S</text>
      </template>

      <!-- PAYBACK -->
      <template v-else-if="theme.emblemId === 'payback'">
        <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill="#0b2d5b" stroke="#38bdf8" stroke-width="2" />
        <circle cx="37" cy="11.5" r="2.5" fill="#facc15" />
        <circle cx="37" cy="17.5" r="1.6" fill="#93c5fd" />
        <text x="22.5" y="31.5" text-anchor="middle" fill="#e0f2fe" font-size="18" font-weight="900" font-family="Inter, system-ui, sans-serif">PB</text>
      </template>

      <!-- DEFAULT / CUSTOM LIST FALLBACK (Friendly Kaufpilot Shopping Bag) -->
      <template v-else>
        <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill="#131d31" stroke="#38bdf8" stroke-width="2" />
        <circle cx="37.5" cy="11.5" r="2.3" fill="#f59e0b" />
        <path d="M18.5 18.5v-2.2a5.5 5.5 0 0 1 11 0v2.2" stroke="#38bdf8" stroke-width="2.2" stroke-linecap="round" />
        <path d="M13 18.5h22l1.6 17.2a2.8 2.8 0 0 1-2.8 3.1H14.2a2.8 2.8 0 0 1-2.8-3.1L13 18.5Z" fill="#1e293b" stroke="#f59e0b" stroke-width="2" stroke-linejoin="round" />
        <path d="M20 26.5c1.3 1.7 2.6 2.5 4 2.5s2.7-.8 4-2.5" stroke="#38bdf8" stroke-width="2" stroke-linecap="round" />
      </template>
    </svg>
  </div>
</template>

<style scoped>
.store-emblem-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  user-select: none;
  box-sizing: border-box;
  filter: drop-shadow(0 3px 8px rgba(2, 6, 23, 0.45));
}
</style>
