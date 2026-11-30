import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { UI_ICONS } from './uiIcons.js';
import {
  toggleFlagTag,
  sortChipsActiveFirst,
  computeVisibleChipCountForRows,
  computeFloatingMenuPosition
} from './itemModalHelpers.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const uiIconsDir = path.resolve(__dirname, '../../public/icons/ui');

console.log('Testing itemModalHelpers & 16 White UI Symbols...');

// 1. Verify all 16 UI symbols exist verbatim in uiIcons.js and public/icons/ui/*.svg
const expectedUiIcons = [
  'ui-dringend',
  'ui-angebot',
  'ui-wenns-passt',
  'ui-ausverkauft',
  'ui-verfuegbar',
  'ui-verschieben',
  'ui-bearbeiten',
  'ui-loeschen',
  'ui-plus',
  'ui-minus',
  'ui-schliessen',
  'ui-chevron-down',
  'ui-chevron-up',
  'ui-markt',
  'ui-notiz',
  'ui-suche',
  'ui-kassenbon',
  'ui-historie'
];

assert.strictEqual(Object.keys(UI_ICONS).length, 18, 'Must have exactly 18 UI icons');
for (const name of expectedUiIcons) {
  const markup = UI_ICONS[name];
  assert.ok(markup, `Missing UI_ICONS entry: ${name}`);
  assert.ok(markup.includes('viewBox="0 0 24 24"'), `${name} must have 24x24 viewBox`);
  assert.ok(markup.includes('fill="currentColor"'), `${name} must use fill="currentColor"`);

  const filePath = path.join(uiIconsDir, `${name}.svg`);
  assert.ok(fs.existsSync(filePath), `Missing SVG file on disk: ${name}.svg`);
  const diskSvg = fs.readFileSync(filePath, 'utf8');
  assert.strictEqual(diskSvg, markup, `${name}.svg on disk must match UI_ICONS verbatim 1:1`);
}

// 2. Mutual exclusion of Dringend and Wenn's passt; Angebot freely combinable
let tags = [];
tags = toggleFlagTag(tags, 'Dringend');
assert.deepStrictEqual(tags, ['Dringend']);
tags = toggleFlagTag(tags, 'Angebot');
assert.deepStrictEqual(tags, ['Dringend', 'Angebot']);
tags = toggleFlagTag(tags, "Wenn's passt");
assert.deepStrictEqual(tags, ['Angebot', "Wenn's passt"], "Enabling Wenn's passt must disable Dringend while keeping Angebot");
tags = toggleFlagTag(tags, 'Dringend');
assert.deepStrictEqual(tags, ['Angebot', 'Dringend'], "Enabling Dringend must disable Wenn's passt while keeping Angebot");
tags = toggleFlagTag(tags, 'Dringend');
assert.deepStrictEqual(tags, ['Angebot'], 'Toggling active Dringend removes it');

// 3. Sort active chips to the front
const chips = [
  { label: 'Bio', isCustomNote: false },
  { label: 'Laktosefrei', isCustomNote: false },
  { label: 'Ohne Zucker', isCustomNote: true },
  { label: '1,5%', isCustomNote: false }
];
const sorted = sortChipsActiveFirst(chips, ['1,5%', 'Laktosefrei']);
assert.deepStrictEqual(
  sorted.map(c => c.label),
  ['Laktosefrei', '1,5%', 'Bio', 'Ohne Zucker'],
  'Selected chips must be sorted to the front preserving relative order'
);

// 4. Dynamic 2-row collapse calculation
const twoRowsOnly = [
  { offsetTop: 0 }, { offsetTop: 0 }, { offsetTop: 0 },
  { offsetTop: 36 }, { offsetTop: 36 }
];
assert.deepStrictEqual(computeVisibleChipCountForRows(twoRowsOnly, 2), {
  visibleCount: 5,
  hasOverflow: false,
  totalCount: 5
});

const threeRows = [
  { offsetTop: 0 }, { offsetTop: 0 }, { offsetTop: 0 },
  { offsetTop: 38 }, { offsetTop: 38 }, { offsetTop: 38 },
  { offsetTop: 76 }, { offsetTop: 76 }
];
assert.deepStrictEqual(computeVisibleChipCountForRows(threeRows, 2), {
  visibleCount: 6,
  hasOverflow: true,
  totalCount: 8
});

assert.deepStrictEqual(computeVisibleChipCountForRows([], 2), {
  visibleCount: 0,
  hasOverflow: false,
  totalCount: 0
});

// 5. Viewport-aware floating context menu positioning
const belowPos = computeFloatingMenuPosition(
  { top: 120, bottom: 240, left: 100, right: 220, width: 120 },
  { width: 244, height: 184 },
  { width: 390, height: 844 },
  12
);
assert.strictEqual(belowPos.placement, 'below');
assert.strictEqual(belowPos.top, 248);
assert.ok(belowPos.left >= 12 && belowPos.left <= 390 - 244 - 12);

const abovePos = computeFloatingMenuPosition(
  { top: 680, bottom: 800, left: 300, right: 385, width: 85 },
  { width: 244, height: 184 },
  { width: 390, height: 844 },
  12
);
assert.strictEqual(abovePos.placement, 'above', 'Menu near bottom edge must flip above the tile');
assert.strictEqual(abovePos.left, 390 - 244 - 12, 'Menu near right edge must clamp within viewport');

const leftClampPos = computeFloatingMenuPosition(
  { top: 100, bottom: 200, left: 0, right: 80, width: 80 },
  { width: 244, height: 184 },
  { width: 390, height: 844 },
  12
);
assert.strictEqual(leftClampPos.left, 12, 'Menu near left edge must clamp to margin');

console.log('All itemModalHelpers & 16 White UI Symbols tests PASSED!');
