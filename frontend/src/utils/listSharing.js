/**
 * Helpers to determine whether a shopping list is shared with at least one
 * additional participant besides the current user.
 */

export function getDistinctParticipantIds(list) {
  const ids = new Set();
  if (!list || typeof list !== 'object') return ids;
  if (list.created_by != null) ids.add(String(list.created_by));
  if (list.creator?.id != null) ids.add(String(list.creator.id));
  if (Array.isArray(list.members)) {
    for (const member of list.members) {
      if (member && typeof member === 'object' && member.id != null) {
        ids.add(String(member.id));
      } else if (member != null && typeof member !== 'object') {
        ids.add(String(member));
      }
    }
  }
  return ids;
}

export function isSharedList(list, currentUserId = null) {
  const ids = getDistinctParticipantIds(list);
  if (ids.size >= 2) return true;
  if (currentUserId != null && ids.size === 1 && !ids.has(String(currentUserId))) {
    return true;
  }
  return false;
}
