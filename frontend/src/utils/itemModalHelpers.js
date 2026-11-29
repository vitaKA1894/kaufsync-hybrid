// Pure helpers for Streamlined Item Modal (Edit & Add) and Floating Context Menu

export const URGENCY_FLAGS = ['Dringend', 'Angebot', "Wenn's passt"];

/**
 * Toggles a flag tag while enforcing mutual exclusion between
 * 'Dringend' and "Wenn's passt". 'Angebot' can be combined freely.
 * @param {string[]} activeTags
 * @param {string} tag
 * @returns {string[]}
 */
export function toggleFlagTag(activeTags, tag) {
  const list = Array.isArray(activeTags) ? [...activeTags] : [];
  const isCurrentlyActive = list.includes(tag);

  if (isCurrentlyActive) {
    return list.filter(t => t !== tag);
  }

  let next = [...list];
  if (tag === 'Dringend') {
    next = next.filter(t => t !== "Wenn's passt");
  } else if (tag === "Wenn's passt") {
    next = next.filter(t => t !== 'Dringend');
  }
  next.push(tag);
  return next;
}

/**
 * Sorts attribute/note chips so active/selected chips appear first,
 * preserving relative order within active and inactive groups.
 * @param {Array<{ label: string, isCustomNote?: boolean }>} chips
 * @param {string[]} activeTags
 * @returns {Array<{ label: string, isCustomNote?: boolean }>}
 */
export function sortChipsActiveFirst(chips, activeTags) {
  const activeSet = new Set(Array.isArray(activeTags) ? activeTags : []);
  const active = [];
  const inactive = [];
  for (const chip of chips) {
    if (activeSet.has(chip.label)) {
      active.push(chip);
    } else {
      inactive.push(chip);
    }
  }
  return [...active, ...inactive];
}

/**
 * Computes how many chips fit within `maxRows` visual rows using DOM offsetTop
 * measurements (or mock `{ offsetTop }` objects in tests).
 * @param {Array<{ offsetTop: number }>} chipElements
 * @param {number} maxRows
 * @returns {{ visibleCount: number, hasOverflow: boolean, totalCount: number }}
 */
export function computeVisibleChipCountForRows(chipElements, maxRows = 2) {
  const totalCount = Array.isArray(chipElements) ? chipElements.length : 0;
  if (totalCount === 0) {
    return { visibleCount: 0, hasOverflow: false, totalCount: 0 };
  }

  const rowTops = [];
  let visibleCount = 0;

  for (let i = 0; i < totalCount; i++) {
    const top = chipElements[i]?.offsetTop ?? 0;
    const existingRow = rowTops.find(rt => Math.abs(rt - top) <= 4);
    if (existingRow === undefined) {
      if (rowTops.length >= maxRows) {
        return {
          visibleCount,
          hasOverflow: true,
          totalCount
        };
      }
      rowTops.push(top);
    }
    visibleCount++;
  }

  return {
    visibleCount,
    hasOverflow: false,
    totalCount
  };
}

/**
 * Computes viewport-aware floating menu coordinates anchored above or below a tile.
 * @param {{ top: number, bottom: number, left: number, right: number, width: number }} tileRect
 * @param {{ width: number, height: number }} menuSize
 * @param {{ width: number, height: number }} viewport
 * @param {number} margin
 * @returns {{ top: number, left: number, placement: 'below' | 'above' }}
 */
export function computeFloatingMenuPosition(
  tileRect,
  menuSize = { width: 236, height: 176 },
  viewport = { width: 390, height: 844 },
  margin = 12
) {
  const gap = 8;
  const spaceBelow = viewport.height - tileRect.bottom - margin;
  const spaceAbove = tileRect.top - margin;

  let placement = 'below';
  let top = tileRect.bottom + gap;

  if (spaceBelow < menuSize.height + gap && spaceAbove >= spaceBelow) {
    placement = 'above';
    top = Math.max(margin, tileRect.top - menuSize.height - gap);
  } else {
    top = Math.min(top, Math.max(margin, viewport.height - menuSize.height - margin));
  }

  const idealLeft = tileRect.left + (tileRect.width - menuSize.width) / 2;
  const maxLeft = Math.max(margin, viewport.width - menuSize.width - margin);
  const left = Math.min(Math.max(margin, idealLeft), maxLeft);

  return { top, left, placement };
}
