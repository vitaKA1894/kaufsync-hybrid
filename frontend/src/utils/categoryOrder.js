/**
 * Reorders an aisle category list by moving the item at `index` by `delta` (-1 up, +1 down).
 * Returns a new array, or the original copy unchanged when out of bounds.
 */
export function reorderCategories(order = [], index, delta) {
  if (!Array.isArray(order) || order.length === 0) return [];
  const nextIndex = index + delta;
  if (index < 0 || index >= order.length || nextIndex < 0 || nextIndex >= order.length || delta === 0) {
    return [...order];
  }
  const updated = [...order];
  const [moved] = updated.splice(index, 1);
  updated.splice(nextIndex, 0, moved);
  return updated;
}
