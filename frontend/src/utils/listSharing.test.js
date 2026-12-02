import assert from 'node:assert/strict';
import { getDistinctParticipantIds, isSharedList } from './listSharing.js';

console.log('Testing listSharing.js...');

// Private list: only creator
assert.equal(
  isSharedList({ id: 1, created_by: 10, creator: { id: 10 }, members: [] }, 10),
  false
);

// Private list where creator is also listed inside members
assert.equal(
  isSharedList({ id: 2, created_by: 10, creator: { id: 10 }, members: [{ id: 10 }] }, 10),
  false
);

// Shared list: owner + 1 member
assert.equal(
  isSharedList({ id: 3, created_by: 10, creator: { id: 10 }, members: [{ id: 10 }, { id: 11 }] }, 10),
  true
);

// Shared list viewed by member (only created_by != currentUserId if members omitted)
assert.equal(
  isSharedList({ id: 4, created_by: 10, members: [] }, 11),
  true
);

assert.equal(getDistinctParticipantIds({ created_by: 10, members: [{ id: 10 }, { id: 12 }] }).size, 2);
assert.equal(isSharedList(null, 10), false);

console.log('All listSharing tests PASSED!');
