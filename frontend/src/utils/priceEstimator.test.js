import assert from 'node:assert';
import {
  parseGermanPriceInput,
  formatEurExact,
  formatEurPill,
  isBulkPackItem,
  detectItemPackInfo,
  resolveItemPrice,
  computeListCheckoutSummary
} from './priceEstimator.js';
import { findTaxonomyItem } from './search.js';

console.log('Testing priceEstimator.js (multipack, deposit, slot isolation, and summary)...');

// 1. German decimal & validation
assert.deepStrictEqual(parseGermanPriceInput('1,29'), { valid: true, value: 1.29, isEmpty: false });
assert.deepStrictEqual(parseGermanPriceInput('2.39 €'), { valid: true, value: 2.39, isEmpty: false });
assert.deepStrictEqual(parseGermanPriceInput(''), { valid: false, value: null, isEmpty: true });
assert.strictEqual(parseGermanPriceInput('-5').valid, false);
assert.strictEqual(parseGermanPriceInput('0').valid, false);
assert.strictEqual(parseGermanPriceInput('10000').valid, false);
assert.strictEqual(parseGermanPriceInput('abc').valid, false);

// 2. Pill & Currency formatting (German comma with 2 decimals, no "Geschätzt")
assert.strictEqual(formatEurExact(42.3), '42,30 €');
assert.strictEqual(formatEurPill(42.3, true), '~42,30 €');
assert.strictEqual(formatEurPill(98.36, true), '~98,36 €');
assert.strictEqual(formatEurPill(4.5, true), '~4,50 €');
assert.strictEqual(formatEurPill(0, false), '~ – €');

// 3. Bulk variant detection
assert.strictEqual(isBulkPackItem(JSON.stringify(['Bio', '1,5%'])), false);
assert.strictEqual(isBulkPackItem(JSON.stringify(['Kasten 20x0,5l'])), true);
assert.strictEqual(isBulkPackItem(JSON.stringify(['24er'])), true);

// 4. Legacy 4-tier waterfall precedence & checkout summary
const userPricesMap = new Map([
  ['article:milch#1', 1.29],
  ['barcode:4001234567890#1', 2.99]
]);
const oldIso = new Date(Date.now() - 125 * 24 * 60 * 60 * 1000).toISOString();
const crowdPricesMap = new Map([
  ['article:milch#1', { median_price_eur: 1.19, contributor_count: 5, source: 'crowd', pack_count: 1 }],
  ['article:butter#1', { median_price_eur: 2.19, contributor_count: 1, source: 'crowd', pack_count: 1 }],
  ['article:expired_item#1', { median_price_eur: 9.99, contributor_count: 2, source: 'crowd', pack_count: 1, computed_at: oldIso }],
  ['barcode:4009999999999#1', { median_price_eur: 1.89, contributor_count: 1, source: 'external_open_prices', pack_count: 1 }]
]);

const mockTax = (name) => {
  const lower = name.toLowerCase();
  if (lower === 'milch') return { id: 'milch', name: 'Milch', reference_price_eur: 1.15, pricingBasis: { mode: 'single', baseCount: 1 }, depositProfile: 'none' };
  if (lower === 'butter') return { id: 'butter', name: 'Butter', reference_price_eur: 2.39, pricingBasis: { mode: 'pack', baseCount: 1 }, depositProfile: 'none' };
  if (lower === 'eier') return { id: 'eier', name: 'Eier', reference_price_eur: 2.49, pricingBasis: { mode: 'pack', baseCount: 1 }, depositProfile: 'none' };
  return null;
};

const rMilk = resolveItemPrice({ name: 'Milch', quantity: 3 }, { userPricesMap, crowdPricesMap, findTaxFn: mockTax });
assert.strictEqual(rMilk.priceSource, 'user');
assert.strictEqual(rMilk.unitPrice, 1.29);
assert.strictEqual(rMilk.goodsTotal, 3.87);

const rBarcode = resolveItemPrice({ name: 'Milch', quantity: 1, scanned_barcode: '4001234567890' }, { userPricesMap, crowdPricesMap, findTaxFn: mockTax });
assert.strictEqual(rBarcode.priceSource, 'user');
assert.strictEqual(rBarcode.unitPrice, 2.99);

const rExt = resolveItemPrice({ name: 'Unbekannt', quantity: 2, scanned_barcode: '4009999999999' }, { userPricesMap, crowdPricesMap, findTaxFn: mockTax });
assert.strictEqual(rExt.priceSource, 'global');
assert.strictEqual(rExt.sourceLabel, 'Open Prices');
assert.strictEqual(rExt.goodsTotal, 3.78);

const rButter = resolveItemPrice({ name: 'Butter', quantity: 1 }, { userPricesMap, crowdPricesMap, findTaxFn: mockTax });
assert.strictEqual(rButter.priceSource, 'global');
assert.strictEqual(rButter.sourceLabel, 'Ø Community');
assert.strictEqual(rButter.unitPrice, 2.19);

const rExpired = resolveItemPrice({ name: 'expired_item', quantity: 1 }, { userPricesMap, crowdPricesMap, findTaxFn: mockTax });
assert.strictEqual(rExpired.priceSource, 'unknown');

const summaryLegacy = computeListCheckoutSummary([
  { id: '1', name: 'Milch', quantity: 3, status: 'active' },
  { id: '2', name: 'Eier', quantity: 1, status: 'completed' },
  { id: '3', name: 'Butter', quantity: 2, status: 'unavailable' },
  { id: '4', name: 'Spezialding', quantity: 1, status: 'open' }
], { userPricesMap, crowdPricesMap, findTaxFn: mockTax });

assert.strictEqual(summaryLegacy.checkoutTotal, 6.36);
assert.strictEqual(summaryLegacy.ratedCount, 2);
assert.strictEqual(summaryLegacy.unpricedCount, 1);
assert.strictEqual(summaryLegacy.totalCount, 3);
assert.strictEqual(summaryLegacy.excludedUnavailableCount, 1);
assert.strictEqual(summaryLegacy.pillLabel, '~6,36 €');

// 5. Acceptance Criterion 1: Metro Reference Scenario (Deposit ON)
const metroItems = [
  { id: 'm1', name: 'Mineralwasser', quantity: 1, tags: JSON.stringify(['Sprudel (Classic)', '12er Kasten']) },
  { id: 'm2', name: 'Bier', quantity: 1, tags: JSON.stringify(['20er Kasten']) },
  { id: 'm3', name: 'Wein', quantity: 1, tags: JSON.stringify(['Halbtrocken', '12er']) }
];

const metroOn = computeListCheckoutSummary(metroItems, { findTaxFn: findTaxonomyItem, includeDeposit: true });
assert.strictEqual(metroOn.pillLabel, '~98,36 €');
assert.strictEqual(metroOn.checkoutTotal, 98.36);
assert.strictEqual(metroOn.goodsTotal, 91.96);
assert.strictEqual(metroOn.depositTotal, 6.40);

const rowWater = metroOn.rows.find(r => r.id === 'm1');
assert.strictEqual(rowWater.packCount, 12);
assert.strictEqual(rowWater.packLabel, '12er Kasten');
assert.strictEqual(rowWater.goodsTotal, 8.28);
assert.strictEqual(rowWater.depositTotal, 3.30);
assert.strictEqual(rowWater.depositBreakdown, '12 × 0,15 € + 1,50 € Kasten');

const rowBeer = metroOn.rows.find(r => r.id === 'm2');
assert.strictEqual(rowBeer.packCount, 20);
assert.strictEqual(rowBeer.packLabel, '20er Kasten');
assert.strictEqual(rowBeer.goodsTotal, 23.80);
assert.strictEqual(rowBeer.depositTotal, 3.10);
assert.strictEqual(rowBeer.depositBreakdown, '20 × 0,08 € + 1,50 € Kasten');

const rowWine = metroOn.rows.find(r => r.id === 'm3');
assert.strictEqual(rowWine.packCount, 12);
assert.strictEqual(rowWine.packLabel, '12er');
assert.strictEqual(rowWine.goodsTotal, 59.88);
assert.strictEqual(rowWine.depositTotal, 0);

// 6. Acceptance Criterion 6: Deposit Toggle OFF
const metroOff = computeListCheckoutSummary(metroItems, { findTaxFn: findTaxonomyItem, includeDeposit: false });
assert.strictEqual(metroOff.checkoutTotal, 91.96);
assert.strictEqual(metroOff.goodsTotal, 91.96);
assert.strictEqual(metroOff.depositTotal, 0);
assert.strictEqual(metroOff.pillLabel, '~91,96 €');

// 7. Acceptance Criterion 2: Pack-Priced Guardrail
const packItems = computeListCheckoutSummary([
  { id: 'p1', name: 'Eier', quantity: 1, note: '10er Pack' },
  { id: 'p2', name: 'Batterien', quantity: 1, note: '8er Pack' }
], { findTaxFn: findTaxonomyItem, includeDeposit: true });
assert.strictEqual(packItems.rows[0].packCount, 1);
assert.strictEqual(packItems.rows[0].goodsTotal, 2.49);
assert.strictEqual(packItems.rows[1].packCount, 1);
assert.strictEqual(packItems.rows[1].goodsTotal, 3.99);
assert.strictEqual(packItems.depositTotal, 0);

// 8. Acceptance Criterion 3: Industry Defaults Without Explicit Number + Volumes Ignored
const beerCrate = resolveItemPrice({ name: 'Bier', quantity: 1, unit: 'Kasten' }, { findTaxFn: findTaxonomyItem });
assert.strictEqual(beerCrate.packCount, 20);
assert.strictEqual(beerCrate.goodsTotal, 23.80);
assert.strictEqual(beerCrate.depositTotal, 3.10);

const waterCrate = resolveItemPrice({ name: 'Mineralwasser', quantity: 1, unit: 'Kasten' }, { findTaxFn: findTaxonomyItem });
assert.strictEqual(waterCrate.packCount, 12);
assert.strictEqual(waterCrate.goodsTotal, 8.28);
assert.strictEqual(waterCrate.depositTotal, 3.30);

const juiceCrate = resolveItemPrice({ name: 'Apfelsaft', quantity: 1, unit: 'Kasten' }, { findTaxFn: findTaxonomyItem });
assert.strictEqual(juiceCrate.packCount, 6);
assert.strictEqual(juiceCrate.goodsTotal, 10.14);
assert.strictEqual(juiceCrate.depositTotal, 0);

// Volumes / weights must never be mistaken for pack counts
for (const volNote of ['0,33 L', '0,5l', '1,5 L', '5 L Fass', '500ml', '500 g', '1 kg']) {
  const info = detectItemPackInfo({ name: 'Bier', note: volNote }, findTaxonomyItem('Bier'));
  assert.strictEqual(info.packCount, 1, `Volume/weight "${volNote}" must resolve to packCount=1`);
}
const beerCan6 = resolveItemPrice({ name: 'Bier', quantity: 1, note: '6er Pack Dose' }, { findTaxFn: findTaxonomyItem });
assert.strictEqual(beerCan6.packCount, 6);
assert.strictEqual(beerCan6.depositTotal, 1.50);

const beerFass = resolveItemPrice({ name: 'Bier', quantity: 1, note: '5 L Fass' }, { findTaxFn: findTaxonomyItem });
assert.strictEqual(beerFass.packCount, 1);
assert.strictEqual(beerFass.depositTotal, 0);

// 9. Acceptance Criterion 4: Slot Isolation & No Double Multiplication
const beerTaxId = findTaxonomyItem('Bier').id.toLowerCase();
const slottedUserPrices = new Map([
  [`article:${beerTaxId}#20`, 17.99],
  [`article:${beerTaxId}#1`, 1.09]
]);
const metroWithBeerOverride = computeListCheckoutSummary(metroItems, {
  userPricesMap: slottedUserPrices,
  findTaxFn: findTaxonomyItem,
  includeDeposit: true
});
const beerRowOverride = metroWithBeerOverride.rows.find(r => r.id === 'm2');
assert.strictEqual(beerRowOverride.priceSource, 'user');
assert.strictEqual(beerRowOverride.resolvedPackPrice, 17.99);
assert.strictEqual(beerRowOverride.goodsTotal, 17.99);
assert.strictEqual(beerRowOverride.depositTotal, 3.10);
assert.strictEqual(metroWithBeerOverride.goodsTotal, 86.15);
assert.strictEqual(metroWithBeerOverride.checkoutTotal, 92.55);
assert.strictEqual(metroWithBeerOverride.pillLabel, '~92,55 €');

// Switching Bier to 6er Träger scales from 1er user price (6 × 1,09 = 6,54) without altering 20er slot
const beerCarrier = resolveItemPrice(
  { name: 'Bier', quantity: 1, note: '6er Träger' },
  { userPricesMap: slottedUserPrices, findTaxFn: findTaxonomyItem, includeDeposit: true }
);
assert.strictEqual(beerCarrier.packCount, 6);
assert.strictEqual(beerCarrier.priceSource, 'scaled_user');
assert.strictEqual(beerCarrier.resolvedPackPrice, 6.54);
assert.strictEqual(beerCarrier.depositTotal, 0.48);

console.log('All priceEstimator tests PASSED!');
