import { ref } from 'vue';

const STORAGE_KEY = 'ks_design_style';
export const DESIGN_STYLES = ['glass', 'classic'];

function readStoredDesignStyle() {
  try {
    if (typeof localStorage !== 'undefined') {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === 'classic' || saved === 'glass') return saved;
    }
  } catch (e) {}
  return 'glass';
}

export const currentDesignStyle = ref(readStoredDesignStyle());

export function applyDesignStyleToDocument(style) {
  const normalized = style === 'classic' ? 'classic' : 'glass';
  if (typeof document !== 'undefined' && document.documentElement) {
    document.documentElement.dataset.designStyle = normalized;
  }
  return normalized;
}

export function getDesignStyle() {
  return currentDesignStyle.value;
}

export function setDesignStyle(style) {
  const normalized = applyDesignStyleToDocument(style);
  currentDesignStyle.value = normalized;
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(STORAGE_KEY, normalized);
    }
  } catch (e) {}
  return normalized;
}

export function initDesignStyle() {
  const style = readStoredDesignStyle();
  currentDesignStyle.value = style;
  return applyDesignStyleToDocument(style);
}
