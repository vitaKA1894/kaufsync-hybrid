<script setup>
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue';
import CategoryIcon from './CategoryIcon.vue';
import { useBottomSheetDrag } from '../utils/useBottomSheetDrag';
import {
  formatEurExact,
  parseGermanPriceInput
} from '../utils/priceEstimator';
import {
  savePersonalPrice,
  removePersonalPrice
} from '../services/priceService';
import { triggerLightHaptic, triggerConfirmationHaptic } from '../utils/hapticsService';
import { CATEGORY_COLORS } from '../utils/categories';

const categoryColorMap = CATEGORY_COLORS;

const props = defineProps({
  isOpen: Boolean,
  readOnly: { type: Boolean, default: false },
  listName: { type: String, default: '' },
  summary: {
    type: Object,
    default: () => ({
      goodsTotal: 0,
      depositTotal: 0,
      checkoutTotal: 0,
      ratedCount: 0,
      totalCount: 0,
      depositEnabled: true,
      totalEur: 0,
      pricedCount: 0,
      unpricedCount: 0,
      totalCountableCount: 0,
      excludedUnavailableCount: 0,
      hasAnyPriced: false,
      rows: []
    })
  }
});

const emit = defineEmits(['close']);

const editingRowId = ref(null);
const editPriceInput = ref('');
const editPriceError = ref('');
const keyboardBottomInset = ref(0);
const viewportMaxHeight = ref('');

const syncVisualViewport = () => {
  if (typeof window === 'undefined') return;
  const vv = window.visualViewport;
  if (vv && vv.height > 0) {
    keyboardBottomInset.value = Math.max(0, window.innerHeight - (vv.height + vv.offsetTop));
    viewportMaxHeight.value = `${Math.max(260, Math.floor(vv.height * 0.9))}px`;
  } else {
    keyboardBottomInset.value = 0;
    viewportMaxHeight.value = '';
  }
};

const combinedSheetStyle = computed(() => {
  const s = sheetStyle.value ? { ...sheetStyle.value } : {};
  if (viewportMaxHeight.value) {
    s.maxHeight = viewportMaxHeight.value;
  }
  return s;
});

const showDepositBreakdown = computed(() => {
  return Boolean(props.summary?.depositEnabled && (props.summary?.depositTotal || 0) > 0);
});

const displayGoodsTotal = computed(() => {
  return typeof props.summary?.goodsTotal === 'number'
    ? props.summary.goodsTotal
    : (props.summary?.totalEur || 0);
});

const displayCheckoutTotal = computed(() => {
  return typeof props.summary?.checkoutTotal === 'number'
    ? props.summary.checkoutTotal
    : (props.summary?.totalEur || 0);
});

const displayRatedCount = computed(() => {
  return props.summary?.ratedCount ?? props.summary?.pricedCount ?? 0;
});

const displayTotalCount = computed(() => {
  return props.summary?.totalCount ?? props.summary?.totalCountableCount ?? 0;
});

onMounted(() => {
  syncVisualViewport();
  if (typeof window !== 'undefined' && window.visualViewport) {
    window.visualViewport.addEventListener('resize', syncVisualViewport);
    window.visualViewport.addEventListener('scroll', syncVisualViewport);
  }
});

onUnmounted(() => {
  if (typeof window !== 'undefined' && window.visualViewport) {
    window.visualViewport.removeEventListener('resize', syncVisualViewport);
    window.visualViewport.removeEventListener('scroll', syncVisualViewport);
  }
});

const { sheetStyle, onTouchStart, onTouchMove, onTouchEnd } = useBottomSheetDrag(() => {
  emit('close');
});

watch(() => props.isOpen, (open) => {
  if (open) {
    syncVisualViewport();
  } else {
    editingRowId.value = null;
    editPriceInput.value = '';
    editPriceError.value = '';
  }
});

const getCatColor = (cat) => categoryColorMap[cat] || '#d8b4fe';

const scrollEditedRowIntoView = (rowId) => {
  nextTick(() => {
    setTimeout(() => {
      const el = document.getElementById(`cb-row-${rowId}`);
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }
    }, 120);
  });
};

const isScaledSource = (priceSource) => {
  return priceSource === 'scaled_user' || priceSource === 'scaled_global' || priceSource === 'scaled_reference';
};

const startInlineEdit = (row) => {
  if (props.readOnly) return;
  triggerLightHaptic();
  if (editingRowId.value === row.id) {
    editingRowId.value = null;
    editPriceError.value = '';
    return;
  }
  editingRowId.value = row.id;
  const currentPackPrice = row.resolvedPackPrice ?? row.unitPriceEur;
  editPriceInput.value = currentPackPrice && currentPackPrice > 0
    ? Number(currentPackPrice).toFixed(2).replace('.', ',')
    : '';
  editPriceError.value = '';
  scrollEditedRowIntoView(row.id);
};

const saveInlinePrice = async (row) => {
  if (props.readOnly) return;
  const parsed = parseGermanPriceInput(editPriceInput.value);
  if (parsed.isEmpty || !parsed.valid) {
    editPriceError.value = 'Bitte gültigen Preis ohne Pfand (0,01 – 9999 €) eingeben.';
    return;
  }
  await savePersonalPrice({
    item: row.item,
    unitPriceEur: parsed.value,
    packCount: row.packCount || 1
  });
  triggerConfirmationHaptic();
  editingRowId.value = null;
  editPriceError.value = '';
};

const resetInlinePrice = async (row) => {
  if (props.readOnly) return;
  await removePersonalPrice({
    item: row.item,
    packCount: row.packCount || 1
  });
  triggerLightHaptic();
  editingRowId.value = null;
  editPriceError.value = '';
};
</script>

<template>
  <transition name="scrim-fade">
    <div
      v-if="isOpen"
      class="cb-backdrop"
      :style="keyboardBottomInset > 0 ? { paddingBottom: keyboardBottomInset + 'px' } : null"
      @click="emit('close')"
    >
      <div class="cb-sheet" :style="combinedSheetStyle" @click.stop>
        <div class="ks-sheet-drag-header" @touchstart="onTouchStart" @touchmove="onTouchMove" @touchend="onTouchEnd" style="touch-action: none; cursor: grab;">
          <div class="ks-sheet__handle"></div>
          <div class="cb-header">
            <div class="cb-header-text">
              <div class="cb-kicker">{{ listName || 'Einkaufsliste' }}</div>

              <template v-if="showDepositBreakdown">
                <h3 class="cb-total-title">
                  Kasse gesamt:
                  <span class="cb-total-val">
                    {{ summary.hasAnyPriced ? `~${formatEurExact(displayCheckoutTotal)}` : '~ – €' }}
                  </span>
                </h3>
                <div class="cb-split-summary">
                  <div class="cb-split-chip">
                    <span class="cb-split-label">Warenwert</span>
                    <span class="cb-split-value">~{{ formatEurExact(displayGoodsTotal) }}</span>
                  </div>
                  <div class="cb-split-chip cb-split-chip--deposit">
                    <span class="cb-split-label">Pfand</span>
                    <span class="cb-split-value">~{{ formatEurExact(summary.depositTotal) }}</span>
                  </div>
                </div>
              </template>
              <template v-else>
                <h3 class="cb-total-title">
                  Warenwert:
                  <span class="cb-total-val">
                    {{ summary.hasAnyPriced ? `~${formatEurExact(displayGoodsTotal)}` : '~ – €' }}
                  </span>
                </h3>
              </template>

              <p class="cb-meta-line">
                {{ displayRatedCount }} von {{ displayTotalCount }} Artikeln bewertet<template v-if="summary.unpricedCount > 0"> · {{ summary.unpricedCount }} ohne Preis</template>
              </p>
              <p v-if="summary.excludedUnavailableCount > 0" class="cb-excluded-note">
                {{ summary.excludedUnavailableCount }} ausverkaufte{{ summary.excludedUnavailableCount === 1 ? 'r Artikel' : ' Artikel' }} nicht eingerechnet
              </p>
            </div>
            <button type="button" class="cb-close-btn" @click="emit('close')" aria-label="Schließen">
              <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">
                <path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/>
              </svg>
            </button>
          </div>
        </div>

        <div class="cb-rows-scroll" @touchstart.stop>
          <div v-for="row in summary.rows" :key="row.id" :id="`cb-row-${row.id}`" class="cb-row-wrap">
            <div class="cb-row" :class="{ 'is-readonly': readOnly }" @click="startInlineEdit(row)">
              <div class="cb-row-icon" :style="{ color: getCatColor(row.category) }">
                <CategoryIcon :name="row.name" :category="row.category" size="28" />
              </div>

              <div class="cb-row-main">
                <div class="cb-row-name-line">
                  <span class="cb-row-name" :class="{ 'is-checked': row.isChecked }">{{ row.name }}</span>
                  <span v-if="row.packCount > 1 && row.packLabel" class="cb-pack-pill">{{ row.packLabel }}</span>
                  <span v-if="row.isChecked" class="cb-checked-pill" title="Bereits im Wagen">
                    <svg viewBox="0 0 24 24" width="11" height="11" fill="none" stroke="currentColor" stroke-width="3">
                      <path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7" />
                    </svg>
                  </span>
                </div>

                <div class="cb-row-sub-line">
                  <span v-if="row.resolvedPackPrice !== null" class="cb-calc-text">
                    <template v-if="isScaledSource(row.priceSource) && row.packCount > 1">
                      {{ row.quantity }} × {{ row.packCount }} × {{ formatEurExact(row.unitPrice) }}
                    </template>
                    <template v-else>
                      {{ row.quantity }} × {{ formatEurExact(row.resolvedPackPrice) }}
                    </template>
                  </span>
                  <span class="cb-source-badge" :class="'cb-src--' + row.source">
                    {{ row.sourceLabel }}
                  </span>
                </div>

                <div v-if="summary.depositEnabled && row.depositTotal > 0" class="cb-deposit-line">
                  <span class="cb-deposit-pill">
                    + {{ formatEurExact(row.depositTotal) }} Pfand
                    <template v-if="row.depositBreakdown"> · {{ row.depositBreakdown }}</template>
                  </span>
                </div>
              </div>

              <div class="cb-row-right">
                <span v-if="row.goodsTotal !== null" class="cb-line-total">
                  {{ formatEurExact(row.goodsTotal) }}
                </span>
                <span v-else class="cb-line-unpriced">Ohne Preis</span>
              </div>
            </div>

            <!-- Inline Direct Price Editor (Goods price strictly excluding deposit) -->
            <div v-if="!readOnly && editingRowId === row.id" class="cb-inline-edit" @click.stop>
              <div class="cb-inline-hint">
                Preis ohne Pfand · {{ row.packCount > 1 && row.packLabel ? row.packLabel : 'Einzelpreis' }}
              </div>
              <div class="cb-inline-controls">
                <div class="cb-inline-input-wrap">
                  <input
                    v-model="editPriceInput"
                    type="text"
                    inputmode="decimal"
                    class="cb-inline-input"
                    :placeholder="row.resolvedPackPrice ? row.resolvedPackPrice.toFixed(2).replace('.', ',') : 'z. B. 1,99'"
                    aria-label="Preis ohne Pfand in Euro"
                    @focus="scrollEditedRowIntoView(row.id)"
                    @keydown.enter.prevent="saveInlinePrice(row)"
                  />
                  <span class="cb-euro-suffix">€</span>
                </div>
                <button type="button" class="cb-save-btn" @click="saveInlinePrice(row)">Speichern</button>
                <button
                  v-if="row.priceSource === 'user'"
                  type="button"
                  class="cb-reset-btn"
                  @click="resetInlinePrice(row)"
                  aria-label="Eigenen Preis zurücksetzen"
                  title="Eigenen Preis entfernen"
                >
                  Zurücksetzen
                </button>
              </div>
            </div>
            <div v-if="!readOnly && editingRowId === row.id && editPriceError" class="cb-inline-error">
              {{ editPriceError }}
            </div>
          </div>
        </div>
      </div>
    </div>
  </transition>
</template>

<style scoped>
.cb-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(7, 11, 20, 0.72);
  z-index: 125;
  display: flex;
  align-items: flex-end;
  justify-content: center;
}

.cb-sheet {
  width: 100%;
  max-width: 540px;
  max-height: 88vh;
  background: #0f172a;
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 24px 24px 0 0;
  padding: 12px 18px max(20px, env(safe-area-inset-bottom));
  display: flex;
  flex-direction: column;
  gap: 10px;
  box-shadow: 0 -10px 40px rgba(0, 0, 0, 0.55);
}

.cb-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.cb-header-text {
  flex: 1;
  min-width: 0;
}

.cb-close-btn {
  width: 44px;
  height: 44px;
  min-width: 44px;
  min-height: 44px;
  border-radius: 50%;
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: #1e293b;
  color: #e2e8f0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: background 0.15s ease, color 0.15s ease;
}

.cb-close-btn:hover {
  background: #334155;
  color: #ffffff;
}

.cb-kicker {
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #38bdf8;
}

.cb-total-title {
  margin: 3px 0 0;
  font-size: 19px;
  font-weight: 800;
  color: #f8fafc;
}

.cb-total-val {
  color: #38bdf8;
}

.cb-split-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
}

.cb-split-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: 10px;
  background: #131b2e;
  border: 1px solid rgba(148, 163, 184, 0.2);
}

.cb-split-chip--deposit {
  border-color: rgba(251, 191, 36, 0.28);
}

.cb-split-label {
  font-size: 11px;
  font-weight: 600;
  color: #94a3b8;
}

.cb-split-value {
  font-size: 12px;
  font-weight: 800;
  color: #f8fafc;
}

.cb-split-chip--deposit .cb-split-value {
  color: #fbbf24;
}

.cb-meta-line {
  margin: 6px 0 0;
  font-size: 12px;
  font-weight: 600;
  color: #cbd5e1;
  line-height: 1.35;
}

.cb-excluded-note {
  margin: 4px 0 0;
  font-size: 12px;
  color: #fbbf24;
}

.cb-rows-scroll {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-right: 2px;
}

.cb-row-wrap {
  flex-shrink: 0;
  border-radius: 14px;
  background: #131b2e;
  border: 1px solid rgba(148, 163, 184, 0.2);
}

.cb-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 12px;
  min-height: 54px;
  cursor: pointer;
}

.cb-row.is-readonly {
  cursor: default;
}

.cb-row-icon {
  flex-shrink: 0;
  display: flex;
  align-items: center;
}

.cb-row-main {
  flex: 1;
  min-width: 0;
}

.cb-row-name-line {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.cb-row-name {
  font-size: 14px;
  font-weight: 700;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.cb-row-name.is-checked {
  color: #94a3b8;
}

.cb-pack-pill {
  font-size: 10px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 9999px;
  background: rgba(56, 189, 248, 0.14);
  color: #7dd3fc;
  border: 1px solid rgba(56, 189, 248, 0.25);
}

.cb-checked-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  border-radius: 9999px;
  background: rgba(16, 185, 129, 0.2);
  color: #34d399;
}

.cb-row-sub-line {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 3px;
  flex-wrap: wrap;
}

.cb-calc-text {
  font-size: 12px;
  color: #cbd5e1;
}

.cb-source-badge {
  font-size: 10px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 9999px;
}

.cb-src--user {
  background: rgba(56, 189, 248, 0.18);
  color: #7dd3fc;
}

.cb-src--community {
  background: rgba(16, 185, 129, 0.18);
  color: #6ee7b7;
}

.cb-src--reference {
  background: rgba(148, 163, 184, 0.18);
  color: #cbd5e1;
}

.cb-src--none {
  display: none;
}

.cb-deposit-line {
  margin-top: 4px;
}

.cb-deposit-pill {
  display: inline-block;
  font-size: 11px;
  font-weight: 600;
  color: #fbbf24;
  background: rgba(251, 191, 36, 0.12);
  border: 1px solid rgba(251, 191, 36, 0.22);
  padding: 1px 7px;
  border-radius: 9999px;
}

.cb-row-right {
  flex-shrink: 0;
  text-align: right;
}

.cb-line-total {
  font-size: 14px;
  font-weight: 800;
  color: #f8fafc;
}

.cb-line-unpriced {
  font-size: 12px;
  font-weight: 600;
  color: #cbd5e1;
}

.cb-inline-edit {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px 12px;
  background: #0a0f1a;
  border-top: 1px solid rgba(148, 163, 184, 0.16);
  border-radius: 0 0 14px 14px;
}

.cb-inline-hint {
  font-size: 11px;
  font-weight: 700;
  color: #7dd3fc;
}

.cb-inline-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.cb-inline-input-wrap {
  position: relative;
  flex: 1;
  min-width: 110px;
  display: flex;
  align-items: center;
}

.cb-inline-input {
  width: 100%;
  min-height: 44px;
  padding: 8px 28px 8px 12px;
  border-radius: 10px;
  background: #1e293b;
  border: 1px solid rgba(56, 189, 248, 0.5);
  color: #f8fafc;
  font-size: 15px;
  font-weight: 700;
  outline: none;
}

.cb-inline-input::placeholder {
  color: #94a3b8;
}

.cb-euro-suffix {
  position: absolute;
  right: 10px;
  color: #cbd5e1;
  font-size: 13px;
  font-weight: 700;
  pointer-events: none;
}

.cb-save-btn {
  min-height: 44px;
  padding: 0 14px;
  border-radius: 10px;
  border: none;
  background: #38bdf8;
  color: #082f49;
  font-size: 13px;
  font-weight: 800;
  cursor: pointer;
}

.cb-reset-btn {
  min-height: 44px;
  padding: 0 12px;
  border-radius: 10px;
  border: 1px solid rgba(244, 63, 94, 0.45);
  background: rgba(244, 63, 94, 0.18);
  color: #fecdd3;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
}

.cb-inline-error {
  padding: 0 12px 10px;
  font-size: 11px;
  color: #fda4af;
}
</style>
