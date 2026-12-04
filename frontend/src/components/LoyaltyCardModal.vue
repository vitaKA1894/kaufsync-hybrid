<script setup>
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue';
import { Capacitor } from '@capacitor/core';
import { ScreenBrightness } from '@capacitor-community/screen-brightness';
import BarcodeRenderer from './BarcodeRenderer.vue';
import MarketAppLauncher from './MarketAppLauncher.vue';
import { getStoreMonogramMeta } from '../utils/storeMonogram.js';

const props = defineProps({
  isOpen: {
    type: Boolean,
    default: false
  },
  card: {
    type: Object,
    default: null
  },
  paybackCard: {
    type: Object,
    default: null
  },
  listName: {
    type: String,
    default: ''
  },
  launcherVisible: {
    type: Boolean,
    default: false
  },
  launcherApps: {
    type: Array,
    default: () => []
  },
  launcherSubtitle: {
    type: String,
    default: 'Coupons & Bonus öffnen'
  },
  launchingPackageId: {
    type: String,
    default: ''
  }
});

const emit = defineEmits(['close', 'launch-app']);
let previousBrightness = null;

const activeSlideIndex = ref(0);
const dragOffsetX = ref(0);
const isDraggingHorizontal = ref(false);

const slides = computed(() => {
  const list = [];
  if (props.card?.code_value) {
    const meta = getStoreMonogramMeta(props.listName);
    list.push({
      id: 'market',
      label: `${props.listName || 'Markt'} Karte`,
      tag: 'Bonuskarte',
      title: props.listName || 'Einkaufsliste',
      accent: meta.accent,
      card: props.card
    });
  }
  if (props.paybackCard?.code_value) {
    list.push({
      id: 'payback',
      label: 'PAYBACK',
      tag: 'PAYBACK',
      title: 'PAYBACK-Karte',
      accent: '#0055a5',
      card: props.paybackCard
    });
  }
  return list;
});

const isDualMode = computed(() => slides.value.length > 1);
const activeSlide = computed(() => slides.value[activeSlideIndex.value] || slides.value[0] || null);

const selectSlide = (idx) => {
  if (idx >= 0 && idx < slides.value.length) {
    activeSlideIndex.value = idx;
    dragOffsetX.value = 0;
  }
};

// Strict Axis-Locked Horizontal Swipe for Dual-Card Deck
let swipeStartX = 0;
let swipeStartY = 0;
let swipeStartTime = 0;
let swipeAxis = null; // null | 'x' | 'y'

const onDeckTouchStart = (e) => {
  if (!isDualMode.value) return;
  const t = e.touches?.[0];
  if (!t) return;
  swipeStartX = t.clientX;
  swipeStartY = t.clientY;
  swipeStartTime = Date.now();
  swipeAxis = null;
  isDraggingHorizontal.value = true;
};

const onDeckTouchMove = (e) => {
  if (!isDualMode.value || !isDraggingHorizontal.value) return;
  const t = e.touches?.[0];
  if (!t) return;
  const dx = t.clientX - swipeStartX;
  const dy = t.clientY - swipeStartY;

  if (swipeAxis === null) {
    if (Math.abs(dx) < 8 && Math.abs(dy) < 8) return;
    swipeAxis = Math.abs(dx) >= Math.abs(dy) ? 'x' : 'y';
  }

  if (swipeAxis === 'x') {
    e.preventDefault();
    e.stopPropagation();
    // Clamp resistance at edges
    if ((activeSlideIndex.value === 0 && dx > 0) || (activeSlideIndex.value === slides.value.length - 1 && dx < 0)) {
      dragOffsetX.value = dx * 0.25;
    } else {
      dragOffsetX.value = dx;
    }
  } else {
    dragOffsetX.value = 0;
  }
};

const onDeckTouchEnd = (e) => {
  if (!isDualMode.value || !isDraggingHorizontal.value) return;
  isDraggingHorizontal.value = false;
  if (swipeAxis === 'x') {
    const dx = dragOffsetX.value;
    const elapsed = Math.max(1, Date.now() - swipeStartTime);
    const velocity = Math.abs(dx) / elapsed;
    const shouldSwitch = Math.abs(dx) >= 48 || (velocity > 0.35 && Math.abs(dx) >= 24);
    if (shouldSwitch) {
      if (dx < 0 && activeSlideIndex.value < slides.value.length - 1) {
        activeSlideIndex.value++;
      } else if (dx > 0 && activeSlideIndex.value > 0) {
        activeSlideIndex.value--;
      }
    }
  }
  dragOffsetX.value = 0;
  swipeAxis = null;
};

const deckTrackStyle = computed(() => {
  const basePct = -(activeSlideIndex.value * 100);
  return {
    transform: `translate3d(calc(${basePct}% + ${dragOffsetX.value}px), 0, 0)`,
    transition: isDraggingHorizontal.value && swipeAxis === 'x' ? 'none' : 'transform 0.26s cubic-bezier(0.22, 1, 0.36, 1)'
  };
});

const formatCardCodeDisplay = (code) => {
  if (!code) return '';
  const s = String(code).trim();
  if (/^\d{13}$/.test(s)) {
    return `${s.slice(0, 1)} ${s.slice(1, 7)} ${s.slice(7)}`;
  }
  if (/^\d{16}$/.test(s)) {
    return `${s.slice(0, 4)} ${s.slice(4, 8)} ${s.slice(8, 12)} ${s.slice(12)}`;
  }
  return s;
};

const applyMaxBrightness = async () => {
  if (Capacitor.isNativePlatform()) {
    try {
      const current = await ScreenBrightness.getBrightness();
      previousBrightness = current.brightness;
      await ScreenBrightness.setBrightness({ brightness: 1.0 });
    } catch (e) {
      console.warn('Screen brightness adjustment skipped or failed:', e);
    }
  }
};

const restoreBrightness = async () => {
  if (Capacitor.isNativePlatform() && previousBrightness !== null) {
    try {
      await ScreenBrightness.setBrightness({ brightness: previousBrightness });
      previousBrightness = null;
    } catch (e) {
      console.warn('Restoring brightness skipped or failed:', e);
    }
  }
};

const handleClose = () => {
  restoreBrightness();
  emit('close');
};

watch(() => props.isOpen, (newVal) => {
  if (newVal) {
    activeSlideIndex.value = 0; // Always Market Card first
    dragOffsetX.value = 0;
    applyMaxBrightness();
  } else {
    restoreBrightness();
  }
});

onMounted(() => {
  if (props.isOpen) {
    activeSlideIndex.value = 0;
    applyMaxBrightness();
  }
});

onBeforeUnmount(() => {
  restoreBrightness();
});
</script>

<template>
  <teleport to="body">
    <transition name="ks-card-modal">
      <div v-if="isOpen && activeSlide" class="ks-loyalty-modal-overlay" @click.self="handleClose">
        <div
          class="ks-loyalty-modal-container"
          :style="{ '--wallet-accent': activeSlide.accent }"
        >
          <!-- Header Bar -->
          <div class="ks-loyalty-modal-header">
            <div class="ks-loyalty-title-wrap">
              <span class="ks-loyalty-tag" :style="{ color: activeSlide.accent }">{{ activeSlide.tag }}</span>
              <h2 class="ks-loyalty-title">{{ activeSlide.title }}</h2>
            </div>
            <button type="button" class="ks-loyalty-close-btn" @click="handleClose" aria-label="Schließen">
              <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">
                <path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/>
              </svg>
            </button>
          </div>

          <!-- Dual-Card Tab Switcher (Style A) -->
          <div v-if="isDualMode" class="wallet-tabs-wrap">
            <div class="wallet-tabs" role="tablist">
              <button
                v-for="(slide, idx) in slides"
                :key="slide.id"
                type="button"
                role="tab"
                class="wallet-tab-btn"
                :class="{ active: activeSlideIndex === idx }"
                :style="activeSlideIndex === idx ? { borderColor: slide.accent, backgroundColor: `${slide.accent}29`, color: '#ffffff' } : {}"
                @click="selectSlide(idx)"
              >
                {{ slide.label }}
              </button>
            </div>
          </div>

          <!-- Swipeable Deck (Axis-Locked Horizontal) -->
          <div
            class="wallet-deck-viewport"
            @touchstart="onDeckTouchStart"
            @touchmove="onDeckTouchMove"
            @touchend="onDeckTouchEnd"
          >
            <div class="wallet-deck-track" :style="deckTrackStyle">
              <div
                v-for="slide in slides"
                :key="slide.id"
                class="wallet-slide"
              >
                <div class="ks-loyalty-scan-surface">
                  <div class="ks-loyalty-quiet-zone">
                    <div class="ks-code-render-wrap">
                      <BarcodeRenderer
                        :code="slide.card.code_value"
                        :format="slide.card.code_format"
                        :compact="false"
                      />
                    </div>
                    <div class="ks-card-number-display">
                      <span class="ks-card-number-label">Kartennummer:</span>
                      <span class="ks-card-number-value">{{ formatCardCodeDisplay(slide.card.code_value) }}</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <!-- Pagination Dots (Dual-Card Mode only) -->
          <div v-if="isDualMode" class="wallet-dots-row" aria-hidden="true">
            <span
              v-for="(slide, idx) in slides"
              :key="'dot-' + slide.id"
              class="wallet-dot"
              :class="{ active: activeSlideIndex === idx }"
              :style="activeSlideIndex === idx ? { backgroundColor: slide.accent } : {}"
            ></span>
          </div>

          <!-- Variante A Installed Android Market App Launcher (strictly below swipe deck) -->
          <div v-if="launcherVisible && launcherApps.length > 0" class="wallet-launcher-section">
            <MarketAppLauncher
              :visible="launcherVisible"
              :apps="launcherApps"
              :subtitle="launcherSubtitle"
              :launching-package-id="launchingPackageId"
              @launch="(app) => emit('launch-app', app)"
            />
          </div>

          <!-- Bottom Advice & Dismiss Button -->
          <div class="ks-loyalty-modal-footer">
            <p class="ks-loyalty-hint">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
                <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"/>
              </svg>
              <span>{{ isDualMode ? 'Wischen oder tippen zum Wechseln · Display an Scanner halten' : 'Halte das Display an den Kassenscanner.' }}</span>
            </p>
            <button class="ks-btn-pill-primary full-width" @click="handleClose">
              Schließen
            </button>
          </div>
        </div>
      </div>
    </transition>
  </teleport>
</template>

<style scoped>
.ks-loyalty-modal-overlay {
  position: fixed;
  inset: 0;
  z-index: 9999;
  background: rgba(6, 10, 19, 0.72);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}

.ks-loyalty-modal-container {
  width: 100%;
  max-width: 440px;
  background: #0f172a;
  border: 1px solid color-mix(in srgb, var(--wallet-accent, #38bdf8) 45%, transparent);
  box-shadow: 0 20px 44px rgba(0, 0, 0, 0.82);
  border-radius: 24px;
  overflow: hidden;
}

.ks-loyalty-modal-header {
  padding: 18px 18px 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.ks-loyalty-title-wrap {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.ks-loyalty-tag {
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.08em;
}

.ks-loyalty-title {
  margin: 0;
  font-size: 19px;
  font-weight: 700;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ks-loyalty-close-btn {
  width: 40px;
  height: 40px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.12);
  color: #e2e8f0;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
}

.wallet-tabs-wrap {
  padding: 0 18px 12px;
}

.wallet-tabs {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 6px;
  padding: 4px;
  border-radius: 14px;
  background: rgba(15, 23, 42, 0.9);
  border: 1px solid rgba(148, 163, 184, 0.16);
}

.wallet-tab-btn {
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid transparent;
  background: transparent;
  color: #94a3b8;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  transition: all 0.16s ease;
}

.wallet-deck-viewport {
  overflow: hidden;
  width: 100%;
  touch-action: pan-x;
}

.wallet-deck-track {
  display: flex;
  width: 100%;
}

.wallet-slide {
  flex: 0 0 100%;
  width: 100%;
  padding: 0 18px;
  box-sizing: border-box;
}

.ks-loyalty-scan-surface {
  background: #ffffff;
  border-radius: 18px;
  padding: 18px 14px;
  display: flex;
  justify-content: center;
  align-items: center;
}

.ks-loyalty-quiet-zone {
  width: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}

.ks-code-render-wrap {
  width: 100%;
  display: flex;
  justify-content: center;
}

.ks-card-number-display {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
}

.ks-card-number-label {
  font-size: 11px;
  color: #64748b;
  font-weight: 600;
}

.ks-card-number-value {
  font-size: 15px;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: 0.04em;
  font-variant-numeric: tabular-nums;
}

.wallet-dots-row {
  display: flex;
  justify-content: center;
  gap: 8px;
  padding-top: 12px;
}

.wallet-dot {
  width: 7px;
  height: 7px;
  border-radius: 9999px;
  background: rgba(148, 163, 184, 0.35);
  transition: transform 0.15s ease, background-color 0.15s ease;
}

.wallet-dot.active {
  transform: scale(1.25);
}

.wallet-launcher-section {
  padding: 14px 18px 2px;
  border-top: 1px solid rgba(148, 163, 184, 0.12);
  margin-top: 12px;
}

.ks-loyalty-modal-footer {
  padding: 14px 18px 18px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.ks-loyalty-hint {
  margin: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font-size: 12px;
  color: #94a3b8;
  text-align: center;
}
</style>
