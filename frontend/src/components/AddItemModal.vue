<script setup>
import { ref, onMounted, onUnmounted, watch, nextTick, computed } from 'vue';
import { useRoute } from 'vue-router';
import { useBottomSheetDrag } from '../utils/useBottomSheetDrag';

import { searchTaxonomy, findTaxonomyItem, debounce, normalizeSearchText } from '../utils/search';
import taxonomyData from '../assets/taxonomy.json';
import { resolveOpenFoodFactsProduct } from '../utils/barcodeMatcher';
import { parseQuickInput, shouldShowQuickAddCard } from '../utils/quickInputParser';
import { findMergeCandidate, buildMergedItemUpdate } from '../utils/itemMerge';
import { countActiveItems } from '../utils/itemTransfer';
import {
  createInitialRapidState,
  onRapidQueryInput,
  onRapidItemSelected,
  onRapidUndo
} from '../utils/rapidAddFlow';
import {
  resolveArticleWithUserLayer,
  searchWithUserOverrides,
  learnArticleMapping,
  learnBarcodeMapping,
  syncUserMappings
} from '../services/userMappingService';
import { isOnline } from '../services/syncService';
import CategoryIcon from './CategoryIcon.vue';
import StoreLogo from './StoreLogo.vue';
import BarcodeScanner from './BarcodeScanner.vue';
import UiIcon from './UiIcon.vue';
import { App as CapApp } from '@capacitor/app';
import {
  URGENCY_FLAGS,
  toggleFlagTag,
  sortChipsActiveFirst,
  computeVisibleChipCountForRows
} from '../utils/itemModalHelpers';
import { Capacitor, CapacitorHttp } from '@capacitor/core';
import { scanBarcodeNative } from '../utils/nativeBarcode';
import { triggerLightHaptic } from '../utils/hapticsService';
import {
  getRememberedNotes,
  saveCustomNote,
  removeCustomNote
} from '../utils/articleNoteHistory';
import {
  getDueSuggestions,
  snoozeSuggestion,
  isRestockSuggestionsEnabled
} from '../services/consumptionService';
import {
  isPriceEstimateEnabled,
  getPriceContext,
  savePersonalPrice,
  removePersonalPrice,
  fetchExternalBarcodePriceBackground,
  priceSnapshotVersion
} from '../services/priceService';
import {
  parseGermanPriceInput,
  formatEurExact,
  resolveItemPrice,
  resolveBaseEstimatePrice
} from '../utils/priceEstimator';

import {
  CATEGORIES,
  DEFAULT_FALLBACK_CATEGORY,
  VALID_CATEGORIES,
  normalizeCategory
} from '../utils/categories';
import { getCategoryOrderForList } from '../utils/marketPassHelpers';
import {
  useKeyboardViewport,
  getAppScrollContainer,
  resetViewportScrollOffset,
  scrollChildIntoContainer
} from '../utils/viewportScroll';

// --- KATEGORIE DEFINITIONEN ---
const predefinedCategories = CATEGORIES.map(c => ({ name: c.name, color: c.color, bg: c.color }));

const mapLegacyCategory = (catName, itemName = '') => {
  return normalizeCategory(catName, itemName);
};

const getCategoryDef = (catName, itemName = '') => {
  const mappedCatName = mapLegacyCategory(catName, itemName);
  return predefinedCategories.find(c => c.name === mappedCatName) || predefinedCategories[predefinedCategories.length - 1];
};

const orderedCategories = computed(() => {
  const activeList = Array.isArray(props.availableLists)
    ? props.availableLists.find(l => l && l.id === props.listId) || null
    : null;
  const order = getCategoryOrderForList(
    props.listId,
    typeof localStorage !== 'undefined' ? localStorage : null,
    activeList
  );
  return [...predefinedCategories].sort((a, b) => {
    const ia = order.indexOf(a.name);
    const ib = order.indexOf(b.name);
    return (ia === -1 ? 999 : ia) - (ib === -1 ? 999 : ib);
  });
});

const props = defineProps({
  isOpen: Boolean,
  startWithScanner: { type: Boolean, default: false },
  editItem: { type: Object, default: null },
  activeItems: { type: Array, default: () => [] },
  listId: { type: String, default: '' },
  availableLists: { type: Array, default: () => [] }
});

const emit = defineEmits(['close', 'add', 'update', 'delete', 'transfer-item']);
const route = useRoute();

const query = ref('');
const duplicateWarning = ref(false);
const results = ref([]);
const inputRef = ref(null);
const selectedItem = ref(null);

// Scanner State
const showScanner = ref(false);
const isContinuousAdd = ref(false);

// Step 2 Redesign State + Quick Input & Personal Learning State
const currentQuantity = ref(1);
const currentUnit = ref('Stk');
const customNoteInput = ref('');
const openedFromNewAdd = ref(false);
const isSliderExpanded = ref(false);
const lastAddedItemId = ref(null);
const lastAddedIsScanned = ref(false);
const isDetailsExpanded = ref(false);
const seenLastAddedInList = ref(false);
const isSearchFocused = ref(false);

watch(
  () => props.activeItems,
  (list) => {
    if (!lastAddedItemId.value || isLongPressEditMode.value) return;
    const exists = (list || []).some(it => it && !it.is_deleted && it.id === lastAddedItemId.value);
    if (exists) {
      seenLastAddedInList.value = true;
    } else if (seenLastAddedInList.value) {
      lastAddedItemId.value = null;
      selectedItem.value = null;
      isDetailsExpanded.value = false;
      seenLastAddedInList.value = false;
    }
  },
  { deep: true }
);
const localNotesVersion = ref(0);
const showCategorySelector = ref(false);
const showTransferSelector = ref(false);
const activeTags = ref([]);

const parsedQuickInput = ref(null);
const quickAddFeedback = ref('');
let quickAddFeedbackTimer = null;
const editIncrementNotice = ref('');
const pendingBarcode = ref(null);
const categoryChangedInModal = ref(false);
const nameChangedInModal = ref(false);
const isCustomNewItem = ref(false);

// Continuous Rapid Add-Item State ('+ Artikel')
const isLongPressEditMode = computed(() => Boolean(props.editItem));
const rapidState = ref(createInitialRapidState());
const showInlineCustomNoteInput = ref(false);
const inlineNoteInputRef = ref(null);
const lastRestockSuggestionKey = ref(null);
const {
  keyboardBottomInset,
  visibleViewportHeight,
  viewportOffsetTop,
  isKeyboardOpen: isViewportKeyboardOpen,
  syncVisualViewport
} = useKeyboardViewport();

const backdropKeyboardStyle = computed(() => {
  if (!isLongPressEditMode.value) return null;
  if (!isViewportKeyboardOpen.value || keyboardBottomInset.value <= 0) return null;
  return { paddingBottom: `${keyboardBottomInset.value}px` };
});

const combinedModalStyle = computed(() => {
  const s = sheetStyle.value ? { ...sheetStyle.value } : {};
  if (isViewportKeyboardOpen.value && visibleViewportHeight.value > 0) {
    const vvH = visibleViewportHeight.value;
    if (!isLongPressEditMode.value) {
      s.height = `calc(${vvH}px - max(52px, env(safe-area-inset-top, 0px)) - 4px)`;
      s.maxHeight = s.height;
    } else {
      const topInset = viewportOffsetTop.value > 12
        ? '12px'
        : 'max(52px, env(safe-area-inset-top, 0px))';
      s.maxHeight = `calc(${vvH}px - ${topInset} - 4px)`;
    }
    s.paddingBottom = '10px';
  }
  return s;
});

const scrollElementIntoView = (evt) => {
  const target = evt?.target;
  if (!target) return;
  setTimeout(() => {
    scrollChildIntoContainer(target, '.streamlined-scroll-body');
  }, 150);
};

watch(showCategorySelector, (isOpen, wasOpen) => {
  if (wasOpen && !isOpen) {
    keepRapidSearchFocus();
  }
});

const keepRapidSearchFocus = () => {
  if (isLongPressEditMode.value || showCategorySelector.value || showScanner.value) return;
  nextTick(() => {
    const el = inputRef.value;
    if (el && document.activeElement !== el) {
      el.focus({ preventScroll: true });
    }
  });
};

const openItemQtyMap = computed(() => {
  const map = new Map();
  for (const active of (props.activeItems || [])) {
    if (!active || active.is_deleted) continue;
    const qty = Number(active.quantity) || 1;
    const res = resolveArticleWithUserLayer(active.name);
    if (res?.taxonomyId) {
      const k = `tax:${String(res.taxonomyId).toLowerCase()}`;
      map.set(k, (map.get(k) || 0) + qty);
    }
    const nk = `name:${String(res?.name || active.name || '').trim().toLowerCase()}`;
    map.set(nk, (map.get(nk) || 0) + qty);
  }
  return map;
});

const getOpenItemQuantity = (item) => {
  if (!item) return 0;
  const taxId = item.id || item.taxonomyId;
  if (taxId && openItemQtyMap.value.has(`tax:${String(taxId).toLowerCase()}`)) {
    return openItemQtyMap.value.get(`tax:${String(taxId).toLowerCase()}`);
  }
  const nk = `name:${String(item.name || '').trim().toLowerCase()}`;
  return openItemQtyMap.value.get(nk) || 0;
};

// Optional Per-Unit Price Input State
const priceInput = ref('');
const priceError = ref('');
const priceTouchedInModal = ref(false);

// Restock Suggestions State ("Bald wieder leer")
const dueSuggestions = ref([]);
const recentlyAddedKeys = ref([]);
const dismissedKeys = ref([]);

const loadDueSuggestions = () => {
  if (!props.listId || !isRestockSuggestionsEnabled()) {
    dueSuggestions.value = [];
    return;
  }
  try {
    const list = getDueSuggestions(props.listId, props.activeItems || []);
    dueSuggestions.value = list;
  } catch (err) {
    console.error("Fehler beim Laden der Nachkauf-Vorschläge:", err);
    dueSuggestions.value = [];
  }
};

const visibleDueSuggestions = computed(() => {
  if (!isRestockSuggestionsEnabled()) return [];
  if (query.value.trim() !== '') return [];

  const activeNames = new Set((props.activeItems || []).map(i => i.name.trim().toLowerCase()));

  return dueSuggestions.value.filter(sug => {
    const key = sug.article_key || sug.articleKey;
    const name = (sug.display_name || sug.name || '').trim().toLowerCase();
    if (recentlyAddedKeys.value.includes(key)) return false;
    if (dismissedKeys.value.includes(key)) return false;
    if (name && activeNames.has(name)) return false;
    return true;
  });
});

const restockSuggestion = async (sug) => {
  triggerLightHaptic();
  commitPendingCustomNote();
  await commitLearnedMappings();

  const sugName = sug.display_name || sug.name;
  const sugKey = sug.article_key || sug.articleKey;
  const resolved = resolveArticleWithUserLayer(sugName);
  const taxSource = resolved.taxItem || findTaxonomyItem(sugName) || {};
  const defUnit = resolved.defaultUnit || taxSource.defaultUnit || taxSource.unit || 'Stk';

  const newId = crypto.randomUUID();
  const payload = {
    id: newId,
    name: resolved.name || sugName,
    category: resolved.category || sug.category || DEFAULT_FALLBACK_CATEGORY,
    quantity: 1,
    unit: defUnit,
    tags: JSON.stringify([]),
    note: '',
    taxonomy_id: resolved.taxonomyId || taxSource.id || null
  };

  recentlyAddedKeys.value.push(sugKey);
  lastRestockSuggestionKey.value = sugKey;
  openedFromNewAdd.value = true;
  categoryChangedInModal.value = false;
  isCustomNewItem.value = false;

  selectedItem.value = {
    id: newId,
    name: payload.name,
    category: payload.category,
    subcategory: taxSource.subcategory || '',
    taxonomyId: payload.taxonomy_id,
    scanned_barcode: null,
    icon: resolved.icon || taxSource.icon || null,
    unit: defUnit,
    allowedUnits: resolved.allowedUnits || taxSource.allowedUnits || ['Stk'],
    variants: taxSource.variants || null,
    attributes: taxSource.attributes || null,
    packSizes: taxSource.packSizes || null,
    tags: taxSource.tags || { constellations: [] }
  };
  currentQuantity.value = 1;
  currentUnit.value = defUnit;
  activeTags.value = [];
  customNoteInput.value = '';
  isSliderExpanded.value = false;
  lastAddedItemId.value = null;
  lastAddedIsScanned.value = false;
  isDetailsExpanded.value = false;
  seenLastAddedInList.value = false;
  showInlineCustomNoteInput.value = false;
  localNotesVersion.value++;

  emit('add', payload);

  if (!isLongPressEditMode.value) {
    rapidState.value = onRapidItemSelected(rapidState.value, {
      itemId: newId,
      wasNewlyCreated: true,
      previousSnapshot: null,
      actionKind: 'added'
    });
    query.value = '';
    results.value = [];
    parsedQuickInput.value = null;
    barcodeError.value = '';
    keepRapidSearchFocus();
  }
};

const dismissSuggestion = (sug) => {
  triggerLightHaptic();
  const sugKey = sug.article_key || sug.articleKey;
  const medianDays = sug.median_cycle_days || sug.medianCycleDays;
  dismissedKeys.value.push(sugKey);
  snoozeSuggestion(props.listId, sugKey, medianDays);
};

// Sheet Dragging Logic
const {
  sheetRef,
  sheetStyle,
  onTouchStart,
  onTouchMove,
  onTouchEnd,
  resetDrag
} = useBottomSheetDrag(() => handleDismiss(), 100);

const {
  sheetStyle: catSheetStyle,
  onTouchStart: onCatTouchStart,
  onTouchMove: onCatTouchMove,
  onTouchEnd: onCatTouchEnd
} = useBottomSheetDrag(() => { showCategorySelector.value = false; }, 90);

const activeChipStyle = computed(() => ({
  background: 'rgba(56, 189, 248, 0.22)',
  color: '#f8fafc',
  borderColor: '#38bdf8',
  boxShadow: '0 0 0 1px rgba(56, 189, 248, 0.35)'
}));

const defaultChipStyle = {
  background: '#1e293b',
  color: '#e2e8f0',
  borderColor: '#475569'
};

// Pills computation: Custom notes first, then v2 variants -> attributes -> packSizes (with legacy constellations fallback)
const getTaxonomySuggestions = (item) => {
  if (!item) return [];
  if (Array.isArray(item.variants) || Array.isArray(item.attributes) || Array.isArray(item.packSizes)) {
    const merged = [
      ...(item.variants || []),
      ...(item.attributes || []),
      ...(item.packSizes || [])
    ];
    return Array.from(new Set(merged));
  }
  return item.tags?.constellations || [];
};

const allCustomNotes = computed(() => {
  localNotesVersion.value; // Reactivity dependency
  const remembered = getRememberedNotes(props.listId, selectedItem.value?.name);
  const result = [...remembered];

  const urgencyTags = ['Dringend', 'Angebot', "Wenn's passt"];
  const taxPills = getTaxonomySuggestions(selectedItem.value);
  const meta = selectedItem.value?.tags?.global_meta || [];

  for (const tag of activeTags.value) {
    if (!urgencyTags.includes(tag) && !taxPills.includes(tag) && !meta.includes(tag)) {
      if (!result.includes(tag)) {
        result.push(tag);
      }
    }
  }
  return result;
});

const constellationPills = computed(() => {
  const custom = allCustomNotes.value;
  return getTaxonomySuggestions(selectedItem.value).filter(c => !custom.includes(c));
});

const metaPills = computed(() => {
  const custom = allCustomNotes.value;
  const consts = getTaxonomySuggestions(selectedItem.value);
  const meta = selectedItem.value?.tags?.global_meta || [];
  const urgencyTags = ['Dringend', 'Angebot', "Wenn's passt"];
  return meta.filter(m => !urgencyTags.includes(m) && !custom.includes(m) && !consts.includes(m));
});

const totalSliderPillsCount = computed(() => {
  return allCustomNotes.value.length + constellationPills.value.length + metaPills.value.length;
});

// Unified sorted chips: active/selected chips always sorted to the front
const sortedDetailChips = computed(() => {
  const seen = new Set();
  const chips = [];
  for (const note of allCustomNotes.value) {
    if (!seen.has(note)) {
      seen.add(note);
      chips.push({ label: note, isCustomNote: true });
    }
  }
  for (const tag of constellationPills.value) {
    if (!seen.has(tag)) {
      seen.add(tag);
      chips.push({ label: tag, isCustomNote: false });
    }
  }
  for (const tag of metaPills.value) {
    if (!seen.has(tag)) {
      seen.add(tag);
      chips.push({ label: tag, isCustomNote: false });
    }
  }
  return sortChipsActiveFirst(chips, activeTags.value);
});

// Dynamic 2-row chip collapse measurement
const chipsContainerRef = ref(null);
const hasChipOverflow = ref(false);
const collapsedChipsMaxHeight = ref('');
let chipsResizeObserver = null;

const recomputeChipRows = () => {
  nextTick(() => {
    const container = chipsContainerRef.value;
    if (!container) {
      hasChipOverflow.value = false;
      collapsedChipsMaxHeight.value = '';
      return;
    }
    const chipEls = Array.from(container.querySelectorAll('.detail-chip-measure'));
    if (chipEls.length === 0) {
      hasChipOverflow.value = false;
      collapsedChipsMaxHeight.value = '';
      return;
    }
    const { visibleCount, hasOverflow } = computeVisibleChipCountForRows(chipEls, 2);
    hasChipOverflow.value = hasOverflow;
    if (hasOverflow && visibleCount > 0) {
      const containerRect = container.getBoundingClientRect();
      let maxBottom = 0;
      for (let i = 0; i < visibleCount; i++) {
        const el = chipEls[i];
        const elRect = el.getBoundingClientRect();
        const bottom = containerRect.height > 0 && elRect.height > 0
          ? (elRect.bottom - containerRect.top)
          : ((el.offsetParent === container ? el.offsetTop : (el.offsetTop - container.offsetTop)) + el.offsetHeight);
        if (bottom > maxBottom) maxBottom = bottom;
      }
      collapsedChipsMaxHeight.value = maxBottom > 0 ? `${Math.ceil(maxBottom + 2)}px` : '';
    } else {
      collapsedChipsMaxHeight.value = '';
    }
  });
};

watch([sortedDetailChips, () => props.isOpen, () => selectedItem.value?.id, () => lastAddedItemId.value], () => {
  recomputeChipRows();
});

// Inline name editing in Edit Item Modal
const isEditingName = ref(false);
const editNameInput = ref('');
const editNameInputRef = ref(null);

const startNameEdit = () => {
  if (!selectedItem.value) return;
  editNameInput.value = selectedItem.value.name || '';
  isEditingName.value = true;
  nextTick(() => {
    editNameInputRef.value?.focus();
    editNameInputRef.value?.select?.();
  });
};

const commitNameEdit = () => {
  if (!isEditingName.value) return;
  const trimmed = editNameInput.value.trim();
  if (trimmed && selectedItem.value && trimmed !== selectedItem.value.name) {
    selectedItem.value.name = trimmed;
    nameChangedInModal.value = true;
    liveAutoSave();
  }
  isEditingName.value = false;
};

// Double-tap guards
const isSubmittingAction = ref(false);

const availableUnits = computed(() => {
  const units = Array.isArray(selectedItem.value?.allowedUnits) && selectedItem.value.allowedUnits.length > 0
    ? [...selectedItem.value.allowedUnits]
    : ['Stk'];
  if (currentUnit.value && !units.includes(currentUnit.value)) {
    units.unshift(currentUnit.value);
  }
  return units;
});

const selectUnit = (u) => {
  if (currentUnit.value === u) return;
  currentUnit.value = u;
  triggerLightHaptic();
  liveAutoSave();
  keepRapidSearchFocus();
};

const showPriceInput = computed(() => {
  priceSnapshotVersion.value;
  return isPriceEstimateEnabled();
});

const priceContextItem = computed(() => {
  if (!selectedItem.value) return null;
  return {
    name: selectedItem.value.name,
    taxonomy_id: selectedItem.value.taxonomyId || null,
    scanned_barcode: selectedItem.value.scanned_barcode || null,
    tags: JSON.stringify(activeTags.value),
    quantity: currentQuantity.value
  };
});

const pricePlaceholder = computed(() => {
  priceSnapshotVersion.value;
  const ctxItem = priceContextItem.value;
  if (!ctxItem) return 'z. B. 1,49';
  const base = resolveBaseEstimatePrice(ctxItem, getPriceContext());
  if (base && base.unitPriceEur > 0) {
    return `~${formatEurExact(base.unitPriceEur)}`;
  }
  return 'z. B. 1,49';
});

const effectiveTotalPreview = computed(() => {
  priceSnapshotVersion.value;
  if (currentQuantity.value <= 1 || !priceContextItem.value) return '';
  const parsed = parseGermanPriceInput(priceInput.value);
  let unitPrice = parsed.valid ? parsed.value : null;
  if (unitPrice === null) {
    if (priceInput.value.trim() !== '') return '';
    const resolved = resolveItemPrice(priceContextItem.value, getPriceContext());
    if (resolved && resolved.unitPriceEur > 0) {
      unitPrice = resolved.unitPriceEur;
    }
  }
  if (!unitPrice || unitPrice <= 0) return '';
  return `Gesamt: ${formatEurExact(unitPrice * currentQuantity.value)}`;
});

const populatePriceFieldFromContext = (ctxItem) => {
  priceError.value = '';
  priceTouchedInModal.value = false;
  if (!ctxItem) {
    priceInput.value = '';
    return;
  }
  const { userPricesMap } = getPriceContext();
  const resolvedUserOnly = resolveItemPrice(ctxItem, { userPricesMap, crowdPricesMap: new Map() });
  if (resolvedUserOnly.source === 'user' && resolvedUserOnly.unitPriceEur > 0) {
    priceInput.value = resolvedUserOnly.unitPriceEur.toFixed(2).replace('.', ',');
  } else {
    priceInput.value = '';
  }
};

const handlePriceInputChange = (e) => {
  priceInput.value = e.target.value;
  priceTouchedInModal.value = true;
  const parsed = parseGermanPriceInput(priceInput.value);
  if (parsed.isEmpty || parsed.valid) {
    priceError.value = '';
    // Existing items auto-save valid inputs immediately
    if (!openedFromNewAdd.value && parsed.valid && priceContextItem.value) {
      savePersonalPrice({ item: priceContextItem.value, unitPriceEur: parsed.value });
    }
  }
};

const handlePriceBlur = async () => {
  if (!priceContextItem.value) return;
  const parsed = parseGermanPriceInput(priceInput.value);
  if (parsed.isEmpty) {
    priceError.value = '';
    if (!openedFromNewAdd.value && priceTouchedInModal.value) {
      await removePersonalPrice({ item: priceContextItem.value });
    }
    return;
  }
  if (!parsed.valid) {
    priceError.value = 'Bitte gültigen Preis (z. B. 1,49) eingeben.';
    return;
  }
  priceError.value = '';
  priceInput.value = parsed.value.toFixed(2).replace('.', ',');
  if (!openedFromNewAdd.value) {
    await savePersonalPrice({ item: priceContextItem.value, unitPriceEur: parsed.value });
  }
};

const clearPersonalPriceField = async () => {
  priceInput.value = '';
  priceError.value = '';
  priceTouchedInModal.value = true;
  triggerLightHaptic();
  if (!openedFromNewAdd.value && priceContextItem.value) {
    await removePersonalPrice({ item: priceContextItem.value });
  }
};

const commitPendingPrice = async () => {
  if (!openedFromNewAdd.value || !priceTouchedInModal.value || !priceContextItem.value) return;
  const parsed = parseGermanPriceInput(priceInput.value);
  if (parsed.valid) {
    await savePersonalPrice({ item: priceContextItem.value, unitPriceEur: parsed.value });
  } else if (parsed.isEmpty) {
    await removePersonalPrice({ item: priceContextItem.value });
  }
};

// Live Auto-Save (Edit mode OR just-added item in Concept B Turbo-Add mode)
const liveAutoSave = () => {
  const isEditingJustAdded = !isLongPressEditMode.value && lastAddedItemId.value && selectedItem.value?.id === lastAddedItemId.value;
  if (!isLongPressEditMode.value && !isEditingJustAdded) return;
  if (!selectedItem.value || !selectedItem.value.id) return;
  emit('update', {
    id: selectedItem.value.id,
    name: selectedItem.value.name,
    category: selectedItem.value.category,
    quantity: currentQuantity.value,
    unit: currentUnit.value,
    tags: JSON.stringify(activeTags.value),
    note: '',
    scanned_barcode: selectedItem.value.scanned_barcode || null
  });
};

// Quantity Stepper (min 1, tapping - at 1 stays at 1)
const decrementQuantity = () => {
  if (currentQuantity.value > 1) {
    currentQuantity.value--;
    triggerLightHaptic();
    liveAutoSave();
  }
  keepRapidSearchFocus();
};

const incrementQuantity = () => {
  currentQuantity.value++;
  triggerLightHaptic();
  liveAutoSave();
  keepRapidSearchFocus();
};

// Tag toggling (with mutual exclusion for Dringend <-> Wenn's passt)
const toggleTag = (tag) => {
  if (URGENCY_FLAGS.includes(tag)) {
    activeTags.value = toggleFlagTag(activeTags.value, tag);
  } else if (activeTags.value.includes(tag)) {
    activeTags.value = activeTags.value.filter(t => t !== tag);
  } else {
    activeTags.value = [...activeTags.value, tag];
  }
  triggerLightHaptic();
  liveAutoSave();
  keepRapidSearchFocus();
};

// Custom Notes (supports both Edit mode and Add mode draft)
const handleAddCustomNote = () => {
  const text = customNoteInput.value.trim();
  const targetName = selectedItem.value?.name || query.value.trim();
  if (!text || !targetName) return;
  if (!activeTags.value.some(t => t.toLowerCase() === text.toLowerCase())) {
    activeTags.value = [...activeTags.value, text];
  }
  saveCustomNote(props.listId, targetName, text);
  customNoteInput.value = '';
  localNotesVersion.value++;
  triggerLightHaptic();
  liveAutoSave();
  keepRapidSearchFocus();
};

const openInlineCustomNote = () => {
  triggerLightHaptic();
  showInlineCustomNoteInput.value = true;
  nextTick(() => {
    inlineNoteInputRef.value?.focus({ preventScroll: true });
  });
};

const confirmInlineCustomNote = () => {
  handleAddCustomNote();
  showInlineCustomNoteInput.value = false;
  keepRapidSearchFocus();
};

const handleRemoveCustomNote = (note) => {
  removeCustomNote(props.listId, selectedItem.value.name, note);
  if (activeTags.value.includes(note)) {
    activeTags.value = activeTags.value.filter(t => t !== note);
    liveAutoSave();
  }
  localNotesVersion.value++;
  triggerLightHaptic();
  keepRapidSearchFocus();
};

const commitPendingCustomNote = () => {
  const text = customNoteInput.value.trim();
  if (text && selectedItem.value) {
    if (!activeTags.value.includes(text)) {
      activeTags.value.push(text);
    }
    saveCustomNote(props.listId, selectedItem.value.name, text);
    customNoteInput.value = '';
    localNotesVersion.value++;
    liveAutoSave();
  }
};

const selectCategory = (catName) => {
  if (selectedItem.value && selectedItem.value.category !== catName) {
    selectedItem.value.category = catName;
    categoryChangedInModal.value = true;
  } else if (selectedItem.value) {
    selectedItem.value.category = catName;
  }
  showCategorySelector.value = false;
  triggerLightHaptic();
  liveAutoSave();
  keepRapidSearchFocus();
};

const commitLearnedMappings = async () => {
  if (!selectedItem.value || !selectedItem.value.name) return;
  const itemName = selectedItem.value.name.trim();
  const itemCat = selectedItem.value.category || DEFAULT_FALLBACK_CATEGORY;
  const itemIcon = selectedItem.value.icon || null;
  const taxId = selectedItem.value.taxonomyId || null;

  // Only persist a personal barcode override when the user explicitly corrected
  // the scanned item's name/category or created a custom item (never on unedited OFF scans).
  if (pendingBarcode.value && (categoryChangedInModal.value || nameChangedInModal.value || isCustomNewItem.value)) {
    await learnBarcodeMapping({
      barcode: pendingBarcode.value,
      name: itemName,
      category: itemCat,
      icon: itemIcon,
      taxonomyId: taxId
    });
    pendingBarcode.value = null;
  }

  if (categoryChangedInModal.value || nameChangedInModal.value || isCustomNewItem.value) {
    await learnArticleMapping({
      name: itemName,
      category: itemCat,
      icon: itemIcon,
      taxonomyId: taxId
    });
    categoryChangedInModal.value = false;
    nameChangedInModal.value = false;
    isCustomNewItem.value = false;
  }
};

// Footer Actions
const handleCancel = () => {
  if (isSubmittingAction.value) return;
  customNoteInput.value = '';
  pendingBarcode.value = null;
  categoryChangedInModal.value = false;
  nameChangedInModal.value = false;
  isCustomNewItem.value = false;
  priceInput.value = '';
  priceError.value = '';
  priceTouchedInModal.value = false;
  if (isLongPressEditMode.value && openedFromNewAdd.value && selectedItem.value?.id) {
    emit('delete', selectedItem.value.id);
  }
  closeModal();
};

const handleDelete = () => {
  if (isSubmittingAction.value) return;
  isSubmittingAction.value = true;
  customNoteInput.value = '';
  pendingBarcode.value = null;
  categoryChangedInModal.value = false;
  isCustomNewItem.value = false;
  priceInput.value = '';
  priceError.value = '';
  priceTouchedInModal.value = false;
  if (selectedItem.value && selectedItem.value.id) {
    emit('delete', selectedItem.value.id);
  }
  closeModal();
};

const otherTargetLists = computed(() => {
  return (props.availableLists || []).filter(l => l && l.id && l.id !== props.listId);
});

const getListOpenCount = (list) => {
  return countActiveItems(list);
};

const isSelectedUnavailable = computed(() => {
  return selectedItem.value?.status === 'unavailable';
});

const toggleUnavailableStatus = () => {
  if (!selectedItem.value || !selectedItem.value.id) return;
  const nextStatus = isSelectedUnavailable.value ? 'active' : 'unavailable';
  selectedItem.value.status = nextStatus;
  triggerLightHaptic();
  emit('update', {
    id: selectedItem.value.id,
    status: nextStatus
  });
};

const selectTransferTarget = async (targetList) => {
  if (!selectedItem.value || !selectedItem.value.id || !targetList) return;
  triggerLightHaptic();
  commitPendingCustomNote();
  await commitLearnedMappings();
  emit('transfer-item', {
    item: {
      ...selectedItem.value,
      quantity: currentQuantity.value,
      unit: currentUnit.value,
      tags: JSON.stringify(activeTags.value)
    },
    targetList
  });
  closeModal();
};

const handleDone = async () => {
  if (isSubmittingAction.value) return;
  isSubmittingAction.value = true;
  commitNameEdit();
  commitPendingCustomNote();
  await commitLearnedMappings();
  await commitPendingPrice();
  closeModal();
};

const handleDismiss = async () => {
  if (isLongPressEditMode.value) {
    commitNameEdit();
    commitPendingCustomNote();
    await commitLearnedMappings();
    await commitPendingPrice();
  }
  closeModal();
};

const setupEditItem = (item) => {
  const mappedCategory = mapLegacyCategory(item.category || DEFAULT_FALLBACK_CATEGORY, item.name);
  const taxonomyMatch = findTaxonomyItem(item.name);

  selectedItem.value = {
    id: item.id,
    name: item.name,
    category: mappedCategory,
    status: item.status || 'active',
    subcategory: taxonomyMatch?.subcategory || '',
    taxonomyId: item.taxonomy_id || taxonomyMatch?.id || null,
    scanned_barcode: item.scanned_barcode || null,
    icon: taxonomyMatch?.icon || null,
    unit: item.unit || taxonomyMatch?.defaultUnit || 'Stk',
    allowedUnits: taxonomyMatch?.allowedUnits || ['Stk'],
    variants: taxonomyMatch?.variants || null,
    attributes: taxonomyMatch?.attributes || null,
    packSizes: taxonomyMatch?.packSizes || null,
    tags: taxonomyMatch?.tags || { constellations: [] }
  };

  categoryChangedInModal.value = false;
  isCustomNewItem.value = false;

  currentQuantity.value = typeof item.quantity === 'number' && item.quantity > 0 ? item.quantity : 1;
  currentUnit.value = item.unit || taxonomyMatch?.defaultUnit || 'Stk';

  let parsedTags = [];
  try {
    parsedTags = typeof item.tags === 'string' ? JSON.parse(item.tags) : (Array.isArray(item.tags) ? item.tags : []);
  } catch (e) {
    if (typeof item.tags === 'string' && item.tags.trim()) {
      parsedTags = item.tags.split(',').map(s => s.trim()).filter(Boolean);
    }
  }

  activeTags.value = [...parsedTags];
  customNoteInput.value = '';
  isSliderExpanded.value = false;
  lastAddedItemId.value = null;
  lastAddedIsScanned.value = false;
  isDetailsExpanded.value = false;
  seenLastAddedInList.value = false;
  localNotesVersion.value++;
  populatePriceFieldFromContext({
    name: selectedItem.value.name,
    taxonomy_id: selectedItem.value.taxonomyId,
    scanned_barcode: selectedItem.value.scanned_barcode,
    tags: JSON.stringify(activeTags.value)
  });
};

// Scanner Logic
const triggerScan = async () => {
  if (Capacitor.isNativePlatform()) {
    try {
      const scanResult = await scanBarcodeNative();
      const code = typeof scanResult === 'object' && scanResult !== null ? scanResult.code : scanResult;
      if (code) {
        await handleScan(code);
      } else {
        if (props.startWithScanner && !selectedItem.value && !query.value) {
          closeModal();
        }
      }
    } catch (err) {
      console.log("Nativer Scan abgebrochen oder fehlgeschlagen:", err);
      if (props.startWithScanner && !selectedItem.value && !query.value) {
        closeModal();
      }
    }
  } else {
    showScanner.value = true;
  }
};

const handleWebScannerClose = () => {
  showScanner.value = false;
  if (props.startWithScanner && !selectedItem.value && !query.value) {
    closeModal();
  }
};

const isBarcodeLoading = ref(false);
const barcodeError = ref('');

const handleScan = async (barcode) => {
  showScanner.value = false;
  isBarcodeLoading.value = true;
  barcodeError.value = '';
  pendingBarcode.value = String(barcode || '').trim();
  if (isOnline.value && pendingBarcode.value) {
    // Non-blocking Tier 3 open community price lookup (silent on failure)
    fetchExternalBarcodePriceBackground(pendingBarcode.value);
  }

  try {
    // 1. Layer 1 Personal Barcode Mapping (100% instant & offline)
    const learnedBarcode = resolveArticleWithUserLayer('', pendingBarcode.value);
    if (learnedBarcode.source === 'user_mapping') {
      const taxItem = learnedBarcode.taxItem || {};
      await turboAddItem({
        ...taxItem,
        id: learnedBarcode.taxonomyId || undefined,
        name: learnedBarcode.name,
        category: learnedBarcode.category,
        icon: learnedBarcode.icon,
        defaultUnit: learnedBarcode.defaultUnit,
        allowedUnits: learnedBarcode.allowedUnits,
        scanned_barcode: pendingBarcode.value
      }, 1, [], { skipFocus: true, isScanned: true });
      return;
    }

    let productData = null;

    if (Capacitor.isNativePlatform()) {
      try {
        const nativeResp = await CapacitorHttp.get({
          url: `https://world.openfoodfacts.org/api/v3/product/${barcode}`,
          headers: {
            'User-Agent': 'Kaufpilot - Android - Version 1.0'
          }
        });
        if (nativeResp.status === 200 && nativeResp.data && nativeResp.data.product) {
          productData = nativeResp.data.product;
        }
      } catch (httpErr) {
        console.warn("CapacitorHttp barcode fetch failed:", httpErr);
      }
    }

    if (!productData) {
      try {
        const response = await fetch(`https://world.openfoodfacts.org/api/v3/product/${barcode}`);
        if (response.ok) {
          const data = await response.json();
          if (data.product) {
            productData = data.product;
          }
        }
      } catch (fetchErr) {
        console.warn("Web fetch barcode error:", fetchErr);
      }
    }

    if (productData) {
      const { item: matchingItem, extractedTags } = resolveOpenFoodFactsProduct(
        productData,
        taxonomyData,
        resolveArticleWithUserLayer
      );

      await turboAddItem(
        {
          ...matchingItem,
          scanned_barcode: pendingBarcode.value
        },
        1,
        extractedTags,
        { skipFocus: true, isScanned: true }
      );
    } else {
      selectedItem.value = null;
      query.value = '';
      barcodeError.value = !isOnline.value
        ? 'Du bist offline – Online-Produktsuche nicht verfügbar. Du kannst den Artikel direkt manuell eingeben.'
        : `Kein Artikel zum Barcode ${barcode} gefunden. Du kannst ihn jetzt manuell eingeben.`;
      nextTick(() => {
        inputRef.value?.focus({ preventScroll: true });
      });
    }
  } catch (e) {
    console.error("Error fetching barcode info:", e);
    selectedItem.value = null;
    query.value = '';
    barcodeError.value = !isOnline.value
      ? 'Du bist offline – Online-Produktsuche nicht verfügbar. Du kannst den Artikel direkt manuell eingeben.'
      : `Kein Artikel zum Barcode ${barcode} gefunden. Du kannst ihn jetzt manuell eingeben.`;
    nextTick(() => {
      inputRef.value?.focus({ preventScroll: true });
    });
  } finally {
    isBarcodeLoading.value = false;
  }
};

const search = debounce((val) => {
  const parsed = parsedQuickInput.value;
  const searchTarget = (parsed?.has_modifiers && parsed?.core_query) ? parsed.core_query : val;
  if (searchTarget && searchTarget.trim().length >= 2) {
    results.value = searchWithUserOverrides(searchTarget, 18);
  } else {
    results.value = [];
  }
}, 80);

const hasPickedSuggestion = ref(false);

const syncDraftFromQuery = (rawVal) => {
  const trimmed = String(rawVal || '').trim();
  if (!trimmed) {
    selectedItem.value = null;
    activeTags.value = [];
    currentQuantity.value = 1;
    currentUnit.value = 'Stk';
    isSliderExpanded.value = false;
  lastAddedItemId.value = null;
  lastAddedIsScanned.value = false;
  isDetailsExpanded.value = false;
  seenLastAddedInList.value = false;
    isCustomNewItem.value = false;
    categoryChangedInModal.value = false;
    return;
  }

  const parsed = parsedQuickInput.value;
  const targetName = (parsed?.has_modifiers && parsed?.matched_name) ? parsed.matched_name : trimmed;
  const resolved = resolveArticleWithUserLayer(targetName);
  const taxSource = resolved.taxItem || findTaxonomyItem(targetName) || {};
  const defUnit = resolved.defaultUnit || taxSource.defaultUnit || 'Stk';

  selectedItem.value = {
    id: null,
    name: resolved.source === 'user_mapping' || resolved.taxonomyId ? resolved.name : targetName,
    category: resolved.category || parsed?.matched_category || 'Sonstiges',
    subcategory: taxSource.subcategory || '',
    taxonomyId: resolved.taxonomyId || taxSource.id || null,
    scanned_barcode: pendingBarcode.value || null,
    icon: resolved.icon || taxSource.icon || null,
    unit: defUnit,
    allowedUnits: resolved.allowedUnits || taxSource.allowedUnits || ['Stk'],
    variants: taxSource.variants || null,
    attributes: taxSource.attributes || null,
    packSizes: taxSource.packSizes || null,
    tags: taxSource.tags || { constellations: [] }
  };

  if (parsed?.has_modifiers) {
    currentQuantity.value = parsed.count_quantity || 1;
    const modTags = [
      ...(parsed.detected_variant_pills || []),
      ...(parsed.detected_custom_pills || []),
      ...(parsed.detected_meta_tags || [])
    ];
    activeTags.value = Array.from(new Set(modTags));
  }

  currentUnit.value = defUnit;
  isCustomNewItem.value = !resolved.taxonomyId && resolved.source !== 'user_mapping';
  localNotesVersion.value++;
};

const hasExactSearchMatch = computed(() => {
  const q = query.value.trim().toLowerCase();
  if (!q) return true;
  return results.value.some(r => (r.name || '').trim().toLowerCase() === q);
});

const hasStrongDirectMatches = computed(() => {
  const q = normalizeSearchText(query.value.trim());
  if (!q) return false;
  return results.value.some(r => normalizeSearchText(r.name || '').includes(q));
});

const parseTagsSafe = (rawTags) => {
  if (!rawTags) return [];
  if (Array.isArray(rawTags)) return rawTags;
  try {
    const parsed = JSON.parse(rawTags);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
};

const turboAddItem = async (item, overrideQty = null, overrideTags = null, options = {}) => {
  const { skipFocus = false, isScanned = false } = options || {};
  if (!item || !item.name || isSubmittingAction.value) return;
  isSubmittingAction.value = true;
  try {
    triggerLightHaptic();
    const resolved = resolveArticleWithUserLayer(item.name);
    const primaryName = (resolved.name || item.name || '').trim();
    if (!primaryName) return;

    const taxSource = resolved.taxItem || findTaxonomyItem(primaryName) || item;
    const defUnit = resolved.defaultUnit || item.defaultUnit || item.unit || 'Stk';
    const finalCategory = normalizeCategory(
      item.category || resolved.category || DEFAULT_FALLBACK_CATEGORY,
      primaryName,
      resolved.taxonomyId || item.id || null
    );
    const finalTaxId = resolved.taxonomyId || item.id || null;
    const finalBarcode = item.scanned_barcode || pendingBarcode.value || null;

    const initialTags = Array.isArray(overrideTags) ? [...overrideTags] : [];
    if (
      item.matchedAlias &&
      item.matchedAlias.toLowerCase() !== primaryName.toLowerCase() &&
      !initialTags.some(t => t.toLowerCase() === item.matchedAlias.toLowerCase())
    ) {
      initialTags.push(item.matchedAlias);
    }

    const payload = {
      id: crypto.randomUUID(),
      name: primaryName,
      category: finalCategory,
      quantity: overrideQty || item.quantity || 1,
      unit: defUnit,
      tags: JSON.stringify(initialTags),
      note: '',
      taxonomy_id: finalTaxId,
      scanned_barcode: finalBarcode
    };

    const mergeCand = findMergeCandidate(
      props.activeItems || [],
      payload,
      resolveArticleWithUserLayer
    );

    let activeId = payload.id;
    let nextQty = payload.quantity;
    let nextTags = initialTags;

    if (mergeCand) {
      const merged = buildMergedItemUpdate(mergeCand, payload);
      emit('update', merged);
      activeId = mergeCand.id;
      nextQty = merged.quantity || 1;
      nextTags = parseTagsSafe(merged.tags);
    } else {
      emit('add', payload);
    }

    seenLastAddedInList.value = false;
    lastAddedItemId.value = activeId;
    lastAddedIsScanned.value = Boolean(isScanned);
    categoryChangedInModal.value = false;
    isCustomNewItem.value = Boolean(item._isCustomNew || (!finalTaxId && resolved.source !== 'user_mapping'));

    selectedItem.value = {
      id: activeId,
      name: primaryName,
      category: finalCategory,
      subcategory: taxSource.subcategory || '',
      taxonomyId: finalTaxId,
      scanned_barcode: finalBarcode,
      icon: resolved.icon || item.icon || null,
      unit: defUnit,
      allowedUnits: resolved.allowedUnits || item.allowedUnits || ['Stk'],
      variants: taxSource.variants || null,
      attributes: taxSource.attributes || null,
      packSizes: taxSource.packSizes || null,
      tags: taxSource.tags || { constellations: [] }
    };

    currentQuantity.value = nextQty;
    currentUnit.value = defUnit;
    activeTags.value = nextTags;
    isDetailsExpanded.value = false;
    isSliderExpanded.value = false;
    customNoteInput.value = '';
    query.value = '';
    results.value = [];
    parsedQuickInput.value = null;
    hasPickedSuggestion.value = false;
    localNotesVersion.value++;

    await commitLearnedMappings();
    recomputeChipRows();
    if (!skipFocus) {
      keepRapidSearchFocus();
    }
  } finally {
    isSubmittingAction.value = false;
  }
};

const selectAddSuggestion = (item) => {
  if (!item) return;
  return turboAddItem(item);
};

const clearAddQuery = () => {
  triggerLightHaptic();
  query.value = '';
  results.value = [];
  parsedQuickInput.value = null;
  hasPickedSuggestion.value = false;
  nextTick(() => {
    inputRef.value?.focus({ preventScroll: true });
  });
};

const confirmAddItem = async () => {
  if (isSubmittingAction.value) return;
  const raw = (query.value || '').trim();
  if (!raw) return;

  const p = parsedQuickInput.value;
  if (p && shouldShowQuickAddCard(p)) {
    const modTags = [
      ...(p.detected_variant_pills || []),
      ...(p.detected_custom_pills || []),
      ...(p.detected_meta_tags || [])
    ];
    for (const customPill of (p.detected_custom_pills || [])) {
      saveCustomNote(props.listId, p.matched_name, customPill);
    }
    return turboAddItem(
      {
        name: p.matched_name,
        category: p.matched_category,
        id: p.matched_taxonomy_id,
        icon: p.matched_icon,
        defaultUnit: p.default_unit
      },
      p.count_quantity || 1,
      Array.from(new Set(modTags))
    );
  }

  const exact = results.value.find(r => (r.name || '').trim().toLowerCase() === raw.toLowerCase());
  if (exact) {
    return turboAddItem(exact);
  }

  const resolved = resolveArticleWithUserLayer(raw);
  return turboAddItem({
    name: resolved.name || raw,
    category: resolved.category || DEFAULT_FALLBACK_CATEGORY,
    id: resolved.taxonomyId || null,
    icon: resolved.icon || null,
    defaultUnit: resolved.defaultUnit || 'Stk',
    allowedUnits: resolved.allowedUnits || ['Stk'],
    _isCustomNew: !resolved.taxonomyId && resolved.source !== 'user_mapping'
  });
};

let lastSearchInputTs = 0;

const handleSearchBlur = (e) => {
  const justTyped = Date.now() - lastSearchInputTs < 180;
  if (
    Capacitor.isNativePlatform() &&
    justTyped &&
    props.isOpen &&
    !isLongPressEditMode.value &&
    !showCategorySelector.value &&
    !showScanner.value &&
    !e?.relatedTarget
  ) {
    // Guard against spurious Android WebView IME blur immediately after typing
    isSearchFocused.value = true;
    requestAnimationFrame(() => {
      const el = inputRef.value;
      if (el && props.isOpen && document.activeElement !== el) {
        el.focus({ preventScroll: true });
      }
    });
    return;
  }
  isSearchFocused.value = false;
};

const handleInput = (e) => {
  lastSearchInputTs = Date.now();
  query.value = e.target.value;
  if (!isLongPressEditMode.value) {
    hasPickedSuggestion.value = false;
    if (query.value.trim().length > 0) {
      isDetailsExpanded.value = false;
    }
    parsedQuickInput.value = parseQuickInput(query.value, props.listId);
    search(query.value);
    return;
  }
  parsedQuickInput.value = parseQuickInput(query.value, props.listId);
  search(query.value);
};

const showQuickFeedback = (msg) => {
  if (quickAddFeedbackTimer) clearTimeout(quickAddFeedbackTimer);
  quickAddFeedback.value = msg;
  quickAddFeedbackTimer = setTimeout(() => {
    quickAddFeedback.value = '';
  }, 2600);
};

const quickAddParsedItem = async () => {
  const p = parsedQuickInput.value;
  if (!p || !p.matched_name) return;

  commitPendingCustomNote();
  await commitLearnedMappings();
  triggerLightHaptic();
  const allPills = [
    ...(p.detected_variant_pills || []),
    ...(p.detected_custom_pills || []),
    ...(p.detected_meta_tags || [])
  ];

  // Remember custom note pills locally per list
  for (const customPill of (p.detected_custom_pills || [])) {
    saveCustomNote(props.listId, p.matched_name, customPill);
  }

  // If a scanned unknown barcode was pending, learn it now
  if (pendingBarcode.value) {
    await learnBarcodeMapping({
      barcode: pendingBarcode.value,
      name: p.matched_name,
      category: p.matched_category,
      icon: p.matched_icon,
      taxonomyId: p.matched_taxonomy_id
    });
    pendingBarcode.value = null;
  }

  const resolved = resolveArticleWithUserLayer(p.matched_name);
  const taxSource = resolved.taxItem || findTaxonomyItem(p.matched_name) || {};
  const payload = {
    id: crypto.randomUUID(),
    name: p.matched_name,
    category: p.matched_category || DEFAULT_FALLBACK_CATEGORY,
    quantity: p.count_quantity || 1,
    unit: p.default_unit || 'Stk',
    tags: JSON.stringify(allPills),
    note: '',
    taxonomy_id: p.matched_taxonomy_id || null
  };

  const mergeCand = findMergeCandidate(
    props.activeItems || [],
    payload,
    resolveArticleWithUserLayer
  );

  lastRestockSuggestionKey.value = null;
  let boundId = payload.id;
  let wasCreated = true;
  let prevSnapshot = null;
  let finalQty = payload.quantity;
  let finalUnit = payload.unit;
  let finalTags = [...allPills];

  if (mergeCand) {
    prevSnapshot = {
      id: mergeCand.id,
      name: mergeCand.name,
      category: mergeCand.category,
      quantity: mergeCand.quantity,
      unit: mergeCand.unit,
      tags: mergeCand.tags
    };
    const merged = buildMergedItemUpdate(mergeCand, payload);
    boundId = mergeCand.id;
    wasCreated = false;
    finalQty = merged.quantity || 1;
    finalUnit = merged.unit || payload.unit;
    try {
      finalTags = typeof merged.tags === 'string' ? JSON.parse(merged.tags) : (Array.isArray(merged.tags) ? merged.tags : []);
    } catch {
      finalTags = [...allPills];
    }
    emit('update', merged);
  } else {
    emit('add', payload);
  }

  openedFromNewAdd.value = wasCreated;
  categoryChangedInModal.value = false;
  isCustomNewItem.value = false;
  selectedItem.value = {
    id: boundId,
    name: p.matched_name,
    category: p.matched_category || DEFAULT_FALLBACK_CATEGORY,
    subcategory: taxSource.subcategory || '',
    taxonomyId: p.matched_taxonomy_id || taxSource.id || null,
    scanned_barcode: null,
    icon: p.matched_icon || taxSource.icon || null,
    unit: finalUnit,
    allowedUnits: resolved.allowedUnits || taxSource.allowedUnits || ['Stk'],
    variants: taxSource.variants || null,
    attributes: taxSource.attributes || null,
    packSizes: taxSource.packSizes || null,
    tags: taxSource.tags || { constellations: [] }
  };
  currentQuantity.value = finalQty;
  currentUnit.value = finalUnit;
  activeTags.value = [...finalTags];
  customNoteInput.value = '';
  isSliderExpanded.value = false;
  lastAddedItemId.value = null;
  lastAddedIsScanned.value = false;
  isDetailsExpanded.value = false;
  seenLastAddedInList.value = false;
  showInlineCustomNoteInput.value = false;
  localNotesVersion.value++;

  if (!isLongPressEditMode.value) {
    rapidState.value = onRapidItemSelected(rapidState.value, {
      itemId: boundId,
      wasNewlyCreated: wasCreated,
      previousSnapshot: prevSnapshot,
      actionKind: wasCreated ? 'added' : 'updated'
    });
  } else {
    const pillStr = allPills.length > 0 ? ` (${allPills.join(' · ')})` : '';
    showQuickFeedback(`${p.count_quantity}× ${p.matched_name}${pillStr} hinzugefügt`);
  }

  query.value = '';
  results.value = [];
  parsedQuickInput.value = null;
  barcodeError.value = '';
  keepRapidSearchFocus();
};

const selectItem = async (item) => {
  commitPendingCustomNote();
  await commitLearnedMappings();
  const resolved = resolveArticleWithUserLayer(item.name);
  const primaryName = resolved.name || item.name;
  const matchedAlias = item.matchedAlias;
  editIncrementNotice.value = '';
  lastRestockSuggestionKey.value = null;

  // Check for existing open item (Spec 2.3.4):
  // On plain search tap (single unambiguous match or compatible plain match), increment by +1 and open inline/edit mode
  const openMatches = props.activeItems.filter(i => {
    const iResolved = resolveArticleWithUserLayer(i.name);
    if (resolved.taxonomyId && iResolved.taxonomyId && resolved.taxonomyId === iResolved.taxonomyId) return true;
    return i.name.trim().toLowerCase() === primaryName.trim().toLowerCase();
  });

  let existingToIncrement = null;
  if (openMatches.length === 1) {
    existingToIncrement = openMatches[0];
  } else if (openMatches.length > 1) {
    existingToIncrement = findMergeCandidate(
      openMatches,
      { name: primaryName, tags: JSON.stringify([]), taxonomy_id: resolved.taxonomyId },
      resolveArticleWithUserLayer
    );
  }

  if (existingToIncrement) {
    const prevSnapshot = {
      id: existingToIncrement.id,
      name: existingToIncrement.name,
      category: existingToIncrement.category,
      quantity: existingToIncrement.quantity,
      unit: existingToIncrement.unit,
      tags: existingToIncrement.tags
    };
    const newQty = (Number(existingToIncrement.quantity) || 1) + 1;
    openedFromNewAdd.value = false;
    triggerLightHaptic();
    emit('update', { id: existingToIncrement.id, quantity: newQty });
    setupEditItem({ ...existingToIncrement, quantity: newQty });
    editIncrementNotice.value = `Menge von „${existingToIncrement.name}“ auf ${newQty} erhöht`;
    if (!isLongPressEditMode.value) {
      rapidState.value = onRapidItemSelected(rapidState.value, {
        itemId: existingToIncrement.id,
        wasNewlyCreated: false,
        previousSnapshot: prevSnapshot,
        actionKind: 'updated'
      });
      showInlineCustomNoteInput.value = false;
      query.value = '';
      results.value = [];
      parsedQuickInput.value = null;
      barcodeError.value = '';
      keepRapidSearchFocus();
    }
    return;
  }

  // New item: instant save with quantity 1
  const newId = crypto.randomUUID();
  openedFromNewAdd.value = true;
  categoryChangedInModal.value = false;
  isCustomNewItem.value = Boolean(item._isCustomNew);

  const defUnit = resolved.defaultUnit || item.defaultUnit || item.unit || 'Stk';
  const taxSource = resolved.taxItem || item;
  const activeBarcode = item.scanned_barcode || pendingBarcode.value || null;
  selectedItem.value = {
    id: newId,
    name: primaryName,
    category: resolved.category || item.category || 'Sonstiges',
    subcategory: taxSource.subcategory || '',
    taxonomyId: resolved.taxonomyId || item.id || null,
    scanned_barcode: activeBarcode,
    icon: resolved.icon || item.icon || null,
    unit: defUnit,
    allowedUnits: resolved.allowedUnits || item.allowedUnits || ['Stk'],
    variants: taxSource.variants || null,
    attributes: taxSource.attributes || null,
    packSizes: taxSource.packSizes || null,
    tags: taxSource.tags || { constellations: [] }
  };
  currentQuantity.value = 1;
  currentUnit.value = defUnit;
  activeTags.value = [];
  customNoteInput.value = '';
  isSliderExpanded.value = false;
  lastAddedItemId.value = null;
  lastAddedIsScanned.value = false;
  isDetailsExpanded.value = false;
  seenLastAddedInList.value = false;
  showInlineCustomNoteInput.value = false;
  localNotesVersion.value++;

  if (matchedAlias && matchedAlias.toLowerCase() !== primaryName.toLowerCase()) {
    activeTags.value.push(matchedAlias);
  }

  populatePriceFieldFromContext({
    name: selectedItem.value.name,
    taxonomy_id: selectedItem.value.taxonomyId,
    scanned_barcode: activeBarcode,
    tags: JSON.stringify(activeTags.value)
  });

  // Emit 'add' immediately
  emit('add', {
    id: newId,
    name: selectedItem.value.name,
    category: selectedItem.value.category,
    quantity: currentQuantity.value,
    unit: currentUnit.value,
    tags: JSON.stringify(activeTags.value),
    note: '',
    taxonomy_id: selectedItem.value.taxonomyId,
    scanned_barcode: activeBarcode
  });

  if (!isLongPressEditMode.value) {
    rapidState.value = onRapidItemSelected(rapidState.value, {
      itemId: newId,
      wasNewlyCreated: true,
      previousSnapshot: null,
      actionKind: 'added'
    });
    query.value = '';
    results.value = [];
    parsedQuickInput.value = null;
    barcodeError.value = '';
    keepRapidSearchFocus();
  }
};

const confirmSelection = (bypassWarning = false) => {
  if (!query.value || query.value.trim() === '') return;

  // If natural-language modifiers are detected, Enter triggers immediate Quick-Add!
  if (shouldShowQuickAddCard(parsedQuickInput.value)) {
    quickAddParsedItem();
    return;
  }

  const qTrimmed = query.value.trim();
  const qLower = qTrimmed.toLowerCase();

  // Check Layer 1 (user mapping) -> Layer 2 (global taxonomy)
  const resolved = resolveArticleWithUserLayer(qTrimmed);
  if (resolved.source === 'user_mapping' || resolved.source === 'taxonomy') {
    const taxObj = resolved.taxItem || {};
    selectItem({
      ...taxObj,
      id: resolved.taxonomyId || taxObj.id,
      name: resolved.name,
      category: resolved.category,
      icon: resolved.icon,
      defaultUnit: resolved.defaultUnit,
      allowedUnits: resolved.allowedUnits
    });
    return;
  }

  const searchRes = searchWithUserOverrides(qTrimmed);
  if (searchRes.length > 0) {
    selectItem(searchRes[0]);
    return;
  }

  // Custom Item not in taxonomy
  const existingItem = props.activeItems.find(
    i => i.name.trim().toLowerCase() === qLower
  );
  if (existingItem) {
    const newQty = (Number(existingItem.quantity) || 1) + 1;
    openedFromNewAdd.value = false;
    emit('update', { id: existingItem.id, quantity: newQty });
    setupEditItem({ ...existingItem, quantity: newQty });
    editIncrementNotice.value = `Menge von „${existingItem.name}“ auf ${newQty} erhöht`;
    return;
  }

  const customItem = {
    name: qTrimmed,
    category: resolved.category || 'Sonstiges',
    unit: 'Stk',
    _isCustomNew: true,
    tags: { constellations: [] }
  };
  selectItem(customItem);
};

let savedAppScrollTop = 0;
let isBackgroundScrollLocked = false;
const lockBackgroundScroll = () => {
  if (isBackgroundScrollLocked) return;
  isBackgroundScrollLocked = true;
  const appShell = getAppScrollContainer();
  if (appShell) {
    savedAppScrollTop = appShell.scrollTop || 0;
    appShell.style.overflowY = 'hidden';
  }
};

const unlockBackgroundScroll = () => {
  if (!isBackgroundScrollLocked) return;
  isBackgroundScrollLocked = false;
  const appShell = getAppScrollContainer();
  if (appShell) {
    appShell.style.overflowY = '';
    if (savedAppScrollTop > 0) {
      appShell.scrollTop = savedAppScrollTop;
    }
  }
  savedAppScrollTop = 0;
  resetViewportScrollOffset();
};

const handleRapidUndo = () => {
  const { nextState, undoAction } = onRapidUndo(rapidState.value);
  if (!undoAction) return;
  triggerLightHaptic();

  if (undoAction.type === 'delete') {
    emit('delete', undoAction.itemId);
    if (lastRestockSuggestionKey.value) {
      recentlyAddedKeys.value = recentlyAddedKeys.value.filter(k => k !== lastRestockSuggestionKey.value);
    }
  } else if (undoAction.type === 'restore' && undoAction.snapshot) {
    emit('update', {
      id: undoAction.snapshot.id,
      name: undoAction.snapshot.name,
      category: undoAction.snapshot.category,
      quantity: undoAction.snapshot.quantity,
      unit: undoAction.snapshot.unit,
      tags: undoAction.snapshot.tags
    });
  }

  lastRestockSuggestionKey.value = null;
  pendingBarcode.value = null;
  selectedItem.value = null;
  activeTags.value = [];
  customNoteInput.value = '';
  showInlineCustomNoteInput.value = false;
  isSliderExpanded.value = false;
  lastAddedItemId.value = null;
  lastAddedIsScanned.value = false;
  isDetailsExpanded.value = false;
  seenLastAddedInList.value = false;
  openedFromNewAdd.value = false;
  rapidState.value = nextState;
  keepRapidSearchFocus();
};

const closeModal = () => {
  unlockBackgroundScroll();
  isSubmittingAction.value = false;
  isEditingName.value = false;
  hasPickedSuggestion.value = false;
  isContinuousAdd.value = false;
  rapidState.value = createInitialRapidState();
  showInlineCustomNoteInput.value = false;
  lastRestockSuggestionKey.value = null;
  query.value = '';
  results.value = [];
  parsedQuickInput.value = null;
  quickAddFeedback.value = '';
  editIncrementNotice.value = '';
  pendingBarcode.value = null;
  categoryChangedInModal.value = false;
  isCustomNewItem.value = false;
  selectedItem.value = null;
  activeTags.value = [];
  customNoteInput.value = '';
  isSliderExpanded.value = false;
  lastAddedItemId.value = null;
  lastAddedIsScanned.value = false;
  isDetailsExpanded.value = false;
  seenLastAddedInList.value = false;
  showTransferSelector.value = false;
  openedFromNewAdd.value = false;
  duplicateWarning.value = false;
  barcodeError.value = '';
  recentlyAddedKeys.value = [];
  dismissedKeys.value = [];
  emit('close');
};

const highlightText = (text, match) => {
  if (!match) return text;
  const escapedMatch = match.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const regex = new RegExp(`(${escapedMatch})`, 'gi');
  return text.replace(regex, '<strong>$1</strong>');
};

let modalBackListener = null;

const registerModalBackHandler = async () => {
  if (!Capacitor.isNativePlatform() || modalBackListener) return;
  try {
    modalBackListener = await CapApp.addListener('backButton', () => {
      if (showCategorySelector.value) {
        showCategorySelector.value = false;
      } else if (showScanner.value) {
        handleWebScannerClose();
      } else if (props.isOpen) {
        handleDismiss();
      }
    });
  } catch (err) {
    console.warn('Could not register modal backButton listener:', err);
  }
};

const unregisterModalBackHandler = async () => {
  if (modalBackListener) {
    try {
      await modalBackListener.remove();
    } catch (err) {
      // ignore
    }
    modalBackListener = null;
  }
};

onMounted(() => {
  syncVisualViewport();
  if (typeof ResizeObserver !== 'undefined') {
    chipsResizeObserver = new ResizeObserver(() => {
      recomputeChipRows();
    });
    if (chipsContainerRef.value) {
      chipsResizeObserver.observe(chipsContainerRef.value);
    }
  }
  if (props.isOpen) {
    lockBackgroundScroll();
    registerModalBackHandler();
    loadDueSuggestions();
    if (props.editItem) {
      openedFromNewAdd.value = false;
      setupEditItem(props.editItem);
    } else {
      rapidState.value = createInitialRapidState();
      nextTick(() => {
        inputRef.value?.focus({ preventScroll: true });
      });
    }
  }
});

watch(chipsContainerRef, (el, oldEl) => {
  if (chipsResizeObserver) {
    if (oldEl) chipsResizeObserver.unobserve(oldEl);
    if (el) {
      chipsResizeObserver.observe(el);
      recomputeChipRows();
    }
  }
});

onUnmounted(() => {
  if (chipsResizeObserver) {
    chipsResizeObserver.disconnect();
    chipsResizeObserver = null;
  }
  unregisterModalBackHandler();
  unlockBackgroundScroll();
});

watch(() => props.isOpen, (newVal) => {
  if (newVal) {
    isSubmittingAction.value = false;
    isEditingName.value = false;
    hasPickedSuggestion.value = false;
    lockBackgroundScroll();
    registerModalBackHandler();
    syncVisualViewport();
    recentlyAddedKeys.value = [];
    dismissedKeys.value = [];
    syncUserMappings();
    loadDueSuggestions();
    if (props.editItem) {
      openedFromNewAdd.value = false;
      setupEditItem(props.editItem);
    } else if (props.startWithScanner) {
      rapidState.value = createInitialRapidState();
      openedFromNewAdd.value = false;
      triggerScan();
    } else {
      rapidState.value = createInitialRapidState();
      showInlineCustomNoteInput.value = false;
      showScanner.value = false;
      openedFromNewAdd.value = false;
      nextTick(() => {
        inputRef.value?.focus({ preventScroll: true });
      });
    }
  } else {
    unregisterModalBackHandler();
    unlockBackgroundScroll();
    closeModal();
  }
});

watch(() => props.listId, () => {
  if (props.isOpen) {
    loadDueSuggestions();
  }
});

watch(() => props.editItem, (newVal) => {
  if (newVal && props.isOpen) {
    openedFromNewAdd.value = false;
    setupEditItem(newVal);
  }
});
</script>

<template>
  <Teleport to="body">
    <transition name="scrim-fade">
      <div
        v-if="isOpen"
        class="modal-backdrop"
        :class="{ 'is-rapid-backdrop': !isLongPressEditMode }"
        :style="backdropKeyboardStyle"
        @touchmove.self.prevent
        @click="handleDismiss"
      >
      <div
        class="modal-content"
        :class="{ 'is-details': isLongPressEditMode, 'is-rapid-add': !isLongPressEditMode }"
        @click.stop
        ref="sheetRef"
        :style="combinedModalStyle"
      >

        <!-- ADD ITEM MODAL (+ Artikel & Scanner) -->
        <div v-if="!isLongPressEditMode" class="streamlined-sheet add-mode-sheet">
          <BarcodeScanner v-if="showScanner" @close="handleWebScannerClose" @scan="handleScan" />

          <template v-else>
            <div class="ks-sheet__handle" @touchstart="onTouchStart" @touchmove="onTouchMove" @touchend="onTouchEnd"></div>

            <!-- Permanently Pinned Search / Name Header Input -->
            <div class="add-search-header">
              <div class="add-search-box" :class="{ 'is-focused': isSearchFocused }">
                <UiIcon name="ui-suche" :size="18" :color="isSearchFocused ? '#38bdf8' : '#94a3b8'" class="add-search-icon" />
                <input
                  ref="inputRef"
                  :value="query"
                  @input="handleInput($event); barcodeError = '';"
                  @focus="isSearchFocused = true"
                  @blur="handleSearchBlur"
                  type="text"
                  autocomplete="off"
                  autocorrect="off"
                  autocapitalize="sentences"
                  spellcheck="false"
                  enterkeyhint="done"
                  class="add-search-input"
                  :placeholder="lastAddedItemId ? 'Nächsten Artikel suchen...' : 'Artikel suchen oder hinzufügen...'"
                  @keyup.enter="confirmAddItem"
                />
                <button
                  type="button"
                  class="add-search-clear-btn"
                  :class="{ 'is-visible': query.trim().length > 0 }"
                  :disabled="query.trim().length === 0"
                  tabindex="-1"
                  @mousedown.prevent
                  @click="clearAddQuery"
                  aria-label="Eingabe löschen"
                >
                  <UiIcon name="ui-schliessen" :size="15" color="#cbd5e1" />
                </button>
              </div>
            </div>

            <div class="streamlined-scroll-body" @touchstart.stop>
              <div v-if="barcodeError" class="barcode-not-found-banner">
                <UiIcon name="ui-ausverkauft" :size="16" color="#fbbf24" />
                <span>{{ barcodeError }}</span>
              </div>

              <!-- Search Suggestions: Style C (3-Column Tiles) -->
              <div v-show="query.trim().length > 0" class="add-suggestions-wrap add-suggestions-wrap--list">
                <button
                  v-if="shouldShowQuickAddCard(parsedQuickInput)"
                  type="button"
                  class="quick-add-card"
                  :style="{ '--qa-accent': getCategoryDef(parsedQuickInput.matched_category).color }"
                  @mousedown.prevent
                  @click="confirmAddItem"
                >
                  <div class="quick-add-left" :style="{ color: getCategoryDef(parsedQuickInput.matched_category).color }">
                    <CategoryIcon :name="parsedQuickInput.matched_name" :category="parsedQuickInput.matched_category" size="30" />
                  </div>
                  <div class="quick-add-center">
                    <div class="quick-add-name-row">
                      <span class="quick-add-name">{{ parsedQuickInput.matched_name }}</span>
                      <span class="quick-add-cat-dot" :style="{ backgroundColor: getCategoryDef(parsedQuickInput.matched_category).color }"></span>
                    </div>
                  </div>
                  <div class="quick-add-right">
                    <span class="quick-add-qty-badge">{{ parsedQuickInput.count_quantity }}×</span>
                  </div>
                </button>

                <div class="search-results-stack">
                  <button
                    v-if="!hasExactSearchMatch && !hasStrongDirectMatches"
                    type="button"
                    class="search-result-row search-result-row--custom"
                    @mousedown.prevent
                    @click="confirmAddItem"
                  >
                    <div class="search-result-icon search-result-icon--custom">
                      <UiIcon name="ui-plus" :size="20" color="#38bdf8" />
                    </div>
                    <div class="search-result-info">
                      <span class="search-result-name">„{{ query.trim() }}“ neu hinzufügen</span>
                      <span class="search-result-cat">Benutzerdefinierter Artikel</span>
                    </div>
                    <div class="search-result-right">
                      <span class="search-result-plus">
                        <UiIcon name="ui-plus" :size="17" color="#38bdf8" />
                      </span>
                    </div>
                  </button>

                  <div v-if="results.length > 0" class="search-results-grid">
                    <button
                      v-for="item in results.slice(0, 18)"
                      :key="item.id || item.name"
                      type="button"
                      class="search-result-tile"
                      :class="{ 'is-already-open': getOpenItemQuantity(item) > 0 }"
                      :style="{ '--cat-color': getCategoryDef(item.category).color }"
                      @mousedown.prevent
                      @click="selectAddSuggestion(item)"
                    >
                      <span class="search-tile-accent" aria-hidden="true"></span>
                      <span v-if="getOpenItemQuantity(item) > 0" class="search-tile-count">{{ getOpenItemQuantity(item) }}×</span>
                      <span v-else class="search-tile-plus" aria-hidden="true">+</span>
                      <div class="search-tile-icon">
                        <CategoryIcon :name="item.name" :category="item.category" size="44" />
                      </div>
                      <span class="search-tile-name" v-html="highlightText(item.name, query)"></span>
                    </button>
                  </div>

                  <button
                    v-if="!hasExactSearchMatch && hasStrongDirectMatches"
                    type="button"
                    class="search-result-row search-result-row--custom"
                    @mousedown.prevent
                    @click="confirmAddItem"
                  >
                    <div class="search-result-icon search-result-icon--custom">
                      <UiIcon name="ui-plus" :size="20" color="#38bdf8" />
                    </div>
                    <div class="search-result-info">
                      <span class="search-result-name">„{{ query.trim() }}“ neu hinzufügen</span>
                      <span class="search-result-cat">Benutzerdefinierter Artikel</span>
                    </div>
                    <div class="search-result-right">
                      <span class="search-result-plus">
                        <UiIcon name="ui-plus" :size="17" color="#38bdf8" />
                      </span>
                    </div>
                  </button>
                </div>
              </div>

              <!-- Mode 2: Instant Mini-Editor (Immediately Available After Adding) -->
              <div v-if="query.trim().length === 0 && lastAddedItemId && selectedItem" class="instant-mini-editor">
                <div class="mini-editor-header">
                  <div class="mini-editor-header-left">
                    <div class="just-added-icon" :style="{ color: getCategoryDef(selectedItem.category).color }">
                      <CategoryIcon :name="selectedItem.name" :category="selectedItem.category" size="28" />
                    </div>
                    <div class="mini-editor-title-block">
                      <div class="mini-editor-name-row">
                        <span class="mini-editor-kicker">{{ lastAddedIsScanned ? 'Gescannt' : 'Hinzugefügt' }}</span>
                        <span class="mini-editor-name">{{ selectedItem.name }}</span>
                      </div>
                      <button
                        type="button"
                        class="category-select-btn category-select-btn--compact"
                        @mousedown.prevent
                        @click="showCategorySelector = true"
                        aria-label="Kategorie ändern"
                      >
                        <span
                          class="cat-dot"
                          :style="{
                            backgroundColor: getCategoryDef(selectedItem.category).color,
                            boxShadow: '0 0 8px ' + getCategoryDef(selectedItem.category).color
                          }"
                        ></span>
                        <span class="cat-label">{{ selectedItem.category }}</span>
                        <UiIcon name="ui-chevron-down" :size="13" color="#cbd5e1" class="cat-chevron" />
                      </button>
                    </div>
                  </div>

                  <div class="compact-header-stepper just-added-stepper">
                    <button
                      type="button"
                      class="stepper-btn"
                      :class="{ 'is-disabled': currentQuantity <= 1 }"
                      :disabled="currentQuantity <= 1"
                      @mousedown.prevent
                      @click="decrementQuantity"
                      aria-label="Menge verringern"
                    >
                      <UiIcon name="ui-minus" :size="14" color="#ffffff" />
                    </button>
                    <span class="stepper-value">{{ currentQuantity }}</span>
                    <button
                      type="button"
                      class="stepper-btn"
                      @mousedown.prevent
                      @click="incrementQuantity"
                      aria-label="Menge erhöhen"
                    >
                      <UiIcon name="ui-plus" :size="14" color="#ffffff" />
                    </button>
                  </div>
                </div>

                <!-- Seamless DETAILS & AUSPRÄGUNGEN Card -->
                <div class="details-card">
                  <div class="details-card-header">
                    <span class="details-card-title">DETAILS &amp; AUSPRÄGUNGEN</span>
                    <button
                      v-if="sortedDetailChips.length > 0 && hasChipOverflow"
                      type="button"
                      class="details-expand-link"
                      @mousedown.prevent
                      @click="isSliderExpanded = !isSliderExpanded; keepRapidSearchFocus()"
                    >
                      <span>{{ isSliderExpanded ? 'Weniger' : `Alle ${sortedDetailChips.length} anzeigen` }}</span>
                      <UiIcon :name="isSliderExpanded ? 'ui-chevron-up' : 'ui-chevron-down'" :size="14" color="#38bdf8" />
                    </button>
                  </div>

                  <div
                    v-if="sortedDetailChips.length > 0"
                    ref="chipsContainerRef"
                    class="details-chips-wrap"
                    :class="{ 'is-collapsed': !isSliderExpanded && hasChipOverflow }"
                    :style="(!isSliderExpanded && hasChipOverflow && collapsedChipsMaxHeight) ? { maxHeight: collapsedChipsMaxHeight } : null"
                    @touchstart.stop
                  >
                    <div
                      v-for="chip in sortedDetailChips"
                      :key="'add-chip-' + chip.label"
                      class="ks-chip tag-chip detail-chip-measure"
                      :class="{ active: activeTags.includes(chip.label), 'tag-custom-note': chip.isCustomNote }"
                      :style="activeTags.includes(chip.label) ? activeChipStyle : defaultChipStyle"
                    >
                      <button
                        type="button"
                        class="pill-main-btn"
                        @mousedown.prevent
                        @click="toggleTag(chip.label)"
                      >
                        {{ chip.label }}
                      </button>
                      <button
                        v-if="activeTags.includes(chip.label)"
                        type="button"
                        class="pill-remove-btn"
                        @mousedown.prevent
                        @click.stop="toggleTag(chip.label)"
                        aria-label="Auswahl entfernen"
                      >
                        <UiIcon name="ui-schliessen" :size="11" color="#e2e8f0" />
                      </button>
                      <button
                        v-else-if="chip.isCustomNote"
                        type="button"
                        class="pill-remove-btn"
                        @mousedown.prevent
                        @click.stop="handleRemoveCustomNote(chip.label)"
                        aria-label="Notiz löschen"
                      >
                        <UiIcon name="ui-schliessen" :size="11" color="#94a3b8" />
                      </button>
                    </div>
                  </div>

                  <!-- Integrated Note Row -->
                  <div class="details-note-row" :class="{ 'has-chips-above': sortedDetailChips.length > 0 }">
                    <UiIcon name="ui-plus" :size="16" color="#38bdf8" class="details-note-plus" />
                    <input
                      type="text"
                      v-model="customNoteInput"
                      placeholder="Eigene Notiz ergänzen..."
                      class="details-note-input"
                      @focus="scrollElementIntoView"
                      @keydown.enter.prevent="handleAddCustomNote"
                    />
                    <button
                      type="button"
                      class="details-note-btn"
                      :disabled="!customNoteInput.trim()"
                      @mousedown.prevent
                      @click="handleAddCustomNote"
                    >
                      Hinzufügen
                    </button>
                  </div>
                </div>

                <!-- 3-Column Flag Row -->
                <div class="meta-tags-three-col">
                  <button
                    v-for="tag in ['Dringend', 'Angebot', 'Wenn\'s passt']"
                    :key="'add-flag-' + tag"
                    type="button"
                    class="ks-chip meta-tag-col-btn"
                    :class="{ active: activeTags.includes(tag) }"
                    :style="activeTags.includes(tag) ? activeChipStyle : defaultChipStyle"
                    @mousedown.prevent
                    @click="toggleTag(tag)"
                  >
                    <UiIcon
                      :name="tag === 'Dringend' ? 'ui-dringend' : (tag === 'Angebot' ? 'ui-angebot' : 'ui-wenns-passt')"
                      :size="16"
                      color="#ffffff"
                    />
                    <span class="meta-tag-text">{{ tag }}</span>
                  </button>
                </div>
              </div>

              <!-- Idle State: Restock Suggestions ("Bald wieder leer") or Quiet Hint -->
              <div v-show="query.trim().length === 0 && !(lastAddedItemId && selectedItem)" class="rapid-idle-area">
                <div v-if="visibleDueSuggestions.length > 0" class="restock-suggestions-section">
                  <div class="restock-section-header">
                    <div class="restock-title-wrapper">
                      <span class="restock-title">Bald wieder leer</span>
                      <span class="restock-count-badge">{{ visibleDueSuggestions.length }}</span>
                    </div>
                  </div>
                  <div class="restock-chips-slider" @touchstart.stop @touchmove.stop>
                    <div
                      v-for="sug in visibleDueSuggestions"
                      :key="sug.article_key || sug.articleKey"
                      class="restock-card"
                      :style="{ '--cat-accent': getCategoryDef(sug.category).color }"
                      @mousedown.prevent
                      @click="selectAddSuggestion({ name: sug.display_name || sug.name, category: sug.category })"
                      role="button"
                      tabindex="0"
                    >
                      <button
                        type="button"
                        class="restock-dismiss-btn"
                        @mousedown.prevent
                        @click.stop="dismissSuggestion(sug)"
                        aria-label="Vorschlag verwerfen"
                      >
                        <UiIcon name="ui-schliessen" :size="12" color="#94a3b8" />
                      </button>
                      <div class="restock-card-main">
                        <div class="restock-icon-wrapper" :style="{ color: getCategoryDef(sug.category).color }">
                          <CategoryIcon :name="sug.display_name || sug.name" :category="sug.category" size="26" />
                        </div>
                        <div class="restock-card-text">
                          <span class="restock-item-name">{{ sug.display_name || sug.name }}</span>
                          <span class="restock-cadence">{{ sug.cadence_text || sug.cadenceText }}</span>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
                <div v-else-if="!barcodeError" class="rapid-empty-hint">
                  Artikel tippen – Kategorie, Menge, Ausprägungen &amp; Notizen erscheinen sofort.
                </div>
              </div>
            </div>

            <!-- Single Full-Width Fertig Footer -->
            <div class="modal-footer-single-btn">
              <button
                type="button"
                class="ks-btn-pill-primary full-width"
                @click="handleDone"
              >
                Fertig
              </button>
            </div>
          </template>
        </div>

        <!-- STREAMLINED EDIT ITEM MODAL -->
        <div v-else-if="selectedItem" class="streamlined-sheet edit-mode-sheet">
          <div class="ks-sheet__handle" @touchstart="onTouchStart" @touchmove="onTouchMove" @touchend="onTouchEnd"></div>

          <!-- Single-Row Header Stepper (no standalone X button) -->
          <div class="streamlined-header-row">
            <div class="streamlined-header-left">
              <div class="streamlined-icon-tile" :style="{ color: getCategoryDef(selectedItem.category).color }">
                <CategoryIcon :name="selectedItem.name" :category="selectedItem.category" size="42" />
              </div>
              <div class="streamlined-header-meta">
                <div v-if="isEditingName" class="inline-name-edit-wrap">
                  <input
                    ref="editNameInputRef"
                    v-model="editNameInput"
                    type="text"
                    class="inline-name-input"
                    @blur="commitNameEdit"
                    @keydown.enter.prevent="commitNameEdit"
                    @keydown.escape.prevent="isEditingName = false"
                  />
                </div>
                <button
                  v-else
                  type="button"
                  class="streamlined-name-btn"
                  @click="startNameEdit"
                  aria-label="Artikelnamen bearbeiten"
                >
                  <span class="streamlined-item-name">{{ selectedItem.name }}</span>
                  <UiIcon name="ui-bearbeiten" :size="14" color="#94a3b8" class="streamlined-edit-pencil" />
                </button>

                <button
                  type="button"
                  class="category-select-btn"
                  @click="showCategorySelector = true"
                  aria-label="Kategorie ändern"
                >
                  <span
                    class="cat-dot"
                    :style="{
                      backgroundColor: getCategoryDef(selectedItem.category).color,
                      boxShadow: '0 0 8px ' + getCategoryDef(selectedItem.category).color
                    }"
                  ></span>
                  <span class="cat-label">{{ selectedItem.category }}</span>
                  <UiIcon name="ui-chevron-down" :size="14" color="#cbd5e1" class="cat-chevron" />
                </button>
              </div>
            </div>

            <div class="compact-header-stepper">
              <button
                type="button"
                class="stepper-btn"
                :class="{ 'is-disabled': currentQuantity <= 1 }"
                :disabled="currentQuantity <= 1"
                @click="decrementQuantity"
                aria-label="Menge verringern"
              >
                <UiIcon name="ui-minus" :size="16" color="#ffffff" />
              </button>
              <span class="stepper-value">{{ currentQuantity }}</span>
              <button
                type="button"
                class="stepper-btn"
                @click="incrementQuantity"
                aria-label="Menge erhöhen"
              >
                <UiIcon name="ui-plus" :size="16" color="#ffffff" />
              </button>
            </div>
          </div>

          <div class="streamlined-scroll-body" @touchstart.stop>
            <!-- Seamless DETAILS & AUSPRÄGUNGEN Card -->
            <div class="details-card">
              <div class="details-card-header">
                <span class="details-card-title">DETAILS &amp; AUSPRÄGUNGEN</span>
                <button
                  v-if="sortedDetailChips.length > 0 && hasChipOverflow"
                  type="button"
                  class="details-expand-link"
                  @click="isSliderExpanded = !isSliderExpanded"
                >
                  <span>{{ isSliderExpanded ? 'Weniger' : `Alle ${sortedDetailChips.length} anzeigen` }}</span>
                  <UiIcon :name="isSliderExpanded ? 'ui-chevron-up' : 'ui-chevron-down'" :size="14" color="#38bdf8" />
                </button>
              </div>

              <div
                v-if="sortedDetailChips.length > 0"
                ref="chipsContainerRef"
                class="details-chips-wrap"
                :class="{ 'is-collapsed': !isSliderExpanded && hasChipOverflow }"
                :style="(!isSliderExpanded && hasChipOverflow && collapsedChipsMaxHeight) ? { maxHeight: collapsedChipsMaxHeight } : null"
                @touchstart.stop
              >
                <div
                  v-for="chip in sortedDetailChips"
                  :key="'edit-chip-' + chip.label"
                  class="ks-chip tag-chip detail-chip-measure"
                  :class="{ active: activeTags.includes(chip.label), 'tag-custom-note': chip.isCustomNote }"
                  :style="activeTags.includes(chip.label) ? activeChipStyle : defaultChipStyle"
                >
                  <button
                    type="button"
                    class="pill-main-btn"
                    @click="toggleTag(chip.label)"
                  >
                    {{ chip.label }}
                  </button>
                  <button
                    v-if="activeTags.includes(chip.label)"
                    type="button"
                    class="pill-remove-btn"
                    @click.stop="toggleTag(chip.label)"
                    aria-label="Auswahl entfernen"
                  >
                    <UiIcon name="ui-schliessen" :size="11" color="#e2e8f0" />
                  </button>
                  <button
                    v-else-if="chip.isCustomNote"
                    type="button"
                    class="pill-remove-btn"
                    @click.stop="handleRemoveCustomNote(chip.label)"
                    aria-label="Notiz löschen"
                  >
                    <UiIcon name="ui-schliessen" :size="11" color="#94a3b8" />
                  </button>
                </div>
              </div>

              <!-- Integrated Note Row -->
              <div class="details-note-row" :class="{ 'has-chips-above': sortedDetailChips.length > 0 }">
                <UiIcon name="ui-plus" :size="16" color="#38bdf8" class="details-note-plus" />
                <input
                  type="text"
                  v-model="customNoteInput"
                  placeholder="Eigene Notiz ergänzen..."
                  class="details-note-input"
                  @focus="scrollElementIntoView"
                  @keydown.enter.prevent="handleAddCustomNote"
                />
                <button
                  type="button"
                  class="details-note-btn"
                  :disabled="!customNoteInput.trim()"
                  @click="handleAddCustomNote"
                >
                  Hinzufügen
                </button>
              </div>
            </div>

            <!-- 3-Column Flag Row -->
            <div class="meta-tags-three-col">
              <button
                v-for="tag in ['Dringend', 'Angebot', 'Wenn\'s passt']"
                :key="'edit-flag-' + tag"
                type="button"
                class="ks-chip meta-tag-col-btn"
                :class="{ active: activeTags.includes(tag) }"
                :style="activeTags.includes(tag) ? activeChipStyle : defaultChipStyle"
                @click="toggleTag(tag)"
              >
                <UiIcon
                  :name="tag === 'Dringend' ? 'ui-dringend' : (tag === 'Angebot' ? 'ui-angebot' : 'ui-wenns-passt')"
                  :size="16"
                  color="#ffffff"
                />
                <span class="meta-tag-text">{{ tag }}</span>
              </button>
            </div>
          </div>

          <!-- Classic Two-Button Footer (Löschen | Fertig) -->
          <div class="modal-footer-two-btn">
            <button
              type="button"
              class="ks-btn-pill-danger flex-1"
              @click="handleDelete"
            >
              Löschen
            </button>
            <button
              type="button"
              class="ks-btn-pill-primary flex-1"
              @click="handleDone"
            >
              Fertig
            </button>
          </div>
        </div>

        <!-- Category Selector Sheet -->
        <transition name="sheet-slide">
          <div v-if="showCategorySelector" class="ks-sheet" :style="catSheetStyle" @click.stop style="z-index: 101;">
            <div class="ks-sheet__handle" @touchstart="onCatTouchStart" @touchmove="onCatTouchMove" @touchend="onCatTouchEnd"></div>
            <h3 class="sheet-heading">Kategorie auswählen</h3>
            <div class="category-list">
              <button
                v-for="cat in orderedCategories"
                :key="cat.name"
                class="category-list-item"
                @click="selectCategory(cat.name)"
              >
                <span class="cat-color-dot" :style="{ backgroundColor: cat.color }"></span>
                <span class="cat-name">{{ cat.name }}</span>
                <svg v-if="selectedItem?.category === cat.name" class="check-icon" viewBox="0 0 24 24"><path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"/></svg>
              </button>
            </div>
            <button class="ks-btn-pill-secondary full-width mt-3" @click="showCategorySelector = false">Abbrechen</button>
          </div>
        </transition>

      </div>
    </div>
    </transition>
  </Teleport>
</template>

<style scoped>
.modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(7, 11, 20, 0.72);
  z-index: 100;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  isolation: isolate;
}

.modal-backdrop.is-rapid-backdrop {
  align-items: flex-start;
  padding-top: max(52px, env(safe-area-inset-top, 0px));
}

.modal-content {
  background: rgba(15, 23, 42, 0.74);
  -webkit-backdrop-filter: blur(24px) saturate(165%);
  backdrop-filter: blur(24px) saturate(165%);
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-bottom: none;
  width: 100%;
  max-width: var(--ks-page-width);
  max-height: 85vh;
  max-height: 85dvh;
  display: flex;
  flex-direction: column;
  border-radius: 28px 28px 0 0;
  padding: 16px;
  padding-bottom: max(16px, env(safe-area-inset-bottom, 0px));
  box-shadow: 0 -10px 40px rgba(0, 0, 0, 0.6);
  transition: transform 0.3s cubic-bezier(0.2, 0, 0, 1);
}

.modal-content.is-details {
  max-height: 90vh;
  max-height: 90dvh;
}

.ks-sheet__handle {
  width: 48px;
  height: 6px;
  background: #334155;
  border-radius: 3px;
  margin: 0 auto 16px auto;
  flex-shrink: 0;
}

.search-step {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  position: relative;
}

.modal-header {
  display: flex;
  align-items: center;
  margin-bottom: 16px;
}

.modal-header--details {
  margin-top: 0;
  padding-bottom: 14px;
}

.header-content {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  width: 100%;
}

.header-text-col {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
}

.detail-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
}

.item-title {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  color: #f8fafc;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
  min-width: 0;
}

.detail-close-btn {
  width: 44px;
  height: 44px;
  margin: -6px -8px -6px 0;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.12);
  color: #e2e8f0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: background 0.15s, color 0.15s;
}

.detail-close-btn:active {
  background: rgba(255, 255, 255, 0.18);
}

.category-select-btn {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  background: rgba(30, 41, 59, 0.85);
  border: 1px solid rgba(51, 65, 85, 0.85);
  border-radius: 10px;
  padding: 6px 12px;
  font-size: 13px;
  color: #e2e8f0;
  width: 100%;
  max-width: 100%;
  min-width: 0;
  cursor: pointer;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.05);
}

.cat-pill-content {
  display: flex;
  align-items: center;
  gap: 8px;
  overflow: hidden;
  min-width: 0;
  flex: 1;
}

.cat-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  flex-shrink: 0;
}

.cat-label {
  flex: 1;
  min-width: 0;
  text-align: left;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-weight: 500;
}

.cat-chevron {
  flex-shrink: 0;
  opacity: 0.7;
}

.modal-input {
  width: 100%;
  background: var(--ks-surface-2);
  border: 1px solid transparent;
  border-radius: 12px;
  padding: 14px 16px;
  font-size: 18px;
  color: var(--ks-text);
  outline: none;
  transition: border-color 0.2s;
}

.modal-input::placeholder {
  color: var(--ks-text-muted);
}

.barcode-not-found-banner {
  background: rgba(239, 68, 68, 0.15);
  border: 1px solid rgba(239, 68, 68, 0.35);
  color: #fca5a5;
  padding: 8px 12px;
  border-radius: 12px;
  font-size: 13px;
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  line-height: 1.35;
}

.barcode-not-found-banner svg {
  flex-shrink: 0;
  fill: #ef4444;
}

.close-btn {
  margin-left: 8px;
  width: 44px;
  height: 44px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.close-btn svg { width: 24px; height: 24px; fill: currentColor; }

.results-list {
  display: flex;
  flex-direction: column;
  overflow-y: auto;
  gap: 8px;
  flex: 1;
  min-height: 0;
}

.ks-grid {
  display: grid;
  gap: 8px;
  align-items: start;
}

.grid-card {
  display: flex; flex-direction: column;
  border-radius: 1rem;
  padding: 8px;
  cursor: pointer; text-align: center;
  transition: transform 0.1s, opacity 0.2s, background 0.2s, border-color 0.3s;
  position: relative;
  background: #1e293b !important;
  border: none;
  min-height: 0;
  overflow: hidden;
  justify-content: flex-start;
  align-items: center;
  color: white !important;
}

.grid-card:active { transform: scale(0.95); }
.grid-card:hover { background: #334155 !important; }

.icon-svg { display: flex; align-items: center; justify-content: center; }
.icon-svg :deep(svg),
.icon-svg :deep(img) { width: 55px !important; height: 55px !important; }

.card-text-area {
  display: flex; flex-direction: column;
  margin-top: 4px;
  width: 100%;
  position: relative;
  z-index: 1;
}

.item-name {
  font-size: 12px; font-weight: 600;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  overflow: hidden; line-height: 1.2; color: var(--ks-text);
}

.item-regular-tags {
  font-size: 10px; color: #94a3b8; line-height: 1.2;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  margin-top: 2px;
}

.no-results {
  padding: 16px;
  text-align: center;
  color: var(--ks-text-muted);
  font-size: 14px;
}

/* Step 2 Layout */
.tags-step {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
}

.tags-content {
  overflow-y: auto;
  padding-bottom: 12px;
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

/* Quantity Stepper Row */
.quantity-stepper-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  background: rgba(30, 41, 59, 0.7);
  border: 1px solid rgba(51, 65, 85, 0.7);
  border-radius: 14px;
  margin-bottom: 16px;
  flex-shrink: 0;
}

.quantity-stepper-label {
  font-size: 15px;
  font-weight: 600;
  color: #e2e8f0;
}

.quantity-stepper-controls {
  display: flex;
  align-items: center;
  gap: 10px;
}

.stepper-btn {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: #334155;
  border: 1px solid #475569;
  color: #f8fafc;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background 0.15s, opacity 0.15s, transform 0.1s;
  user-select: none;
  -webkit-tap-highlight-color: transparent;
}

.stepper-btn:active {
  transform: scale(0.92);
}

.stepper-btn.is-disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.stepper-value {
  font-size: 17px;
  font-weight: 700;
  color: #f8fafc;
  min-width: 28px;
  text-align: center;
}

/* Variant Slider */
.slider-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  flex-shrink: 0;
}

.slider-title {
  font-size: 13px;
  font-weight: 600;
  color: #cbd5e1;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.slider-expand-btn {
  background: transparent;
  border: none;
  color: var(--ks-primary, #38bdf8);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  padding: 6px 10px;
  min-height: 36px;
  border-radius: 8px;
}

.variant-slider {
  display: flex;
  gap: 8px;
  overflow-x: auto;
  white-space: nowrap;
  touch-action: pan-x;
  -webkit-overflow-scrolling: touch;
  padding-bottom: 6px;
  scrollbar-width: none;
  flex-shrink: 0;
}

.variant-slider::-webkit-scrollbar {
  display: none;
}

.variant-slider.is-expanded {
  flex-wrap: wrap;
  overflow-x: visible;
  white-space: normal;
}

.ks-chip.tag-chip {
  height: 34px;
  min-height: 34px;
  max-height: 34px;
  padding: 0 11px;
  border-radius: 9px;
  font-size: 13px;
  font-weight: 500;
  line-height: 1;
  border: 1px solid #334155;
  color: #e2e8f0;
  background: #1e293b;
  cursor: pointer;
  transition: all 0.15s ease;
  white-space: nowrap;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: 100%;
  box-sizing: border-box;
}

.ks-chip.tag-chip.active,
.ks-chip.tag-chip.tag-custom-note {
  padding: 0 5px 0 11px;
  height: 34px;
  min-height: 34px;
  max-height: 34px;
}

.ks-chip.tag-chip.active {
  border-color: currentColor;
}

.pill-main-btn {
  background: transparent;
  border: none;
  color: inherit;
  font: inherit;
  line-height: 1;
  padding: 0;
  height: 100%;
  display: inline-flex;
  align-items: center;
  cursor: pointer;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 240px;
}

.pill-remove-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  margin-right: 0;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: #cbd5e1;
  transition: background 0.15s, color 0.15s;
  cursor: pointer;
  flex-shrink: 0;
}

.pill-remove-btn:hover,
.pill-remove-btn:active {
  background: rgba(239, 68, 68, 0.25);
  color: #fca5a5;
}

/* Custom Note Input */
.custom-note-input-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
  margin-bottom: 16px;
  position: relative;
  flex-shrink: 0;
}

.custom-note-input {
  flex: 1;
  min-width: 0;
  min-height: 44px;
  background: #1e293b;
  border: 1px solid #475569;
  border-radius: 12px;
  padding: 10px 48px 10px 14px;
  font-size: 16px;
  color: #f8fafc;
  outline: none;
  transition: border-color 0.2s;
}

.custom-note-input::placeholder {
  color: #94a3b8;
}

.custom-note-input:focus {
  border-color: var(--ks-primary, #38bdf8);
}

.custom-note-add-btn {
  position: absolute;
  right: 4px;
  top: 50%;
  transform: translateY(-50%);
  width: 36px;
  height: 36px;
  border-radius: 9px;
  background: var(--ks-primary, #38bdf8);
  border: none;
  color: #0f172a;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: opacity 0.15s, transform 0.1s;
}

.custom-note-add-btn::before {
  content: '';
  position: absolute;
  inset: -4px;
}

.custom-note-add-btn:active {
  transform: translateY(-50%) scale(0.92);
}

.custom-note-add-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

/* Meta-tags 3-Column Row */
.meta-tags-three-col {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  margin-bottom: 16px;
  flex-shrink: 0;
}

.meta-tag-col-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 10px 8px;
  min-height: 44px;
  border-radius: 12px;
  font-size: 13px;
  font-weight: 500;
  background: #1e293b;
  border: 1px solid #334155;
  color: #e2e8f0;
  cursor: pointer;
  transition: all 0.15s ease;
}

.meta-tag-col-btn.active {
  border-color: currentColor;
}

.meta-tag-text {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* Modal Footer Two Buttons */
.modal-footer-two-btn {
  display: flex;
  gap: 12px;
  margin-top: auto;
  padding-top: 12px;
}

.flex-1 {
  flex: 1;
}

/* Category Selector */
.category-list {
  display: flex; flex-direction: column; gap: 4px; max-height: 55vh; overflow-y: auto; margin-top: 12px;
}
.category-list-item {
  display: flex; align-items: center; padding: 12px 16px;
  background: var(--ks-surface-2); border: none; border-radius: 12px;
  cursor: pointer; color: var(--ks-text); font-size: 16px; text-align: left;
}
.cat-color-dot { width: 12px; height: 12px; border-radius: 50%; margin-right: 12px; flex-shrink: 0; }
.cat-name { flex: 1; }
.check-icon { width: 20px; height: 20px; fill: var(--ks-primary); }

.mt-3 {
  margin-top: 12px;
}
.full-width {
  width: 100%;
  padding: 16px;
  font-size: 16px;
  font-weight: 600;
}

/* Restock Suggestions Section ("Bald wieder leer") */
.restock-suggestions-section {
  display: flex;
  flex-direction: column;
  margin-bottom: 12px;
}

@keyframes restockFadeIn {
  from {
    opacity: 0;
    transform: translateY(-4px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.restock-section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 4px 6px 4px;
}

.restock-title-wrapper {
  display: flex;
  align-items: center;
  gap: 6px;
}

.restock-header-icon {
  color: #38bdf8;
}

.restock-title {
  font-size: 12px;
  font-weight: 700;
  color: #94a3b8;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.restock-count-badge {
  font-size: 11px;
  font-weight: 700;
  background: rgba(56, 189, 248, 0.15);
  color: #38bdf8;
  padding: 1px 6px;
  border-radius: 9999px;
}

.restock-chips-slider {
  display: flex;
  gap: 8px;
  overflow-x: auto;
  overflow-y: hidden;
  padding: 4px 4px 8px 4px;
  scrollbar-width: none;
  scroll-snap-type: x mandatory;
}

.restock-chips-slider::-webkit-scrollbar {
  display: none;
}

.restock-card {
  position: relative;
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  gap: 8px;
  background: rgba(30, 41, 59, 0.9);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-left: 3px solid var(--cat-accent, #38bdf8);
  border-radius: 14px;
  padding: 8px 10px 8px 10px;
  min-height: 48px;
  cursor: pointer;
  user-select: none;
  touch-action: pan-x;
  scroll-snap-align: start;
  transition: transform 0.15s ease, background-color 0.15s ease, opacity 0.2s ease;
}

.restock-card:active {
  transform: scale(0.96);
  background: rgba(51, 65, 85, 0.95);
}

.restock-card-main {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.restock-icon-wrapper {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.05);
}

.restock-card-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.restock-item-name {
  font-size: 13px;
  font-weight: 600;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 130px;
}

.restock-cadence {
  font-size: 11px;
  color: #94a3b8;
  white-space: nowrap;
}

.restock-add-badge {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: rgba(56, 189, 248, 0.15);
  color: #38bdf8;
  flex-shrink: 0;
  margin-left: 2px;
}

.restock-dismiss-btn {
  position: absolute;
  top: -6px;
  right: -6px;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: #334155;
  border: 1px solid rgba(255, 255, 255, 0.2);
  color: #94a3b8;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  padding: 0;
  transition: all 0.15s ease;
  z-index: 2;
}

.restock-dismiss-btn::before {
  content: '';
  position: absolute;
  top: -8px;
  left: -8px;
  right: -8px;
  bottom: -8px;
}

.restock-dismiss-btn:hover,
.restock-dismiss-btn:active {
  background: #475569;
  color: #f8fafc;
  transform: scale(1.1);
}

/* Quick-Add Card & Feedback */
.quick-add-card {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  margin-bottom: 10px;
  border-radius: 16px;
  background: linear-gradient(135deg, rgba(14, 165, 233, 0.16), rgba(30, 41, 59, 0.96));
  border: 1px solid rgba(56, 189, 248, 0.45);
  border-left: 4px solid var(--qa-accent, #38bdf8);
  color: #f8fafc;
  text-align: left;
  cursor: pointer;
  box-sizing: border-box;
  transition: transform 0.12s ease, background 0.15s ease;
}

.quick-add-card:active {
  transform: scale(0.98);
}

.quick-add-left {
  width: 40px;
  height: 40px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.06);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.quick-add-center {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.quick-add-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.quick-add-name {
  font-size: 15px;
  font-weight: 700;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.quick-add-cat-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}

.quick-add-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.qa-pill {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 9999px;
  line-height: 1.3;
}

.qa-pill--variant {
  background: rgba(56, 189, 248, 0.15);
  color: #7dd3fc;
}

.qa-pill--custom {
  background: rgba(148, 163, 184, 0.18);
  color: #e2e8f0;
}

.qa-pill--meta {
  background: rgba(244, 63, 94, 0.2);
  color: #fda4af;
}

.quick-add-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.quick-add-qty-badge {
  font-size: 15px;
  font-weight: 800;
  color: #38bdf8;
}

.quick-add-plus-btn {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: #38bdf8;
  color: #0f172a;
  display: flex;
  align-items: center;
  justify-content: center;
}

.quick-add-feedback-banner,
.edit-increment-notice {
  display: flex;
  align-items: center;
  gap: 8px;
  background: rgba(34, 197, 94, 0.14);
  border: 1px solid rgba(34, 197, 94, 0.35);
  color: #86efac;
  border-radius: 12px;
  padding: 8px 12px;
  font-size: 13px;
  font-weight: 600;
  margin-bottom: 10px;
}

.detail-secondary-actions-wrap {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex-shrink: 0;
}

.detail-secondary-actions-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.detail-action-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 10px 12px;
  min-height: 44px;
  border-radius: 12px;
  border: 1px solid rgba(148, 163, 184, 0.25);
  background: rgba(30, 41, 59, 0.72);
  color: #e2e8f0;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.16s ease;
}

.detail-action-btn:active {
  transform: scale(0.97);
}

.detail-action-btn.is-unavailable-active {
  background: rgba(245, 158, 11, 0.18);
  border-color: rgba(245, 158, 11, 0.55);
  color: #fbbf24;
  box-shadow: 0 0 12px rgba(245, 158, 11, 0.15);
}

.detail-action-btn.is-transfer-expanded {
  background: rgba(56, 189, 248, 0.14);
  border-color: rgba(56, 189, 248, 0.45);
  color: #7dd3fc;
}

.inline-transfer-picker {
  padding: 8px 10px;
  border-radius: 12px;
  background: rgba(15, 23, 42, 0.85);
  border: 1px solid rgba(56, 189, 248, 0.25);
}

.inline-transfer-empty {
  font-size: 12px;
  color: #94a3b8;
  text-align: center;
  padding: 4px 0;
}

.inline-transfer-chips {
  display: flex;
  flex-wrap: nowrap;
  gap: 8px;
  overflow-x: auto;
  padding-bottom: 2px;
  scrollbar-width: none;
}

.inline-transfer-chips::-webkit-scrollbar {
  display: none;
}

.inline-transfer-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 11px;
  border-radius: 9999px;
  background: rgba(30, 41, 59, 0.9);
  border: 1px solid rgba(148, 163, 184, 0.28);
  color: #f8fafc;
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
}

.inline-transfer-chip:active {
  transform: scale(0.96);
  border-color: rgba(56, 189, 248, 0.6);
}

.inline-transfer-count {
  font-size: 11px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 9999px;
  background: rgba(56, 189, 248, 0.18);
  color: #7dd3fc;
}

.price-input-card {
  padding: 10px 14px;
  background: rgba(30, 41, 59, 0.55);
  border: 1px solid rgba(51, 65, 85, 0.65);
  border-radius: 14px;
  margin-bottom: 14px;
  flex-shrink: 0;
}

.price-input-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.price-input-label-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.price-input-label {
  font-size: 14px;
  font-weight: 600;
  color: #e2e8f0;
}

.price-total-hint {
  font-size: 12px;
  font-weight: 600;
  color: #cbd5e1;
  font-variant-numeric: tabular-nums;
}

.price-input-box {
  display: flex;
  align-items: center;
  gap: 4px;
  background: rgba(15, 23, 42, 0.8);
  border: 1px solid rgba(71, 85, 105, 0.8);
  border-radius: 10px;
  padding: 6px 10px;
  min-height: 44px;
  width: 132px;
  flex-shrink: 0;
}

.price-input-box.has-error {
  border-color: rgba(248, 113, 113, 0.85);
}

.price-field {
  width: 100%;
  background: transparent;
  border: none;
  outline: none;
  color: #f8fafc;
  font-size: 15px;
  font-weight: 600;
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.price-field::placeholder {
  color: #94a3b8;
  font-weight: 500;
}

.price-currency-suffix {
  font-size: 13px;
  font-weight: 600;
  color: #cbd5e1;
}

.price-clear-btn {
  width: 28px;
  height: 28px;
  border-radius: 9999px;
  border: none;
  background: rgba(148, 163, 184, 0.2);
  color: #e2e8f0;
  font-size: 14px;
  line-height: 1;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  margin-left: 2px;
}

.price-error-msg {
  margin: 6px 0 0;
  font-size: 12px;
  color: #f87171;
}

/* CONTINUOUS RAPID ADD-ITEM STYLES */
.modal-content.is-rapid-add {
  align-self: flex-start;
  height: calc(100% - 4px);
  max-height: calc(100% - 4px);
  background: #0f172a;
  background-image: linear-gradient(180deg, #131c31 0%, #0a0f1a 100%);
  -webkit-backdrop-filter: none;
  backdrop-filter: none;
  padding: 10px 12px max(12px, env(safe-area-inset-bottom, 0px));
}

.modal-content.is-rapid-add .ks-sheet__handle {
  margin: 0 auto 8px auto;
}

.modal-content.is-rapid-add .streamlined-sheet {
  gap: 8px;
}

.add-search-header,
.streamlined-footer {
  flex-shrink: 0;
}

.rapid-add-shell {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
}

.rapid-sheet-handle {
  margin: 0 auto 10px auto;
}

.rapid-scroll-area {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  padding-bottom: 10px;
}

.rapid-results-list {
  overflow-y: visible;
  flex: none;
}

.search-tile-open-badge {
  position: absolute;
  top: 5px;
  right: 5px;
  z-index: 3;
  font-size: 10px;
  font-weight: 800;
  padding: 2px 6px;
  border-radius: 9999px;
  background: rgba(16, 185, 129, 0.22);
  border: 1px solid rgba(52, 211, 153, 0.48);
  color: #6ee7b7;
  pointer-events: none;
}

.grid-card.is-already-open {
  border: 1px solid rgba(52, 211, 153, 0.35);
}

.rapid-idle-area {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.rapid-empty-hint {
  padding: 12px 14px;
  border-radius: 14px;
  background: rgba(30, 41, 59, 0.55);
  border: 1px solid rgba(148, 163, 184, 0.14);
  color: #94a3b8;
  font-size: 13px;
  line-height: 1.4;
  text-align: center;
}

.inline-details-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.inline-confirm-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 14px;
  background: rgba(16, 185, 129, 0.12);
  border: 1px solid rgba(16, 185, 129, 0.35);
}

.inline-confirm-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.inline-confirm-icon {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
}

.inline-confirm-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.inline-confirm-status {
  font-size: 14px;
  font-weight: 700;
  color: #6ee7b7;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.inline-confirm-sub {
  font-size: 12px;
  color: #cbd5e1;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.inline-undo-btn {
  padding: 8px 14px;
  min-height: 44px;
  border-radius: 9999px;
  border: 1px solid rgba(248, 113, 113, 0.55);
  background: rgba(239, 68, 68, 0.18);
  color: #fecaca;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
}

.inline-undo-btn:active {
  transform: scale(0.95);
}

.rapid-stepper-row {
  margin-bottom: 0;
}

.rapid-variant-slider {
  margin-bottom: 0;
}

.rapid-meta-tags {
  margin-bottom: 0;
}

.inline-note-wrap {
  display: flex;
  flex-direction: column;
}

.inline-note-toggle-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  align-self: flex-start;
  padding: 8px 14px;
  min-height: 44px;
  border-radius: 9999px;
  border: 1px dashed rgba(148, 163, 184, 0.45);
  background: rgba(30, 41, 59, 0.65);
  color: #e2e8f0;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.inline-note-toggle-btn:active {
  transform: scale(0.97);
}

.rapid-custom-note-row {
  margin-bottom: 0;
}

.rapid-bottom-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
  flex-shrink: 0;
}

.rapid-bottom-input {
  flex: 1;
  min-width: 0;
  padding: 12px 14px;
  font-size: 16px;
}

.rapid-done-btn {
  padding: 12px 16px;
  border-radius: 12px;
  border: 1px solid rgba(148, 163, 184, 0.28);
  background: rgba(30, 41, 59, 0.9);
  color: #e2e8f0;
  font-size: 14px;
  font-weight: 700;
  white-space: nowrap;
  cursor: pointer;
  flex-shrink: 0;
}

.rapid-done-btn.is-primary {
  background: var(--ks-primary, #38bdf8);
  border-color: transparent;
  color: #0f172a;
}

.rapid-done-btn:active {
  transform: scale(0.96);
}

/* =========================================================
   STREAMLINED EDIT & ADD MODAL STYLES
   ========================================================= */
.streamlined-sheet {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  gap: 12px;
}

.streamlined-scroll-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  touch-action: pan-y;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-right: 2px;
  padding-bottom: 12px;
}

.streamlined-header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 2px 0;
}

.streamlined-header-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  flex: 1;
}

.streamlined-icon-tile {
  width: 52px;
  height: 52px;
  border-radius: 14px;
  background: rgba(30, 41, 59, 0.9);
  border: 1px solid rgba(148, 163, 184, 0.18);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.streamlined-header-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
  min-width: 0;
  flex: 1;
}

.streamlined-name-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: none;
  border: none;
  padding: 0;
  margin: 0;
  text-align: left;
  cursor: pointer;
  max-width: 100%;
  min-width: 0;
}

.streamlined-item-name {
  font-size: 18px;
  font-weight: 700;
  line-height: 1.22;
  color: #f8fafc;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}

.streamlined-edit-pencil {
  opacity: 0.72;
  flex-shrink: 0;
}

.inline-name-edit-wrap {
  width: 100%;
}

.inline-name-input {
  width: 100%;
  background: rgba(30, 41, 59, 0.95);
  border: 1px solid #38bdf8;
  border-radius: 10px;
  padding: 6px 10px;
  color: #f8fafc;
  font-size: 16px;
  font-weight: 700;
  outline: none;
}

.compact-header-stepper {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: rgba(30, 41, 59, 0.92);
  border: 1px solid rgba(148, 163, 184, 0.22);
  border-radius: 14px;
  padding: 4px;
  flex-shrink: 0;
}

.compact-header-stepper .stepper-btn {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  border: none;
  background: rgba(51, 65, 85, 0.85);
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: transform 0.12s ease, opacity 0.15s ease;
}

.compact-header-stepper .stepper-btn:active:not(:disabled) {
  transform: scale(0.92);
}

.compact-header-stepper .stepper-btn.is-disabled,
.compact-header-stepper .stepper-btn:disabled {
  opacity: 0.35;
  cursor: default;
}

.compact-header-stepper .stepper-value {
  min-width: 24px;
  text-align: center;
  font-size: 16px;
  font-weight: 700;
  color: #f8fafc;
}

/* Seamless DETAILS & AUSPRÄGUNGEN Card */
.details-card {
  background: rgba(15, 23, 42, 0.72);
  border: 1px solid rgba(148, 163, 184, 0.18);
  border-radius: 18px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.details-card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.details-card-title {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #94a3b8;
}

.details-expand-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  background: none;
  border: none;
  padding: 2px 0;
  color: #38bdf8;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.details-chips-wrap {
  position: relative;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.details-chips-wrap.is-collapsed {
  overflow: hidden;
}

.details-note-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-top: 2px;
}

.details-note-row.has-chips-above {
  border-top: 1px solid rgba(148, 163, 184, 0.14);
  padding-top: 10px;
}

.details-note-plus {
  flex-shrink: 0;
}

.details-note-input {
  flex: 1;
  min-width: 0;
  background: transparent;
  border: none;
  outline: none;
  color: #f8fafc;
  font-size: 16px;
  padding: 6px 0;
}

.details-note-input::placeholder {
  color: #64748b;
}

.details-note-btn {
  padding: 7px 12px;
  border-radius: 9999px;
  border: 1px solid rgba(56, 189, 248, 0.35);
  background: rgba(56, 189, 248, 0.16);
  color: #bae6fd;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
  flex-shrink: 0;
}

.details-note-btn:disabled {
  opacity: 0.4;
  cursor: default;
}

/* Add Modal Search Header & Suggestions */
.add-search-header {
  padding-bottom: 2px;
}

.add-search-box {
  display: flex;
  align-items: center;
  gap: 10px;
  background: rgba(30, 41, 59, 0.9);
  border: 1px solid rgba(148, 163, 184, 0.24);
  border-radius: 14px;
  padding: 10px 12px;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.add-search-box.is-focused {
  border-color: #38bdf8;
  box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.25);
}

.add-search-input {
  flex: 1;
  min-width: 0;
  background: transparent;
  border: none;
  outline: none;
  color: #f8fafc;
  caret-color: #38bdf8;
  font-size: 16px;
  font-weight: 500;
}

.add-search-input::placeholder {
  color: #64748b;
}

.add-search-clear-btn {
  width: 28px;
  height: 28px;
  border-radius: 9999px;
  border: none;
  background: rgba(71, 85, 105, 0.5);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.12s ease;
}

.add-search-clear-btn.is-visible {
  opacity: 1;
  pointer-events: auto;
}

.add-suggestions-wrap {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.add-suggestions-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.add-suggestion-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 10px;
  border-radius: 9999px;
  background: rgba(30, 41, 59, 0.85);
  border: 1px solid rgba(148, 163, 184, 0.22);
  color: #e2e8f0;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}

.add-suggestion-pill.is-already-open {
  border-color: rgba(56, 189, 248, 0.45);
}

.add-suggestion-open {
  font-size: 11px;
  font-weight: 700;
  color: #38bdf8;
}

@media (max-width: 380px) {
  .streamlined-icon-tile {
    width: 44px;
    height: 44px;
  }
  .streamlined-item-name {
    font-size: 16px;
  }
  .compact-header-stepper .stepper-btn {
    width: 30px;
    height: 30px;
  }
}

/* Style C: 3-Column Search Result Tiles */
.add-suggestions-wrap--list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: none;
}

.search-results-stack {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.search-results-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.search-result-tile {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-height: 98px;
  padding: 10px 6px 8px;
  border-radius: 14px;
  background: linear-gradient(180deg, color-mix(in srgb, var(--cat-color, #38bdf8) 10%, rgba(15, 23, 42, 0.92)) 0%, rgba(15, 23, 42, 0.88) 46%);
  border: 1px solid color-mix(in srgb, var(--cat-color, #38bdf8) 28%, rgba(148, 163, 184, 0.16));
  color: #f8fafc;
  text-align: center;
  cursor: pointer;
  overflow: hidden;
  touch-action: pan-y;
  transition: transform 0.12s ease, border-color 0.12s ease, background 0.12s ease;
}

.search-result-tile:active {
  transform: scale(0.97);
  background: color-mix(in srgb, var(--cat-color, #38bdf8) 18%, rgba(15, 23, 42, 0.94));
}

.search-result-tile.is-already-open {
  border-color: color-mix(in srgb, var(--cat-color, #38bdf8) 55%, rgba(56, 189, 248, 0.45));
}

.search-tile-accent {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 3px;
  background: var(--cat-color, #38bdf8);
  opacity: 0.9;
}

.search-tile-count {
  position: absolute;
  top: 6px;
  right: 6px;
  font-size: 11px;
  font-weight: 800;
  color: #38bdf8;
  background: rgba(15, 23, 42, 0.88);
  border: 1px solid rgba(56, 189, 248, 0.35);
  padding: 1px 6px;
  border-radius: 9999px;
  line-height: 1.3;
}

.search-tile-plus {
  position: absolute;
  top: 6px;
  right: 7px;
  font-size: 13px;
  font-weight: 700;
  color: rgba(148, 163, 184, 0.55);
  line-height: 1;
}

.search-tile-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  flex-shrink: 0;
}

.search-tile-name {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.2;
  color: #f8fafc;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  overflow-wrap: anywhere;
  max-width: 100%;
}

.search-result-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-height: 44px;
  padding: 6px 10px;
  background: rgba(15, 23, 42, 0.72);
  border: 1px solid rgba(148, 163, 184, 0.16);
  border-radius: 14px;
  color: #f8fafc;
  text-align: left;
  cursor: pointer;
  touch-action: pan-y;
  transition: background 0.12s ease;
}

.search-result-row:active {
  background: rgba(56, 189, 248, 0.12);
}

.search-result-row--custom {
  background: rgba(56, 189, 248, 0.1);
  border-color: rgba(56, 189, 248, 0.28);
}

.search-result-icon {
  width: 32px;
  height: 32px;
  border-radius: 9px;
  background: rgba(30, 41, 59, 0.9);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.search-result-icon--custom {
  background: rgba(56, 189, 248, 0.16);
  border: 1px solid rgba(56, 189, 248, 0.35);
}

.search-result-info {
  display: flex;
  flex-direction: column;
  min-width: 0;
  flex: 1;
  gap: 1px;
}

.search-result-name {
  font-size: 14px;
  font-weight: 600;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.search-result-cat {
  font-size: 12px;
  color: #94a3b8;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.search-result-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

.search-result-count {
  font-size: 12px;
  font-weight: 700;
  color: #38bdf8;
  background: rgba(56, 189, 248, 0.16);
  padding: 2px 8px;
  border-radius: 9999px;
}

.search-result-plus {
  width: 34px;
  height: 34px;
  border-radius: 9999px;
  background: rgba(56, 189, 248, 0.14);
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.instant-mini-editor {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.mini-editor-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 14px;
  background: rgba(30, 41, 59, 0.88);
  border: 1px solid rgba(56, 189, 248, 0.28);
}

.mini-editor-header-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 1;
}

.mini-editor-title-block {
  display: flex;
  flex-direction: column;
  min-width: 0;
  flex: 1;
  gap: 4px;
}

.mini-editor-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.mini-editor-kicker {
  font-size: 10px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #38bdf8;
  background: rgba(56, 189, 248, 0.16);
  padding: 2px 6px;
  border-radius: 6px;
  flex-shrink: 0;
}

.mini-editor-name {
  font-size: 15px;
  font-weight: 700;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.category-select-btn--compact {
  align-self: flex-start;
  min-height: 26px;
  padding: 3px 9px;
  font-size: 12px;
}

.just-added-icon {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: rgba(15, 23, 42, 0.85);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.just-added-meta {
  display: flex;
  flex-direction: column;
  min-width: 0;
  flex: 1;
}

.just-added-kicker {
  font-size: 10px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #38bdf8;
  line-height: 1.1;
}

.just-added-name {
  font-size: 14px;
  font-weight: 700;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.just-added-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.just-added-stepper {
  padding: 2px;
  gap: 4px;
}

.just-added-stepper .stepper-btn {
  width: 28px;
  height: 28px;
  min-width: 28px;
}

.just-added-stepper .stepper-value {
  min-width: 18px;
  font-size: 13px;
}

.just-added-details-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 6px 10px;
  border-radius: 9999px;
  border: 1px solid rgba(56, 189, 248, 0.35);
  background: rgba(56, 189, 248, 0.12);
  color: #e2e8f0;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.just-added-details-btn.is-open {
  background: rgba(56, 189, 248, 0.22);
}

.just-added-cat-row {
  margin-bottom: 10px;
}

.modal-footer-single-btn {
  padding: 4px 0 0;
  flex-shrink: 0;
}

.modal-footer-single-btn .ks-btn-pill-primary.full-width {
  height: 40px;
  min-height: 40px;
  padding: 0 16px;
  font-size: 14px;
  border-radius: 12px;
}
</style>
