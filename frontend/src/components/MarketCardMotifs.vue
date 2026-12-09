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
  }
});

const MOTIF_MAP = {
  aldi: ['apple', 'bread', 'milk', 'basket'],
  dm: ['careBottle', 'bubbles', 'leaf', 'sparkles'],
  edeka: ['apple', 'leaf', 'bread', 'cheese'],
  kaufland: ['carrot', 'bottle', 'bread', 'basket'],
  lidl: ['croissant', 'milk', 'apple', 'carrot'],
  metro: ['crate', 'bulkPack', 'bottle', 'cloche'],
  mueller: ['blossom', 'careBottle', 'gift', 'sparkles'],
  netto: ['pretzel', 'carrot', 'coffee', 'bread'],
  penny: ['baguette', 'apple', 'carrot', 'snackBag'],
  rewe: ['tomato', 'leaf', 'apple', 'baguette'],
  rossmann: ['careBottle', 'bubbles', 'leaf', 'sparkles'],
  selgros: ['crate', 'cloche', 'bottle', 'apple'],
  default: ['apple', 'bread', 'leaf', 'snackBag']
};

const theme = computed(() => getStoreTheme(props.name, props.storeKey));

const motifs = computed(() => {
  return MOTIF_MAP[theme.value.motifCategory] || MOTIF_MAP.default;
});
</script>

<template>
  <div class="market-card-motifs" aria-hidden="true">
    <svg
      v-for="(kind, idx) in motifs"
      :key="`${kind}-${idx}`"
      :class="['motif-item', `motif-slot-${idx}`]"
      :style="{
        color: idx % 2 === 0 ? theme.accentColor : theme.secondaryAccentColor
      }"
      viewBox="0 0 32 32"
      fill="none"
      stroke="currentColor"
      stroke-width="1.6"
      stroke-linecap="round"
      stroke-linejoin="round"
    >
      <!-- Apple -->
      <template v-if="kind === 'apple'">
        <path d="M12.5 11.5c-3.5 0-6 2.8-6 7 0 5.2 3.3 9.2 6.8 9.2 1.2 0 2-.6 2.7-.6s1.5.6 2.7.6c3.5 0 6.8-4 6.8-9.2 0-4.2-2.5-7-6-7-1.6 0-2.6.9-3.5.9s-1.9-.9-3.5-.9Z" fill="currentColor" fill-opacity="0.16" />
        <path d="M16 11.5c0-2.8 1.2-5 3.4-6" />
        <path d="M17.2 7.5c2.6-1.8 5.2-1.4 6.3.4-1.9 1.6-4.4 1.4-6.3-.4Z" fill="currentColor" fill-opacity="0.24" />
      </template>

      <!-- Bread Loaf -->
      <template v-else-if="kind === 'bread'">
        <path d="M6.5 18.5c0-4.8 4.2-8.5 9.5-8.5s9.5 3.7 9.5 8.5v4a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2v-4Z" fill="currentColor" fill-opacity="0.16" />
        <path d="M11 13.5l2.2 3.5M16 12.5v4M21 13.5l-2.2 3.5" />
      </template>

      <!-- Baguette -->
      <template v-else-if="kind === 'baguette'">
        <g transform="rotate(-26 16 16)">
          <rect x="4" y="11" width="24" height="10" rx="5" fill="currentColor" fill-opacity="0.16" />
          <path d="M9.5 13.2l2.5 5.6M15 13.2l2.5 5.6M20.5 13.2l2.5 5.6" />
        </g>
      </template>

      <!-- Croissant -->
      <template v-else-if="kind === 'croissant'">
        <path d="M6.5 21.5c1.5-5.5 5.5-9.5 9.5-9.5s8 4 9.5 9.5c-2.5 1.2-4.8.4-6.2-1-2 1.2-4.6 1.2-6.6 0-1.4 1.4-3.7 2.2-6.2 1Z" fill="currentColor" fill-opacity="0.16" />
        <path d="M13 12.6l-1.5 7.4M19 12.6l1.5 7.4" />
      </template>

      <!-- Pretzel -->
      <template v-else-if="kind === 'pretzel'">
        <path d="M16 18c-3.5 3.5-8.5 3.5-9.5-.5-1-3.8 2.8-8.2 6.8-6.4 3.5 1.5 2.7 6.9 2.7 6.9Zm0 0c3.5 3.5 8.5 3.5 9.5-.5 1-3.8-2.8-8.2-6.8-6.4-3.5 1.5-2.7 6.9-2.7 6.9Z" fill="currentColor" fill-opacity="0.12" />
        <path d="M9.5 22.5 22 10.5M22.5 22.5 10 10.5" />
      </template>

      <!-- Cheese Wedge -->
      <template v-else-if="kind === 'cheese'">
        <path d="M5.5 16 25 9.5 26.5 22.5H5.5V16Z" fill="currentColor" fill-opacity="0.16" />
        <path d="M5.5 16h21" />
        <circle cx="13" cy="19.5" r="1.4" />
        <circle cx="20.5" cy="18.8" r="1.8" />
        <circle cx="18" cy="13.5" r="1.1" />
      </template>

      <!-- Leaf Sprig -->
      <template v-else-if="kind === 'leaf'">
        <path d="M7.5 24.5c4.5-6.5 10.5-12 17-16" />
        <path d="M12.5 19c-4-1-5.5-4.5-4-7.5 3.6.3 5.5 3.2 4 7.5Z" fill="currentColor" fill-opacity="0.2" />
        <path d="M18.5 14c1.2-3.8 4.4-5.4 7.4-4.2-.6 3.5-3.8 5.2-7.4 4.2Z" fill="currentColor" fill-opacity="0.2" />
        <path d="M16 20c3.8.6 6.4-1.2 6.8-4.5-3.4-1.1-6 .7-6.8 4.5Z" fill="currentColor" fill-opacity="0.16" />
      </template>

      <!-- Carrot -->
      <template v-else-if="kind === 'carrot'">
        <g transform="rotate(-24 16 17)">
          <path d="M12 11c2.6-1 5.4-1 8 0l-3 14.8c-.3 1.1-1.7 1.1-2 0L12 11Z" fill="currentColor" fill-opacity="0.16" />
          <path d="M16 9.8c-.6-2.8-2.2-4.4-3.4-5M16 9.8V4.2M16.2 9.8c1.2-2.6 2.8-4 4-4.4" />
          <path d="M14 15.5h3.5M14.5 19.5h2.5" />
        </g>
      </template>

      <!-- Tomato -->
      <template v-else-if="kind === 'tomato'">
        <circle cx="16" cy="18" r="8.5" fill="currentColor" fill-opacity="0.16" />
        <path d="M16 9.5c0-2.2 1-3.5 2.4-4M12 10.8l4 2 4-2M13.2 12.8 16 9.5l2.8 3.3" />
      </template>

      <!-- Milk Carton -->
      <template v-else-if="kind === 'milk'">
        <path d="M10.5 11.5h11l1.5 3.2v11.5a1.6 1.6 0 0 1-1.6 1.6H10.6a1.6 1.6 0 0 1-1.6-1.6V14.7l1.5-3.2Z" fill="currentColor" fill-opacity="0.15" />
        <path d="M11 8h10v3.5H11V8ZM9 15h14" />
        <circle cx="16" cy="21" r="2.2" />
      </template>

      <!-- Beverage Bottle -->
      <template v-else-if="kind === 'bottle'">
        <g transform="rotate(10 16 16)">
          <path d="M13.5 5.5h5v4.2l2.5 3.8v11.5a2 2 0 0 1-2 2h-6a2 2 0 0 1-2-2V13.5l2.5-3.8V5.5Z" fill="currentColor" fill-opacity="0.16" />
          <path d="M12.8 5.5h6.4M11 16.5h10v6H11z" />
        </g>
      </template>

      <!-- Care / Lotion Bottle -->
      <template v-else-if="kind === 'careBottle'">
        <path d="M16 5.5v3.5M13.5 5.5h6M12 9h8v3.2h-8z" />
        <rect x="9.5" y="12.2" width="13" height="14.8" rx="4" fill="currentColor" fill-opacity="0.16" />
        <path d="M16 16.5c1.4 1.6 2.1 2.8 2.1 3.7a2.1 2.1 0 1 1-4.2 0c0-.9.7-2.1 2.1-3.7Z" fill="currentColor" fill-opacity="0.22" />
      </template>

      <!-- Bubbles -->
      <template v-else-if="kind === 'bubbles'">
        <circle cx="12" cy="19" r="5.5" fill="currentColor" fill-opacity="0.15" />
        <circle cx="21.5" cy="13" r="4" fill="currentColor" fill-opacity="0.15" />
        <circle cx="20.5" cy="23.5" r="2.5" />
        <circle cx="10.5" cy="9.5" r="2" />
      </template>

      <!-- Sparkles -->
      <template v-else-if="kind === 'sparkles'">
        <path d="M15 6.5l1.6 4.9 4.9 1.6-4.9 1.6-1.6 4.9-1.6-4.9-4.9-1.6 4.9-1.6 1.6-4.9Z" fill="currentColor" fill-opacity="0.2" />
        <path d="M23.5 18l.9 2.6 2.6.9-2.6.9-.9 2.6-.9-2.6-2.6-.9 2.6-.9.9-2.6Z" fill="currentColor" fill-opacity="0.18" />
      </template>

      <!-- Stylized Blossom -->
      <template v-else-if="kind === 'blossom'">
        <circle cx="16" cy="9.5" r="3.4" fill="currentColor" fill-opacity="0.16" />
        <circle cx="22.5" cy="16" r="3.4" fill="currentColor" fill-opacity="0.16" />
        <circle cx="16" cy="22.5" r="3.4" fill="currentColor" fill-opacity="0.16" />
        <circle cx="9.5" cy="16" r="3.4" fill="currentColor" fill-opacity="0.16" />
        <circle cx="16" cy="16" r="2.6" />
      </template>

      <!-- Coffee Cup -->
      <template v-else-if="kind === 'coffee'">
        <path d="M8.5 14h12v6.5a6 6 0 0 1-12 0V14Z" fill="currentColor" fill-opacity="0.16" />
        <path d="M20.5 15.5h2a2.5 2.5 0 0 1 0 5h-2M7 26.5h15" />
        <path d="M12.5 10.5c-.8-1.3.8-2.3 0-3.5M16.5 10.5c-.8-1.3.8-2.3 0-3.5" />
      </template>

      <!-- Basket -->
      <template v-else-if="kind === 'basket'">
        <path d="M6.5 14.5h19l-2.2 10.5H8.7L6.5 14.5Z" fill="currentColor" fill-opacity="0.15" />
        <path d="M10.5 14.5 14 8.5M21.5 14.5 18 8.5M12.5 18.5v3M16 18.5v3M19.5 18.5v3" />
      </template>

      <!-- Stacked Crate -->
      <template v-else-if="kind === 'crate'">
        <rect x="6" y="16.5" width="20" height="9" rx="1.6" fill="currentColor" fill-opacity="0.15" />
        <rect x="8.5" y="7.5" width="15" height="9" rx="1.6" fill="currentColor" fill-opacity="0.15" />
        <path d="M11 21h10M12.5 12h7" />
      </template>

      <!-- Bulk Pack -->
      <template v-else-if="kind === 'bulkPack'">
        <path d="M16 5.5 25.5 11v10L16 26.5 6.5 21V11L16 5.5Z" fill="currentColor" fill-opacity="0.15" />
        <path d="M6.5 11 16 16.5l9.5-5.5M16 16.5v10" />
      </template>

      <!-- Serving Cloche -->
      <template v-else-if="kind === 'cloche'">
        <path d="M7.5 22a8.5 8.5 0 0 1 17 0H7.5Z" fill="currentColor" fill-opacity="0.16" />
        <path d="M5.5 25h21" />
        <circle cx="16" cy="11.5" r="1.8" />
      </template>

      <!-- Gift / Variety -->
      <template v-else-if="kind === 'gift'">
        <rect x="7" y="13" width="18" height="13" rx="2" fill="currentColor" fill-opacity="0.15" />
        <path d="M5.5 13h21M16 13v13M16 13c-2.2-3-5.2-2.8-5.2-.6 0 1.4 2.4.6 5.2.6Zm0 0c2.2-3 5.2-2.8 5.2-.6 0 1.4-2.4.6-5.2.6Z" />
      </template>

      <!-- Snack / Shopping Bag (fallback for SnackBag / Default) -->
      <template v-else>
        <path d="M11.5 11.5V9.8a4.5 4.5 0 0 1 9 0v1.7" />
        <path d="M8.5 11.5h15l1.2 13.5a2 2 0 0 1-2 2H9.3a2 2 0 0 1-2-2l1.2-13.5Z" fill="currentColor" fill-opacity="0.16" />
      </template>
    </svg>
  </div>
</template>

<style scoped>
.market-card-motifs {
  position: absolute;
  inset: 0;
  overflow: hidden;
  border-radius: inherit;
  pointer-events: none;
  z-index: 0;
}

.motif-item {
  position: absolute;
  pointer-events: none;
  opacity: 0.13;
}

.motif-slot-0 {
  top: -5px;
  left: -4px;
  width: 30px;
  height: 30px;
  transform: rotate(-12deg);
  opacity: 0.11;
}

.motif-slot-1 {
  top: -4px;
  right: 112px;
  width: 28px;
  height: 28px;
  transform: rotate(10deg);
  opacity: 0.10;
}

.motif-slot-2 {
  bottom: -6px;
  right: 8px;
  width: 36px;
  height: 36px;
  transform: rotate(-8deg);
  opacity: 0.16;
}

.motif-slot-3 {
  bottom: -6px;
  left: 6px;
  width: 28px;
  height: 28px;
  transform: rotate(12deg);
  opacity: 0.10;
}
</style>
