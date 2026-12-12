<script setup>
import { ref, computed, watch, nextTick } from 'vue';
import { apiUrl } from '../config/api';
import { fetchWithTimeout, RECIPE_PARSE_TIMEOUT_MS } from '../utils/httpClient';
import { isOnline, applyBulkAddedItemsToLocalCache } from '../services/syncService';
import CategoryIcon from './CategoryIcon.vue';
import StoreLogo from './StoreLogo.vue';
import {
  parseRecipeClientSide,
  parseTextRecipe,
  formatGermanQuantity,
  scaleRecipeIngredients,
  extractRecipeUrlFromInput,
  isTikTokUrl,
  isYouTubeUrl
} from '../utils/clientRecipeParser';
import { countActiveItems } from '../utils/itemTransfer';
import {
  getUserMappingsSnapshot,
  learnArticleMapping,
  syncUserMappings
} from '../services/userMappingService';
import { useBottomSheetDrag } from '../utils/useBottomSheetDrag';
import { readClipboardTextWithFeedback } from '../utils/clipboardReader';
import { triggerLightHaptic } from '../utils/hapticsService';
import { useKeyboardViewport, scrollChildIntoContainer } from '../utils/viewportScroll';

const props = defineProps({
  isOpen: {
    type: Boolean,
    default: false
  },
  listId: {
    type: String,
    default: ''
  },
  initialUrl: {
    type: String,
    default: ''
  },
  shoppingLists: {
    type: Array,
    default: () => []
  }
});

const emit = defineEmits(['close', 'imported', 'list-created']);

// Mode: 'link' (default) or 'text'
const importMode = ref('link');

// State
const url = ref('');
const textInput = ref('');
const textTitleInput = ref('');
const isLoading = ref(false);
const isImporting = ref(false);
const errorMessage = ref('');
const errorCode = ref('');
const rawFallbackDescription = ref('');
const fallbackRecipeTitle = ref('');
const clipboardHint = ref('');
let clipboardHintTimer = null;
const recipeData = ref(null);
const currentServings = ref(4);
const inputRef = ref(null);
const textareaRef = ref(null);

const isTikTokInput = computed(() => isTikTokUrl(url.value));
const isYouTubeInput = computed(() => isYouTubeUrl(url.value));
const lastAttemptedSourceType = ref(null);
const isLoadingTikTok = computed(() => isLoading.value && importMode.value === 'link' && isTikTokInput.value);
const isLoadingYouTube = computed(() => isLoading.value && importMode.value === 'link' && !isTikTokInput.value && isYouTubeInput.value);
const isInfoFallbackError = computed(() =>
  ['no_ingredients_in_description', 'no_recipe_found'].includes(errorCode.value)
);

// Sheet Dragging Logic
const {
  sheetRef,
  sheetStyle,
  onTouchStart,
  onTouchMove,
  onTouchEnd
} = useBottomSheetDrag(() => emit('close'), 100);

import { DEFAULT_CATEGORY_ORDER } from '../utils/categories';

// Predefined Categories for manual adjustments
const predefinedCategories = DEFAULT_CATEGORY_ORDER;

// Error Categorization & Actions
const canSwitchToText = computed(() => {
  return [
    'blocked_or_auth',
    'blocked_or_unavailable',
    'no_recipe_found',
    'no_ingredients_in_description',
    'timeout_or_network',
    'invalid_url'
  ].includes(errorCode.value) ||
    (importMode.value === 'link' && !!errorMessage.value);
});

const canRetry = computed(() => {
  return ['timeout_or_network', 'blocked_or_unavailable'].includes(errorCode.value) && importMode.value === 'link';
});

const switchToTextMode = (prefillRawDescription = false) => {
  const shouldPrefill = prefillRawDescription === true && Boolean(rawFallbackDescription.value);
  const rawDesc = rawFallbackDescription.value;
  const fallbackTitle = fallbackRecipeTitle.value;
  importMode.value = 'text';
  errorMessage.value = '';
  errorCode.value = '';
  if (shouldPrefill) {
    textInput.value = rawDesc;
    if (fallbackTitle && !textTitleInput.value.trim()) {
      textTitleInput.value = fallbackTitle;
    }
  }
  nextTick(() => {
    if (textareaRef.value) textareaRef.value.focus();
  });
};

const normalizeError = (err) => {
  const msg = err?.message || String(err || '');
  const code = err?.code || '';
  const sourceType =
    err?.source_type ||
    lastAttemptedSourceType.value ||
    (isTikTokUrl(url.value) ? 'tiktok' : isYouTubeUrl(url.value) ? 'youtube' : 'web');
  const isYt = sourceType === 'youtube';

  if (code === 'no_ingredients_in_description') {
    return {
      code: 'no_ingredients_in_description',
      message: isYt
        ? 'In dieser YouTube-Beschreibung wurden keine Zutaten gefunden. Steht das Rezept im Video oder in den Kommentaren?'
        : 'In dieser TikTok-Beschreibung wurden keine Zutaten gefunden. Steht das Rezept im Video oder in den Kommentaren?'
    };
  }

  if (code === 'blocked_or_unavailable') {
    return {
      code: 'blocked_or_unavailable',
      message:
        msg ||
        (isYt
          ? 'Dieses YouTube-Video ist privat, nicht verfügbar oder blockiert den Abruf. Du kannst die Zutaten einfach manuell als Text einfügen.'
          : 'Dieses TikTok-Video ist privat, nicht verfügbar oder blockiert den Abruf. Du kannst die Zutaten einfach manuell als Text einfügen.')
    };
  }

  if (code === 'invalid_url') {
    return {
      code: 'invalid_url',
      message: msg || 'Dieser Link konnte nicht als gültige Rezept-, TikTok- oder YouTube-URL erkannt werden.'
    };
  }

  // Intercept AbortError / timeout / CORS / Failed to fetch
  if (err?.isTimeout || code === 'TIMEOUT' || err?.name === 'AbortError' || /aborted|failed to fetch|networkerror|load failed|network request failed/i.test(msg)) {
    return {
      code: 'timeout_or_network',
      message: 'Die Rezeptseite antwortet gerade nicht oder die Verbindung wurde unterbrochen. Bitte versuche es erneut oder nutze „Text manuell einfügen“.'
    };
  }

  if (code === 'not_found' || /nicht gefunden|404/i.test(msg)) {
    return {
      code: 'not_found',
      message: 'Dieser Rezept-Link wurde leider nicht gefunden. Bitte prüfe die Adresse.'
    };
  }

  if (code === 'blocked_or_auth' || /blockiert|bot|captcha|403|401|429/i.test(msg)) {
    return {
      code: 'blocked_or_auth',
      message: 'Diese Seite blockiert den automatischen Abruf. Kopiere die Zutatenliste einfach direkt in den Text-Import.'
    };
  }

  if (code === 'no_recipe_found' || /keine zutaten|kein rezept/i.test(msg)) {
    return {
      code: 'no_recipe_found',
      message: 'Auf dieser Seite wurden keine Zutaten erkannt. Du kannst sie einfach über den Text-Import einfügen.'
    };
  }

  if (code === 'timeout_or_network' || /timeout|zeitüberschreitung|unterbrochen|verbindung/i.test(msg)) {
    return {
      code: 'timeout_or_network',
      message: 'Die Rezeptseite antwortet gerade nicht oder die Verbindung wurde unterbrochen. Bitte versuche es erneut oder nutze „Text manuell einfügen“.'
    };
  }

  return {
    code: code || 'error',
    message: msg || 'Rezept konnte nicht geladen werden. Bitte nutze „Text manuell einfügen“.'
  };
};

// Inline Ingredient Editing State + Pending Learned Corrections
const editingIndex = ref(null);
const pendingRecipeOverrides = ref({});
const editForm = ref({
  name: '',
  display_amount: '',
  category: 'Sonstiges & Saison'
});

const startEditItem = (idx) => {
  if (editingIndex.value === idx) {
    editingIndex.value = null;
    return;
  }
  const it = recipeData.value?.ingredients?.[idx];
  if (!it) return;
  editingIndex.value = idx;
  editForm.value = {
    name: it.name,
    display_amount: it.display_quantity || it.display_amount || (it.quantity ? `${it.quantity} ${it.unit || 'Stk'}` : ''),
    category: it.category || 'Sonstiges & Saison'
  };
  nextTick(() => {
    const editEl = document.querySelector('.ingredient-edit-card');
    if (editEl) {
      scrollChildIntoContainer(editEl, '.ingredients-list');
    }
  });
};

const cancelEditItem = () => {
  editingIndex.value = null;
};

const saveEditItem = (idx) => {
  const it = recipeData.value?.ingredients?.[idx];
  if (!it) return;
  const prevName = it.name;
  const prevCat = it.category || 'Sonstiges & Saison';
  const newName = editForm.value.name.trim();
  if (newName) {
    it.name = newName;
  }
  it.category = editForm.value.category || 'Sonstiges & Saison';
  const newAmount = editForm.value.display_amount.trim();
  it.display_amount = newAmount;
  it.display_quantity = newAmount;
  if (newAmount) {
    it.tags = [newAmount];
  }
  it.selected = true;

  // Record pending correction so it is learned when user confirms import (not on cancel)
  if (it.name !== prevName || it.category !== prevCat) {
    pendingRecipeOverrides.value[idx] = {
      originalKeyName: it.original_name || prevName,
      name: it.name,
      category: it.category,
      icon: it.icon || null,
      taxonomyId: it.taxonomy_id || null
    };
  }

  editingIndex.value = null;
};

// Target list selection & quick creation
const selectedListId = ref(props.listId || '');
const availableLists = ref([]);
const isCreatingListLoading = ref(false);

const loadAvailableLists = async () => {
  if (props.shoppingLists && props.shoppingLists.length > 0) {
    availableLists.value = [...props.shoppingLists];
  } else {
    try {
      const token = localStorage.getItem('token');
      if (!token) return;
      const response = await fetch(apiUrl('/api/lists'), {
        headers: { 'Authorization': `Bearer ${token}` }
      });
      if (response.ok) {
        availableLists.value = await response.json();
      }
    } catch (err) {
      console.error('Fehler beim Laden der Listen:', err);
    }
  }

  if (props.listId) {
    selectedListId.value = props.listId;
  } else {
    selectedListId.value = '';
  }
};

// Reset state
const resetState = () => {
  url.value = props.initialUrl || '';
  textInput.value = '';
  textTitleInput.value = '';
  importMode.value = 'link';
  isLoading.value = false;
  isImporting.value = false;
  errorMessage.value = '';
  errorCode.value = '';
  rawFallbackDescription.value = '';
  fallbackRecipeTitle.value = '';
  recipeData.value = null;
  currentServings.value = 4;
  selectedListId.value = props.listId || '';
  editingIndex.value = null;
  pendingRecipeOverrides.value = {};
  isCreatingListLoading.value = false;
};

watch(() => props.isOpen, async (newVal) => {
  if (newVal) {
    syncUserMappings();
    await loadAvailableLists();
    if (props.initialUrl) {
      url.value = props.initialUrl;
      importMode.value = 'link';
      if (isOnline.value) {
        fetchRecipe();
      } else {
        errorMessage.value = 'Du bist offline. Rezepte können erst wieder geladen werden, wenn du wieder verbunden bist.';
        errorCode.value = 'offline';
      }
    } else {
      nextTick(() => {
        if (inputRef.value) inputRef.value.focus();
      });
    }
  } else {
    resetState();
  }
});

watch(() => props.shoppingLists, (newVal) => {
  if (newVal && newVal.length > 0) {
    availableLists.value = [...newVal];
  }
}, { deep: true });

const showClipboardFeedback = (msg) => {
  if (clipboardHintTimer) clearTimeout(clipboardHintTimer);
  clipboardHint.value = msg;
  clipboardHintTimer = setTimeout(() => {
    clipboardHint.value = '';
  }, 4500);
};

// Clipboard helpers
const pasteFromClipboard = async () => {
  clipboardHint.value = '';
  const res = await readClipboardTextWithFeedback();
  if (res.ok && res.text) {
    triggerLightHaptic();
    url.value = res.text;
    errorMessage.value = '';
    errorCode.value = '';
    return;
  }
  showClipboardFeedback(res.message);
  nextTick(() => {
    inputRef.value?.focus({ preventScroll: true });
  });
};

const pasteTextFromClipboard = async () => {
  clipboardHint.value = '';
  const res = await readClipboardTextWithFeedback();
  if (res.ok && res.text) {
    triggerLightHaptic();
    textInput.value = res.text;
    errorMessage.value = '';
    errorCode.value = '';
    return;
  }
  showClipboardFeedback(res.message);
  nextTick(() => {
    textareaRef.value?.focus({ preventScroll: true });
  });
};

// Fetch & parse recipe via Link
const fetchRecipe = async () => {
  if (!isOnline.value) {
    errorMessage.value = 'Du bist offline. Rezepte können erst wieder geladen werden, wenn du wieder verbunden bist.';
    errorCode.value = 'offline';
    return;
  }
  const targetUrl = url.value.trim();
  if (!targetUrl) {
    errorMessage.value = 'Bitte gib eine Rezept-URL ein.';
    errorCode.value = 'validation';
    return;
  }

  isLoading.value = true;
  errorMessage.value = '';
  errorCode.value = '';
  rawFallbackDescription.value = '';
  fallbackRecipeTitle.value = '';
  recipeData.value = null;

  const requestUrl = extractRecipeUrlFromInput(targetUrl) || targetUrl;
  lastAttemptedSourceType.value = isTikTokUrl(requestUrl)
    ? 'tiktok'
    : isYouTubeUrl(requestUrl)
      ? 'youtube'
      : 'web';

  try {
    const token = localStorage.getItem('token');
    let data = null;

    try {
      const response = await fetchWithTimeout(
        apiUrl('/api/recipes/parse'),
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'Authorization': `Bearer ${token}`
          },
          body: JSON.stringify({ url: requestUrl })
        },
        RECIPE_PARSE_TIMEOUT_MS
      );

      if (response.ok) {
        const parsed = await response.json();
        if (parsed && Array.isArray(parsed.ingredients)) {
          data = parsed;
        }
      } else {
        const errJson = await response.json().catch(() => ({}));
        const errDetail = errJson.detail;
        if (errDetail && typeof errDetail === 'object') {
          const err = new Error(errDetail.message || 'Rezept konnte nicht geladen werden.');
          err.code = errDetail.failure_reason || errDetail.code;
          if (errDetail.source_type) {
            err.source_type = errDetail.source_type;
            lastAttemptedSourceType.value = errDetail.source_type;
          }
          throw err;
        }
        throw new Error(typeof errDetail === 'string' ? errDetail : 'Rezept konnte nicht geladen werden.');
      }
    } catch (netErr) {
      if (netErr?.isTimeout || netErr?.code || netErr?.name === 'AbortError') throw netErr;
      // If server unreachable, try client parser with user mappings layer (skip unreachable CORS for TikTok/YouTube)
      data = await parseRecipeClientSide(requestUrl, getUserMappingsSnapshot());
    }

    if (data?.source_type === 'tiktok' || data?.source === 'tiktok') {
      lastAttemptedSourceType.value = 'tiktok';
    } else if (data?.source_type === 'youtube' || data?.source === 'youtube') {
      lastAttemptedSourceType.value = 'youtube';
    }

    if (data?.raw_description) {
      rawFallbackDescription.value = data.raw_description;
      if (['tiktok', 'youtube'].includes(data.source_type) || ['tiktok', 'youtube'].includes(data.source)) {
        fallbackRecipeTitle.value = data.title || '';
      }
    }

    if (data?.failure_reason === 'no_ingredients_in_description' || data?.status === 'no_ingredients_in_description') {
      const isYt = lastAttemptedSourceType.value === 'youtube' || isYouTubeUrl(requestUrl);
      const err = new Error(
        isYt
          ? 'In dieser YouTube-Beschreibung wurden keine Zutaten gefunden. Steht das Rezept im Video oder in den Kommentaren?'
          : 'In dieser TikTok-Beschreibung wurden keine Zutaten gefunden. Steht das Rezept im Video oder in den Kommentaren?'
      );
      err.code = 'no_ingredients_in_description';
      err.source_type = isYt ? 'youtube' : 'tiktok';
      throw err;
    }

    if (!data || !data.ingredients || data.ingredients.length === 0) {
      const isTt = data?.source_type === 'tiktok' || data?.source === 'tiktok' || isTikTokUrl(requestUrl);
      const isYt = !isTt && (data?.source_type === 'youtube' || data?.source === 'youtube' || isYouTubeUrl(requestUrl));
      const err = new Error(
        isYt
          ? 'In dieser YouTube-Beschreibung wurden keine Zutaten gefunden. Steht das Rezept im Video oder in den Kommentaren?'
          : isTt
            ? 'In dieser TikTok-Beschreibung wurden keine Zutaten gefunden. Steht das Rezept im Video oder in den Kommentaren?'
            : 'Auf dieser Seite wurden keine Zutaten erkannt. Du kannst sie einfach über den Text-Import einfügen.'
      );
      err.code = (isTt || isYt) ? 'no_ingredients_in_description' : 'no_recipe_found';
      if (isYt) err.source_type = 'youtube';
      else if (isTt) err.source_type = 'tiktok';
      throw err;
    }

    recipeData.value = data;
    currentServings.value = data.servings || 4;
  } catch (err) {
    const norm = normalizeError(err);
    errorMessage.value = norm.message;
    errorCode.value = norm.code;
  } finally {
    isLoading.value = false;
  }
};

// Parse recipe via Text mode (Works online & offline!)
const handleTextParse = async () => {
  const content = textInput.value.trim();
  if (!content) {
    errorMessage.value = 'Bitte gib mindestens eine Zutat ein.';
    errorCode.value = 'validation';
    return;
  }

  isLoading.value = true;
  errorMessage.value = '';
  errorCode.value = '';
  recipeData.value = null;

  try {
    // If offline, always use local clientRecipeParser with Layer 1 user mappings
    if (!isOnline.value) {
      const data = parseTextRecipe(content, textTitleInput.value, getUserMappingsSnapshot());
      recipeData.value = data;
      currentServings.value = data.servings || 4;
      return;
    }

    let data = null;
    try {
      const token = localStorage.getItem('token');
      const response = await fetch(apiUrl('/api/recipes/parse-text'), {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`
        },
        body: JSON.stringify({
          text: content,
          title: textTitleInput.value.trim() || undefined
        })
      });

      if (response.ok) {
        const parsed = await response.json();
        if (parsed && Array.isArray(parsed.ingredients)) {
          data = parsed;
        }
      }
    } catch (e) {
      // Backend unavailable -> fallback to client-side
    }

    if (!data) {
      data = parseTextRecipe(content, textTitleInput.value, getUserMappingsSnapshot());
    }

    recipeData.value = data;
    currentServings.value = data.servings || 4;
  } catch (err) {
    const norm = normalizeError(err);
    errorMessage.value = norm.message;
    errorCode.value = norm.code;
  } finally {
    isLoading.value = false;
  }
};

// Portions scaling with clean German number formatting
const baseServings = computed(() => recipeData.value?.servings || 4);

const updateServings = (delta) => {
  const next = currentServings.value + delta;
  if (next < 1) return;
  currentServings.value = next;

  if (recipeData.value && recipeData.value.ingredients) {
    scaleRecipeIngredients(recipeData.value.ingredients, baseServings.value, currentServings.value);
  }
};

// Select all / deselect all
const selectAll = () => {
  if (!recipeData.value) return;
  recipeData.value.ingredients.forEach(i => i.selected = true);
};

const deselectAll = () => {
  if (!recipeData.value) return;
  recipeData.value.ingredients.forEach(i => i.selected = false);
};

// Selected count
const selectedCount = computed(() => {
  if (!recipeData.value?.ingredients) return 0;
  return recipeData.value.ingredients.filter(i => i.selected).length;
});

// Toggle staples (Gewürze & Vorrat; keep explicit Alternative entries unselected unless manually checked)
const areStaplesSelected = computed(() => {
  if (!recipeData.value?.ingredients) return false;
  const staples = recipeData.value.ingredients.filter(
    i => (i.is_pantry_staple || i.is_staple) && !i.is_alternative
  );
  if (staples.length === 0) return false;
  return staples.some(i => i.selected);
});

const toggleStaples = () => {
  if (!recipeData.value?.ingredients) return;
  const shouldSelect = !areStaplesSelected.value;
  recipeData.value.ingredients.forEach(i => {
    if ((i.is_pantry_staple || i.is_staple) && !i.is_alternative) {
      i.selected = shouldSelect;
    }
  });
};

// Target list selection & quick creation
const getSelectedListName = computed(() => {
  if (!selectedListId.value) return '';
  const found = availableLists.value.find(l => l.id === selectedListId.value);
  return found ? found.name : '';
});

const createQuickListFromRecipe = async () => {
  if (!recipeData.value) return;
  const listName = `${recipeData.value.title || 'Rezept'} Liste`.trim();

  isCreatingListLoading.value = true;
  errorMessage.value = '';
  errorCode.value = '';

  try {
    const token = localStorage.getItem('token');
    const response = await fetch(apiUrl('/api/lists'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`
      },
      body: JSON.stringify({
        name: listName,
        icon: 'mdi-cart',
        icon_name: 'mdi-cart'
      })
    });

    if (!response.ok) {
      const errData = await response.json().catch(() => ({}));
      throw new Error(errData.detail || 'Fehler beim Erstellen der Liste');
    }

    const created = await response.json();
    availableLists.value.push(created);
    selectedListId.value = created.id;
    emit('list-created', created);
  } catch (err) {
    const norm = normalizeError(err);
    errorMessage.value = norm.message;
    errorCode.value = norm.code;
  } finally {
    isCreatingListLoading.value = false;
  }
};

// Import into Kaufpilot list
const importSelectedItems = async () => {
  const targetId = selectedListId.value;
  if (!recipeData.value || selectedCount.value === 0 || !targetId || targetId === '__NEW__') return;

  const itemsToCreate = recipeData.value.ingredients
    .filter(i => i.selected)
    .map(i => {
      let tagsVal = null;
      if (i.tags && Array.isArray(i.tags) && i.tags.length > 0) {
        tagsVal = JSON.stringify(i.tags);
      } else if (typeof i.tags === 'string' && i.tags.trim()) {
        tagsVal = i.tags;
      }

      // Build note
      let noteVal = null;
      if (i.original_lines && i.original_lines.length > 1) {
        noteVal = `Rezept: ${i.original_lines.join(', ')}`;
      } else if (i.original_name && i.original_name !== i.name) {
        noteVal = `Rezept: ${i.original_name}`;
      } else if (i.raw && i.raw !== i.name) {
        noteVal = `Rezept: ${i.raw}`;
      }

      return {
        name: i.name.trim(),
        category: i.category || 'Sonstiges & Saison',
        quantity: parseFloat(i.package_count_quantity ?? i.quantity) || 1.0,
        unit: i.unit || 'Stk',
        tags: tagsVal,
        note: noteVal,
        taxonomy_id: i.taxonomy_id || null
      };
    });

  // Persist any ingredient corrections edited during recipe preview
  const overridesList = Object.values(pendingRecipeOverrides.value || {});
  if (overridesList.length > 0) {
    await Promise.allSettled(
      overridesList.map(ov => learnArticleMapping({
        name: ov.name,
        category: ov.category,
        icon: ov.icon,
        taxonomyId: ov.taxonomyId || ov.originalKeyName
      }))
    );
  }

  isImporting.value = true;
  errorMessage.value = '';
  errorCode.value = '';

  let successCount = 0;

  try {
    const token = localStorage.getItem('token');
    let bulkSuccess = false;

    try {
      const response = await fetch(apiUrl(`/api/lists/${targetId}/items/bulk`), {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`
        },
        body: JSON.stringify({
          recipe_title: recipeData.value.title,
          items: itemsToCreate
        })
      });

      if (response.ok) {
        bulkSuccess = true;
        successCount = itemsToCreate.length;
        const createdPayload = await response.json().catch(() => null);
        await applyBulkAddedItemsToLocalCache(targetId, Array.isArray(createdPayload) ? createdPayload : itemsToCreate);
      }
    } catch (e) {
      bulkSuccess = false;
    }

    if (!bulkSuccess) {
      const results = await Promise.allSettled(
        itemsToCreate.map(item =>
          fetch(apiUrl(`/api/lists/${targetId}/items`), {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              'Authorization': `Bearer ${token}`
            },
            body: JSON.stringify(item)
          }).then(async res => {
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            return await res.json().catch(() => item);
          })
        )
      );
      const fulfilledItems = results.filter(r => r.status === 'fulfilled').map(r => r.value);
      successCount = fulfilledItems.length;
      if (fulfilledItems.length > 0) {
        await applyBulkAddedItemsToLocalCache(targetId, fulfilledItems);
      }
    }

    if (successCount > 0) {
      emit('imported', {
        count: successCount,
        title: recipeData.value.title,
        listId: targetId
      });
      emit('close');
    } else {
      throw new Error('Artikel konnten nicht gespeichert werden. Bitte Verbindung prüfen.');
    }
  } catch (err) {
    const norm = normalizeError(err);
    errorMessage.value = norm.message;
    errorCode.value = norm.code;
  } finally {
    isImporting.value = false;
  }
};

const {
  keyboardBottomInset: recipeKeyboardInset,
  visibleViewportHeight: recipeVisibleViewportHeight,
  isKeyboardOpen: isRecipeKeyboardOpen
} = useKeyboardViewport();

const recipeBackdropStyle = computed(() => {
  if (!isRecipeKeyboardOpen.value || recipeKeyboardInset.value <= 0) return null;
  return { paddingBottom: `${recipeKeyboardInset.value}px` };
});

const combinedRecipeSheetStyle = computed(() => {
  const s = sheetStyle.value ? { ...sheetStyle.value } : {};
  if (isRecipeKeyboardOpen.value && recipeVisibleViewportHeight.value > 0) {
    s.maxHeight = `${Math.max(240, recipeVisibleViewportHeight.value - 16)}px`;
    if (recipeData.value) {
      s.height = s.maxHeight;
    }
    s.paddingBottom = '14px';
  }
  return s;
});

const getHostname = (link) => {
  if (!link) return 'Rezept';
  try {
    const parsed = new URL(link);
    return parsed.hostname.replace('www.', '');
  } catch {
    return 'Rezept';
  }
};
</script>

<template>
  <div v-if="isOpen" class="recipe-modal-backdrop" :style="recipeBackdropStyle" @click="emit('close')">
    <div class="recipe-modal-sheet" :class="{ 'is-compact': !recipeData }" :style="combinedRecipeSheetStyle" ref="sheetRef" @click.stop>
      <div class="ks-sheet-drag-header" @touchstart="onTouchStart" @touchmove="onTouchMove" @touchend="onTouchEnd" style="touch-action: none; cursor: grab; padding-bottom: 4px;">
        <div class="sheet-handle"></div>

        <!-- HEADER -->
        <div class="modal-header">
          <div class="header-left">
            <div class="header-icon-box">
              <svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor">
                <path d="M12 3a5.5 5.5 0 0 0-4.7 2.65A4.5 4.5 0 0 0 3 10c0 2.16 1.5 3.96 3.5 4.38V18a2 2 0 0 0 2 2h7a2 2 0 0 0 2-2v-3.62c2-.42 3.5-2.22 3.5-4.38a4.5 4.5 0 0 0-4.3-4.35A5.5 5.5 0 0 0 12 3zm0 2c1.9 0 3.5 1.28 4 3a1 1 0 0 0 .9.73 2.5 2.5 0 0 1 2.1 2.27c0 1.38-1.12 2.5-2.5 2.5a1 1 0 0 0-1 1v4.5a.5.5 0 0 1-.5.5h-6a.5.5 0 0 1-.5-.5V14.5a1 1 0 0 0-1-1C6.12 13.5 5 12.38 5 11a2.5 2.5 0 0 1 2.1-2.27 1 1 0 0 0 .9-.73 3.5 3.5 0 0 1 4-3zM8.5 20v1a1 1 0 0 0 1 1h5a1 1 0 0 0 1-1v-1h-7z"/>
              </svg>
            </div>
            <div>
              <h2 class="modal-title">Rezept importieren</h2>
              <p class="modal-subtitle">Chefkoch, TikTok, YouTube &amp; weitere Rezepte</p>
            </div>
          </div>
          <button class="close-btn" @click="emit('close')" aria-label="Schließen">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>
          </button>
        </div>
      </div>

      <!-- ERROR / FALLBACK BANNER WITH ACTION BUTTONS -->
      <div v-if="errorMessage" :class="['error-banner', { 'is-info-fallback': isInfoFallbackError }]">
        <div class="error-main-row">
          <svg v-if="isInfoFallbackError" viewBox="0 0 24 24" width="18" height="18" fill="currentColor" class="error-icon"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-6h2v6zm0-8h-2V7h2v2z"/></svg>
          <svg v-else viewBox="0 0 24 24" width="18" height="18" fill="currentColor" class="error-icon"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"/></svg>
          <span class="error-text">{{ errorMessage }}</span>
        </div>
        <div v-if="canSwitchToText || canRetry" class="error-actions-row">
          <button v-if="canRetry" type="button" class="error-pill-btn secondary" @click="fetchRecipe">
            Erneut versuchen
          </button>
          <button
            v-if="rawFallbackDescription && canSwitchToText"
            type="button"
            class="error-pill-btn secondary"
            @click="switchToTextMode(true)"
          >
            Beschreibung bearbeiten
          </button>
          <button v-if="canSwitchToText" type="button" class="error-pill-btn primary" @click="switchToTextMode(false)">
            Text manuell einfügen
          </button>
        </div>
      </div>

      <!-- PHASE 1: INPUT MODE (LINK | TEXT) -->
      <div v-if="!recipeData" class="input-phase-container">
        <!-- MODE TABS SWITCHER -->
        <div class="import-mode-tabs">
          <button
            type="button"
            class="mode-tab-btn"
            :class="{ 'active': importMode === 'link' }"
            @click="importMode = 'link'; errorMessage = ''; clipboardHint = '';"
          >
            <svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor">
              <path d="M3.9 12c0-1.71 1.39-3.1 3.1-3.1h4V7H7c-2.76 0-5 2.24-5 5s2.24 5 5 5h4v-1.9H7c-1.71 0-3.1-1.39-3.1-3.1zM8 13h8v-2H8v2zm9-6h-4v1.9h4c1.71 0 3.1 1.39 3.1 3.1s-1.39 3.1-3.1 3.1h-4V17h4c2.76 0 5-2.24 5-5s-2.24-5-5-5z"/>
            </svg>
            <span>Link</span>
          </button>
          <button
            type="button"
            class="mode-tab-btn"
            :class="{ 'active': importMode === 'text' }"
            @click="importMode = 'text'; errorMessage = ''; clipboardHint = '';"
          >
            <svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor">
              <path d="M14 2H6c-1.1 0-1.99.9-1.99 2L4 20c0 1.1.89 2 1.99 2H18c1.1 0 2-.9 2-2V8l-6-6zm2 16H8v-2h8v2zm0-4H8v-2h8v2zm-3-5V3.5L18.5 9H13z"/>
            </svg>
            <span>Text</span>
          </button>
        </div>

        <!-- LINK TAB -->
        <div v-if="importMode === 'link'" class="url-input-section">
          <!-- OFFLINE NOTICE FOR LINK -->
          <div v-if="!isOnline" class="ks-offline-notice">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"/></svg>
            <span>Du bist offline. Weblinks können erst wieder geladen werden, wenn du online bist. Nutze einfach den <strong>Text-Import</strong>!</span>
          </div>

          <div class="input-wrapper">
            <input
              ref="inputRef"
              type="text"
              inputmode="url"
              v-model="url"
              class="url-input"
              placeholder="Link einfügen (Chefkoch, TikTok, YouTube)…"
              :disabled="isLoading || !isOnline"
              @keyup.enter="fetchRecipe"
            />
            <button v-if="!url" type="button" class="paste-btn" @click="pasteFromClipboard" title="Aus Zwischenablage einfügen" :disabled="!isOnline">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M19 2h-4.18C14.4.84 13.3 0 12 0c-1.3 0-2.4.84-2.82 2H5c-1.1 0-2 .9-2 2v16c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm-7 0c.55 0 1 .45 1 1s-.45 1-1 1-1-.45-1-1 .45-1 1-1zm7 18H5V4h2v3h10V4h2v16z"/></svg>
              Einfügen
            </button>
            <button v-else type="button" class="clear-btn" @click="url = ''" title="Löschen">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>
            </button>
          </div>

          <p v-if="clipboardHint && importMode === 'link'" class="clipboard-hint-msg">{{ clipboardHint }}</p>

          <button class="ks-btn-pill-primary full-width" :disabled="isLoading || !url.trim() || !isOnline" @click="fetchRecipe" style="width: 100%;">
            <template v-if="isLoading">
              <span class="spinner"></span>
              <span>{{ isLoadingYouTube ? 'YouTube-Beschreibung wird ausgelesen...' : (isLoadingTikTok ? 'TikTok-Beschreibung wird ausgelesen...' : 'Rezept wird geladen...') }}</span>
            </template>
            <span v-else>Rezept laden</span>
          </button>

          <div class="hint-box">
            <div class="hint-title">
              <svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor" aria-hidden="true">
                <path d="M9 21c0 .55.45 1 1 1h4c.55 0 1-.45 1-1v-1H9v1zm3-19C8.14 2 5 5.14 5 9c0 2.38 1.19 4.47 3 5.74V17c0 .55.45 1 1 1h6c.55 0 1-.45 1-1v-2.26c1.81-1.27 3-3.36 3-5.74 0-3.86-3.14-7-7-7z"/>
              </svg>
              <span>Tipp für Rezeptseiten, TikTok &amp; YouTube</span>
            </div>
            <p class="hint-text">
              Unterstützt Kochwebseiten (Chefkoch, Allrecipes u. a.) sowie TikTok- und YouTube-Beiträge (Videos &amp; Shorts) mit Zutaten in der Beschreibung – auch direkt über <strong>„Teilen → Kaufpilot“</strong>.
            </p>
          </div>
        </div>

        <!-- TEXT TAB (WORKS ONLINE & OFFLINE) -->
        <div v-else class="text-input-section">
          <input
            type="text"
            v-model="textTitleInput"
            class="text-title-input"
            placeholder="Rezepttitel (optional, z. B. Erdbeer-Marmelade)"
            :disabled="isLoading"
          />

          <div class="textarea-wrapper">
            <textarea
              ref="textareaRef"
              v-model="textInput"
              rows="6"
              class="text-recipe-input"
              placeholder="Zutatenliste einfügen (eine Zutat pro Zeile, z. B.&#10;500 g Erdbeeren&#10;250 g Gelierzucker 2:1&#10;1 EL Zitronensaft)..."
              :disabled="isLoading"
            ></textarea>

            <button v-if="!textInput" type="button" class="paste-btn-textarea" @click="pasteTextFromClipboard" title="Aus Zwischenablage einfügen">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M19 2h-4.18C14.4.84 13.3 0 12 0c-1.3 0-2.4.84-2.82 2H5c-1.1 0-2 .9-2 2v16c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm-7 0c.55 0 1 .45 1 1s-.45 1-1 1-1-.45-1-1 .45-1 1-1zm7 18H5V4h2v3h10V4h2v16z"/></svg>
              Einfügen
            </button>
            <button v-else type="button" class="clear-btn-textarea" @click="textInput = ''" title="Löschen">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>
            </button>
          </div>

          <p v-if="clipboardHint && importMode === 'text'" class="clipboard-hint-msg">{{ clipboardHint }}</p>

          <button class="ks-btn-pill-primary full-width" :disabled="isLoading || !textInput.trim()" @click="handleTextParse" style="width: 100%;">
            <span v-if="isLoading" class="spinner"></span>
            <span v-else>Zutaten übernehmen</span>
          </button>
        </div>
      </div>

      <!-- PHASE 2: RECIPE PREVIEW & INGREDIENT LIST -->
      <div v-else class="recipe-review-section">
        <div class="recipe-modal-scroll-body">
          <!-- RECIPE HEADER CARD -->
          <div class="recipe-card">
            <img v-if="recipeData.image" :src="recipeData.image" :alt="recipeData.title" class="recipe-thumb" />
            <div v-else class="recipe-thumb-placeholder">
              <svg viewBox="0 0 24 24" width="32" height="32" fill="currentColor"><path d="M18.06 22.99h1.66c.84 0 1.53-.64 1.63-1.48l1.3-11.23a1.503 1.503 0 0 0-1.49-1.67h-3.1v-2c0-3.31-2.69-6-6-6s-6 2.69-6 6v2H3c-.88 0-1.58.74-1.49 1.67l1.3 11.23c.1.84.79 1.48 1.63 1.48h13.62zM8 6.61c0-2.21 1.79-4 4-4s4 1.79 4 4v2H8v-2z"/></svg>
            </div>
            <div class="recipe-meta">
              <span class="source-badge">{{ recipeData.url ? getHostname(recipeData.url) : 'Text-Import' }}</span>
              <h3 class="recipe-name" :title="recipeData.title">{{ recipeData.title }}</h3>
              
              <!-- PORTIONEN SKALIERER -->
              <div class="servings-stepper">
                <span class="servings-label">Portionen:</span>
                <div class="stepper-controls">
                  <button
                    type="button"
                    class="step-btn"
                    @click="updateServings(-1)"
                    :disabled="currentServings <= 1"
                    aria-label="Portionen verringern"
                  >−</button>
                  <span class="step-value" aria-live="polite">{{ currentServings }}</span>
                  <button
                    type="button"
                    class="step-btn"
                    @click="updateServings(1)"
                    aria-label="Portionen erhöhen"
                  >+</button>
                </div>
              </div>
            </div>
          </div>

          <!-- SELECTION BAR -->
          <div class="selection-bar">
            <button
              type="button"
              class="staple-toggle-btn"
              :class="{ 'staples-active': areStaplesSelected }"
              @click="toggleStaples"
              title="Gewürze & Vorratsartikel ein- oder abwählen"
            >
              <svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor" class="toggle-icon" aria-hidden="true">
                <path d="M12 2c-1.1 0-2 .9-2 2h4c0-1.1-.9-2-2-2zm-4 4v2h8V6H8zm-1 4l-1 9a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2l-1-9H7zm5 2.5a1 1 0 1 1 0 2 1 1 0 0 1 0-2zm-2 3a1 1 0 1 1 0 2 1 1 0 0 1 0-2zm4 0a1 1 0 1 1 0 2 1 1 0 0 1 0-2z"/>
              </svg>
              <span>Gewürze & Vorrat {{ areStaplesSelected ? 'abwählen' : 'auswählen' }}</span>
            </button>
            <div class="selection-actions">
              <button type="button" class="text-link" @click="selectAll">Alle</button>
              <span class="divider">|</span>
              <button type="button" class="text-link" @click="deselectAll">Keine</button>
            </div>
          </div>

          <!-- INGREDIENTS LIST -->
          <div class="ingredients-list">
            <template v-for="(item, idx) in recipeData.ingredients" :key="item.id || idx">
              <!-- INLINE EDIT MODE FOR THIS ITEM -->
              <div v-if="editingIndex === idx" class="ingredient-edit-card" @click.stop>
                <div class="edit-card-header">
                  <span class="edit-card-title">Zutat anpassen</span>
                  <button type="button" class="edit-close-x" @click="cancelEditItem">✕</button>
                </div>
                
                <div class="edit-fields-row">
                  <div class="edit-field flex-2">
                    <label>Artikelname</label>
                    <input type="text" v-model="editForm.name" placeholder="z. B. Hähnchenbrust" class="edit-input" />
                  </div>
                  <div class="edit-field flex-1">
                    <label>Menge / Ausprägung</label>
                    <input type="text" v-model="editForm.display_amount" placeholder="z. B. 250 g" class="edit-input" />
                  </div>
                </div>

                <div class="edit-category-section">
                  <label>Kategorie</label>
                  <div class="edit-cat-chips">
                    <button
                      v-for="cat in predefinedCategories"
                      :key="cat"
                      type="button"
                      class="edit-cat-chip"
                      :class="{ 'active': editForm.category === cat }"
                      @click="editForm.category = cat"
                    >
                      {{ cat }}
                    </button>
                  </div>
                </div>

                <div class="edit-actions-row">
                  <button type="button" class="ks-btn-pill-secondary edit-action-btn" @click="cancelEditItem">
                    Abbrechen
                  </button>
                  <button type="button" class="ks-btn-pill-primary edit-action-btn" @click="saveEditItem(idx)">
                    Übernehmen
                  </button>
                </div>
              </div>

              <!-- NORMAL ROW DISPLAY -->
              <div
                v-else
                class="ingredient-row"
                :class="{ 'is-selected': item.selected }"
                @click="item.selected = !item.selected"
              >
                <!-- CHECKBOX -->
                <div class="checkbox-container" @click.stop>
                  <input type="checkbox" v-model="item.selected" :id="'ing-' + idx" class="custom-checkbox" />
                </div>

                <!-- ICON -->
                <div class="ing-icon">
                  <CategoryIcon :name="item.name" :category="item.category" :size="34" />
                </div>

                <!-- DETAILS -->
                <div class="ing-details">
                  <div class="ing-main-line">
                    <span class="ing-qty" v-if="item.display_quantity || item.display_amount">
                      {{ item.display_quantity || item.display_amount }}
                    </span>
                    <span class="ing-name">{{ item.name }}</span>
                    <span v-if="item.specification" class="ing-spec-badge">{{ item.specification }}</span>
                  </div>
                  <div class="ing-sub-line">
                    <span class="cat-pill">{{ item.category }}</span>
                    <span v-if="item.is_alternative" class="alternative-pill">Alternative</span>
                    <span v-if="item.is_pantry_staple || item.is_staple" class="staple-pill">Gewürz / Vorrat</span>
                    <span v-if="item.was_merged" class="merged-pill" title="Automatisch zusammengeführt">Zusammengeführt</span>
                  </div>
                  <div v-if="item.raw" class="ing-basis" :title="item.raw">
                    <span class="basis-prefix">Basis:</span> {{ item.raw }}
                  </div>
                </div>

                <!-- EDIT ACTION BUTTON -->
                <button
                  type="button"
                  class="edit-ing-btn"
                  @click.stop="startEditItem(idx)"
                  title="Artikel oder Menge korrigieren"
                  aria-label="Artikel bearbeiten"
                >
                  <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
                    <path d="M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04c.39-.39.39-1.02 0-1.41l-2.34-2.34c-.39-.39-1.02-.39-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z"/>
                  </svg>
                </button>
              </div>
            </template>
          </div>

          <!-- TARGET LIST SECTION -->
          <div class="target-list-section">
            <div class="target-list-top-row">
              <span class="target-list-section-label">ZIEL-EINKAUFSLISTE</span>
              <button
                type="button"
                class="add-list-quick-btn"
                :disabled="isCreatingListLoading"
                @click="createQuickListFromRecipe"
                :aria-label="'Neue Liste „' + (recipeData?.title || 'Rezept') + ' Liste“ erstellen'"
                :title="'Neue Liste „' + (recipeData?.title || 'Rezept') + ' Liste“ erstellen'"
              >
                <span v-if="isCreatingListLoading" class="spinner-small"></span>
                <span v-else class="plus-icon-label">+</span>
              </button>
            </div>

            <!-- HORIZONTAL STORE PILL SELECTOR -->
            <div class="available-lists-slider" @touchstart.stop>
              <button
                v-for="l in availableLists"
                :key="l.id"
                type="button"
                class="store-pill-card"
                :class="{ 'is-selected': selectedListId === l.id }"
                @click="selectedListId = l.id"
              >
                <StoreLogo :name="l.name" :store-key="l.store_preset || ''" :size="22" />
                <span class="store-pill-name">{{ l.name }}</span>
                <span class="store-pill-count">{{ countActiveItems(l) }} Artikel</span>
              </button>

              <button
                v-if="availableLists.length === 0"
                type="button"
                class="empty-lists-card"
                @click="createQuickListFromRecipe"
              >
                <span>Noch keine Liste vorhanden. Auf <strong>+</strong> tippen, um „{{ recipeData?.title || 'Rezept' }} Liste“ anzulegen!</span>
              </button>
            </div>
          </div>

          <!-- STATIC FOOTER ACTIONS -->
          <div class="modal-footer static-footer">
            <button type="button" class="ks-btn-pill-secondary" @click="recipeData = null">
              Anderes Rezept
            </button>
            <button
              type="button"
              class="ks-btn-pill-primary flex-1"
              :disabled="isImporting || selectedCount === 0 || !selectedListId"
              @click="importSelectedItems"
            >
              <span v-if="isImporting" class="spinner"></span>
              <span v-else-if="!selectedListId">Liste auswählen</span>
              <span v-else>{{ selectedCount }} Zutaten zu {{ getSelectedListName }} hinzufügen</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.recipe-modal-backdrop {
  position: fixed;
  inset: 0;
  background-color: rgba(6, 10, 19, 0.65);
  z-index: 1000;
  display: flex;
  align-items: flex-end;
  justify-content: center;
}

.recipe-modal-sheet {
  background-color: #0f172a;
  border: 1px solid rgba(148, 163, 184, 0.16);
  border-bottom: none;
  width: 100%;
  max-width: var(--ks-page-width, 600px);
  height: 88vh;
  height: 88dvh;
  max-height: 88vh;
  max-height: 88dvh;
  display: flex;
  flex-direction: column;
  border-radius: 28px 28px 0 0;
  padding: 16px 20px max(24px, calc(16px + env(safe-area-inset-bottom, 0px)));
  box-shadow: 0 -10px 40px rgba(0, 0, 0, 0.7);
  animation: slideUp 0.25s cubic-bezier(0.2, 0, 0, 1);
  overflow: hidden;
}

.recipe-modal-sheet.is-compact {
  height: auto;
  max-height: min(70dvh, 560px);
}

@keyframes slideUp {
  from { transform: translateY(100%); }
  to { transform: translateY(0); }
}

.sheet-handle {
  width: 48px;
  height: 6px;
  background: #334155;
  border-radius: 9999px;
  margin: 0 auto 16px auto;
  flex-shrink: 0;
  cursor: grab;
  touch-action: none;
  transition: background-color 0.2s;
}

.sheet-handle:active {
  cursor: grabbing;
  background: #475569;
}

.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.header-icon-box {
  width: 40px;
  height: 40px;
  border-radius: 12px;
  background: linear-gradient(135deg, rgba(245, 158, 11, 0.2), rgba(239, 68, 68, 0.2));
  color: #f59e0b;
  display: flex;
  align-items: center;
  justify-content: center;
}

.modal-title {
  font-size: 18px;
  font-weight: 700;
  color: #f8fafc;
  margin: 0;
}

.modal-subtitle {
  font-size: 13px;
  color: #cbd5e1;
  margin: 0;
}

.close-btn {
  background: #131b2e;
  border: 1px solid rgba(148, 163, 184, 0.18);
  color: #e2e8f0;
  border-radius: 50%;
  width: 44px;
  height: 44px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: all 0.2s;
}

.close-btn:hover {
  background: #1e293b;
  color: #fff;
}

/* ERROR / FALLBACK BANNER WITH ACTION BUTTONS */
.error-banner {
  background: rgba(239, 68, 68, 0.14);
  border: 1px solid rgba(239, 68, 68, 0.3);
  color: #fca5a5;
  padding: 12px 14px;
  border-radius: 14px;
  font-size: 13px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 14px;
}

.error-banner.is-info-fallback {
  background: rgba(56, 189, 248, 0.11);
  border-color: rgba(56, 189, 248, 0.28);
  color: #e2e8f0;
}

.error-banner.is-info-fallback .error-icon {
  color: #38bdf8;
}

.error-main-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.error-icon {
  flex-shrink: 0;
  margin-top: 1px;
}

.error-text {
  flex: 1;
  line-height: 1.4;
}

.error-actions-row {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  padding-top: 2px;
}

.error-pill-btn {
  border: none;
  border-radius: 9999px;
  min-height: 44px;
  padding: 10px 16px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: all 0.2s;
}

.error-pill-btn.primary {
  background: #38bdf8;
  color: #082f49;
}

.error-pill-btn.primary:hover {
  background: #7dd3fc;
}

.error-pill-btn.secondary {
  background: rgba(148, 163, 184, 0.14);
  border: 1px solid rgba(148, 163, 184, 0.22);
  color: #f8fafc;
}

.error-pill-btn.secondary:hover {
  background: rgba(148, 163, 184, 0.24);
}

/* MODE TABS */
.import-mode-tabs {
  display: flex;
  background: #131b2e;
  border-radius: 14px;
  padding: 3px;
  gap: 4px;
  margin-bottom: 12px;
  border: 1px solid rgba(148, 163, 184, 0.14);
}

.mode-tab-btn {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 9px 16px;
  background: transparent;
  border: none;
  border-radius: 11px;
  color: #94a3b8;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1);
}

.mode-tab-btn:hover {
  color: #f8fafc;
}

.mode-tab-btn.active {
  background: #1e293b;
  color: #38bdf8;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.25);
}

.input-phase-container {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

/* URL INPUT SECTION */
.url-input-section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.input-wrapper {
  position: relative;
  display: flex;
  align-items: center;
}

.url-input {
  width: 100%;
  min-height: 48px;
  background: #131b2e;
  border: 1px solid rgba(148, 163, 184, 0.18);
  border-radius: 14px;
  padding: 14px 116px 14px 16px;
  font-size: 16px;
  color: #f8fafc;
  outline: none;
  transition: border-color 0.2s;
}

.url-input::placeholder,
.text-title-input::placeholder,
.text-recipe-input::placeholder {
  color: #94a3b8;
}

.url-input:focus {
  border-color: #38bdf8;
}

.paste-btn, .clear-btn {
  position: absolute;
  right: 8px;
  min-height: 36px;
  background: #1e293b;
  border: 1px solid rgba(148, 163, 184, 0.18);
  color: #e2e8f0;
  font-size: 12px;
  font-weight: 600;
  padding: 6px 10px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  gap: 4px;
  cursor: pointer;
}

.clear-btn {
  width: 36px;
  height: 36px;
  padding: 6px;
  justify-content: center;
  border-radius: 50%;
}

/* TEXT INPUT SECTION */
.text-input-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.text-title-input {
  width: 100%;
  min-height: 44px;
  background: #131b2e;
  border: 1px solid rgba(148, 163, 184, 0.18);
  border-radius: 12px;
  padding: 10px 14px;
  font-size: 16px;
  color: #f8fafc;
  outline: none;
  transition: border-color 0.2s;
}

.text-title-input:focus {
  border-color: #38bdf8;
}

.textarea-wrapper {
  position: relative;
  width: 100%;
}

.text-recipe-input {
  width: 100%;
  background: #131b2e;
  border: 1px solid rgba(148, 163, 184, 0.18);
  border-radius: 14px;
  padding: 12px 116px 12px 14px;
  font-size: 16px;
  line-height: 1.5;
  color: #f8fafc;
  outline: none;
  resize: vertical;
  min-height: 120px;
  font-family: inherit;
  transition: border-color 0.2s;
}

.text-recipe-input:focus {
  border-color: #38bdf8;
}

.paste-btn-textarea {
  position: absolute;
  top: 8px;
  right: 8px;
  background: rgba(30, 41, 59, 0.94);
  border: 1px solid rgba(148, 163, 184, 0.2);
  color: #cbd5e1;
  font-size: 11px;
  font-weight: 600;
  padding: 5px 9px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  gap: 4px;
  cursor: pointer;
}

.clear-btn-textarea {
  position: absolute;
  top: 8px;
  right: 8px;
  background: rgba(30, 41, 59, 0.94);
  border: 1px solid rgba(148, 163, 184, 0.2);
  color: #cbd5e1;
  padding: 4px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.hint-box {
  background: #131b2e;
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 12px;
  padding: 10px 14px;
  margin-top: 4px;
}

.hint-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 700;
  color: #38bdf8;
  margin-bottom: 4px;
}

.hint-text {
  font-size: 12px;
  color: #94a3b8;
  line-height: 1.4;
  margin: 0;
}

/* RECIPE REVIEW SECTION */
.recipe-review-section {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.recipe-modal-scroll-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding-right: 4px;
  padding-bottom: 24px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  scrollbar-width: thin;
}

.recipe-card {
  display: flex;
  gap: 14px;
  background: #131b2e;
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 16px;
  padding: 12px;
  align-items: center;
  margin-bottom: 4px;
}

.recipe-thumb {
  width: 72px;
  height: 72px;
  border-radius: 12px;
  object-fit: cover;
  flex-shrink: 0;
}

.recipe-thumb-placeholder {
  width: 72px;
  height: 72px;
  border-radius: 12px;
  background: #1e293b;
  color: #64748b;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.recipe-meta {
  flex: 1;
  min-width: 0;
}

.source-badge {
  font-size: 11px;
  font-weight: 600;
  color: #60a5fa;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.recipe-name {
  font-size: 15px;
  font-weight: 700;
  color: #f8fafc;
  margin: 2px 0 6px 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.servings-stepper {
  display: flex;
  align-items: center;
  gap: 8px;
}

.servings-label {
  font-size: 13px;
  color: #cbd5e1;
}

.stepper-controls {
  display: inline-flex;
  align-items: center;
  background: #0a0f1a;
  border-radius: 10px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  overflow: hidden;
}

.step-btn {
  background: transparent;
  border: none;
  color: #f8fafc;
  font-size: 16px;
  font-weight: bold;
  min-width: 36px;
  min-height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.step-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.step-value {
  font-size: 12px;
  font-weight: 700;
  color: #38bdf8;
  padding: 0 6px;
  min-width: 20px;
  text-align: center;
}

/* DISCLAIMER HINT BOX */
.recipe-disclaimer-box {
  display: flex;
  align-items: center;
  gap: 10px;
  background: rgba(245, 158, 11, 0.08);
  border: 1px solid rgba(245, 158, 11, 0.22);
  border-radius: 14px;
  padding: 10px 14px;
  font-size: 12px;
  line-height: 1.4;
  color: #fde68a;
}

.recipe-disclaimer-box.top-disclaimer {
  margin-bottom: 2px;
  flex-shrink: 0;
}

.recipe-disclaimer-box svg {
  flex-shrink: 0;
  fill: #f59e0b;
}

/* SELECTION BAR */
.selection-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 4px 4px;
  margin-bottom: 4px;
}

.staple-toggle-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 9999px;
  padding: 5px 12px;
  font-size: 11px;
  font-weight: 500;
  color: #cbd5e1;
  cursor: pointer;
  transition: all 0.2s ease;
  user-select: none;
}

.staple-toggle-btn:hover {
  background: rgba(255, 255, 255, 0.1);
  border-color: rgba(255, 255, 255, 0.2);
}

.staple-toggle-btn.staples-active {
  background: rgba(245, 158, 11, 0.15);
  border-color: rgba(245, 158, 11, 0.35);
  color: #fbbf24;
}

.staple-toggle-btn .toggle-icon {
  font-size: 13px;
}

.selection-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

.text-link {
  background: transparent;
  border: none;
  color: #38bdf8;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  padding: 0;
}

.divider {
  color: #475569;
  font-size: 11px;
}

/* INGREDIENTS LIST */
.ingredients-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.ingredient-row {
  display: flex;
  align-items: center;
  gap: 12px;
  background: #131b2e;
  border: 1px solid rgba(148, 163, 184, 0.12);
  border-radius: 14px;
  padding: 8px 12px;
  cursor: pointer;
  transition: all 0.15s;
}

.ingredient-row.is-selected {
  background: #1e293b;
  border-color: rgba(56, 189, 248, 0.35);
}

.ingredient-row:not(.is-selected) {
  opacity: 0.55;
}

.checkbox-container {
  display: flex;
  align-items: center;
}

.custom-checkbox {
  width: 18px;
  height: 18px;
  cursor: pointer;
  accent-color: #3b82f6;
}

.ing-icon {
  width: 38px;
  height: 38px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.03);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.ing-details {
  flex: 1;
  min-width: 0;
}

.ing-main-line {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-bottom: 2px;
  flex-wrap: wrap;
}

.ing-qty {
  font-size: 13px;
  font-weight: 700;
  color: #38bdf8;
  white-space: nowrap;
}

.ing-name {
  font-size: 14px;
  font-weight: 600;
  color: #f8fafc;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ing-spec-badge {
  font-size: 10px;
  font-weight: 600;
  color: #38bdf8;
  background: rgba(56, 189, 248, 0.12);
  border: 1px solid rgba(56, 189, 248, 0.25);
  padding: 1px 6px;
  border-radius: 4px;
  white-space: nowrap;
}

.ing-sub-line {
  display: flex;
  align-items: center;
  gap: 6px;
}

.cat-pill {
  font-size: 10px;
  color: #94a3b8;
  background: rgba(255, 255, 255, 0.05);
  padding: 1px 6px;
  border-radius: 4px;
}

.staple-pill {
  font-size: 10px;
  color: #f59e0b;
  background: rgba(245, 158, 11, 0.1);
  padding: 1px 6px;
  border-radius: 4px;
}

.merged-pill {
  font-size: 10px;
  color: #34d399;
  background: rgba(52, 211, 153, 0.12);
  border: 1px solid rgba(52, 211, 153, 0.25);
  padding: 1px 6px;
  border-radius: 4px;
}

.alternative-pill {
  font-size: 10px;
  color: #c084fc;
  background: rgba(168, 85, 247, 0.14);
  border: 1px solid rgba(168, 85, 247, 0.28);
  padding: 1px 6px;
  border-radius: 4px;
}

.ing-basis {
  font-size: 12px;
  color: #cbd5e1;
  font-style: italic;
  margin-top: 3px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.basis-prefix {
  font-style: normal;
  font-weight: 600;
  color: #cbd5e1;
  margin-right: 2px;
}

/* EDIT BUTTON IN ROW */
.edit-ing-btn {
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(255, 255, 255, 0.12);
  color: #cbd5e1;
  border-radius: 10px;
  width: 44px;
  height: 44px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: all 0.15s ease;
}

.edit-ing-btn:hover {
  background: rgba(56, 189, 248, 0.15);
  border-color: #38bdf8;
  color: #38bdf8;
}

/* INLINE INGREDIENT EDIT CARD */
.ingredient-edit-card {
  background: #131b2e;
  border: 1.5px solid #38bdf8;
  border-radius: 16px;
  padding: 14px;
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.4);
  display: flex;
  flex-direction: column;
  gap: 12px;
  animation: expandCard 0.22s cubic-bezier(0.16, 1, 0.3, 1);
}

@keyframes expandCard {
  from {
    opacity: 0;
    transform: translateY(-6px) scale(0.98);
  }
  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}

.edit-card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.edit-card-title {
  font-size: 13px;
  font-weight: 700;
  color: #38bdf8;
}

.edit-close-x {
  background: transparent;
  border: none;
  color: #94a3b8;
  font-size: 14px;
  cursor: pointer;
  padding: 4px;
}

.edit-fields-row {
  display: flex;
  gap: 10px;
}

.edit-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.edit-field.flex-2 { flex: 2; }
.edit-field.flex-1 { flex: 1; }

.edit-field label,
.edit-category-section label {
  font-size: 11px;
  font-weight: 600;
  color: #94a3b8;
}

.edit-input {
  width: 100%;
  background: #0a0f1a;
  border: 1px solid rgba(148, 163, 184, 0.18);
  border-radius: 10px;
  padding: 8px 10px;
  font-size: 16px;
  color: #f8fafc;
  outline: none;
}

.edit-input:focus {
  border-color: #38bdf8;
}

.edit-category-section {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.edit-cat-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.edit-cat-chip {
  background: #0f172a;
  border: 1px solid rgba(148, 163, 184, 0.16);
  border-radius: 9999px;
  padding: 4px 10px;
  font-size: 11px;
  color: #cbd5e1;
  cursor: pointer;
  transition: all 0.15s ease;
}

.edit-cat-chip.active {
  background: rgba(56, 189, 248, 0.2);
  border-color: #38bdf8;
  color: #38bdf8;
  font-weight: 600;
}

.edit-actions-row {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 4px;
}

.edit-action-btn {
  min-height: 38px !important;
  padding: 0 16px !important;
  font-size: 13px !important;
}

/* TARGET LIST SECTION */
.target-list-section {
  background: rgba(30, 41, 59, 0.5);
  border: 1px solid rgba(56, 189, 248, 0.22);
  border-radius: 16px;
  padding: 12px 14px;
  margin-top: 8px;
  margin-bottom: 8px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.target-list-top-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.target-list-section-label {
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: #cbd5e1;
}

.add-list-quick-btn {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: rgba(56, 189, 248, 0.15);
  border: 1px solid rgba(56, 189, 248, 0.35);
  color: #38bdf8;
  font-size: 22px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.2s ease;
  flex-shrink: 0;
}

.add-list-quick-btn:hover {
  background: rgba(56, 189, 248, 0.25);
  transform: scale(1.05);
}

.add-list-quick-btn:active {
  transform: scale(0.95);
}

.plus-icon-label {
  line-height: 1;
  margin-top: -2px;
}

/* HORIZONTAL STORE PILL SELECTOR */
.available-lists-slider {
  display: flex;
  flex-wrap: nowrap;
  gap: 8px;
  overflow-x: auto;
  padding: 2px 0 4px 0;
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
}

.available-lists-slider::-webkit-scrollbar {
  display: none;
}

.store-pill-card {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  min-height: 44px;
  background: rgba(15, 23, 42, 0.72);
  border: 1.5px solid rgba(148, 163, 184, 0.22);
  border-radius: 9999px;
  cursor: pointer;
  flex-shrink: 0;
  white-space: nowrap;
  color: #e2e8f0;
  transition: all 0.18s ease;
  user-select: none;
}

.store-pill-card.is-selected {
  background: rgba(56, 189, 248, 0.16);
  border-color: #38bdf8;
  color: #f8fafc;
  box-shadow: 0 0 12px rgba(56, 189, 248, 0.2);
}

.store-pill-name {
  font-size: 14px;
  font-weight: 600;
}

.store-pill-count {
  font-size: 12px;
  font-weight: 600;
  color: #cbd5e1;
  padding: 2px 7px;
  border-radius: 9999px;
  background: rgba(255, 255, 255, 0.08);
}

.empty-lists-card {
  padding: 14px;
  text-align: center;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.03);
  border: 1px dashed rgba(255, 255, 255, 0.18);
  color: #cbd5e1;
  font-size: 13px;
  cursor: pointer;
}

.empty-lists-card:hover {
  background: rgba(255, 255, 255, 0.06);
  color: #f1f5f9;
}

.spinner-small {
  width: 16px;
  height: 16px;
  border: 2px solid rgba(255, 255, 255, 0.3);
  border-top-color: #38bdf8;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
  display: inline-block;
}

.modal-footer {
  display: flex;
  gap: 10px;
  margin-top: auto;
  padding-top: 12px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
  flex-shrink: 0;
}

.modal-footer.static-footer {
  margin-top: 14px;
  padding-top: 14px;
  padding-bottom: 8px;
}

.flex-1 {
  flex: 1;
}

.spinner {
  width: 18px;
  height: 18px;
  border: 2px solid rgba(255, 255, 255, 0.3);
  border-top-color: #fff;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

.clipboard-hint-msg {
  margin: -4px 0 8px;
  padding: 6px 10px;
  border-radius: 10px;
  background: rgba(251, 191, 36, 0.12);
  border: 1px solid rgba(251, 191, 36, 0.32);
  color: #fde68a;
  font-size: 12px;
  line-height: 1.35;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}
</style>
