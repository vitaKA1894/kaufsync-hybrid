import assert from 'node:assert';
import {
  parseIngredientLine,
  formatGermanQuantity,
  isSectionHeader,
  processIngredientLines,
  parseTextRecipe,
  canMergeUnits,
  mergeQuantitiesAndUnits,
  scaleRecipeIngredients
} from './clientRecipeParser.js';
import { computeListCheckoutSummary } from './priceEstimator.js';

console.log('Testing clientRecipeParser.js in Node...');

// Test 1: Section Headers
console.assert(isSectionHeader('Für den Rub:'), 'Für den Rub: should be section header');
console.assert(isSectionHeader('Für die Soße'), 'Für die Soße should be section header');
console.assert(isSectionHeader('Zum Garnieren:'), 'Zum Garnieren: should be section header');
console.assert(!isSectionHeader('1 Zwiebel'), '1 Zwiebel should not be header');
console.assert(!isSectionHeader('500 g Mehl'), '500 g Mehl should not be header');

// Test 2: Formatting
console.assert(formatGermanQuantity(1.5, 'kg') === '1,5 kg', `Expected '1,5 kg', got '${formatGermanQuantity(1.5, 'kg')}'`);
console.assert(formatGermanQuantity(5.0, 'EL') === '5 EL', `Expected '5 EL', got '${formatGermanQuantity(5.0, 'EL')}'`);
console.assert(formatGermanQuantity(500, 'g') === '500 g', `Expected '500 g', got '${formatGermanQuantity(500, 'g')}'`);

// Test 3: Units merge
console.assert(canMergeUnits('g', 'kg'), 'g and kg should be mergeable');
console.assert(canMergeUnits('EL', 'EL'), 'EL and EL should be mergeable');
console.assert(!canMergeUnits('Stk', 'EL'), 'Stk and EL should not be mergeable');

const [mergedQty, mergedUnit] = mergeQuantitiesAndUnits(500, 'g', 0.5, 'kg');
console.assert(mergedQty === 1 && mergedUnit === 'kg', `Expected 1 kg, got ${mergedQty} ${mergedUnit}`);

// Test 4: Parse Line
const p1 = parseIngredientLine('3 EL Paprikapulver, edelsüß');
console.log('p1 parsed:', p1);

const p2 = parseIngredientLine('1 Dose (400 g) stückige Tomaten');
console.assert(p2.quantity === 1 && p2.unit === 'Dose' && p2.notes.includes('400 g'), 'p2 failed');

const p3 = parseIngredientLine('½ TL Salz');
console.assert(p3.quantity === 0.5 && p3.unit === 'TL', 'p3 failed');

const p4 = parseIngredientLine('6 kg Rippchen (Loin Ribs)');
console.assert(p4.quantity === 6 && p4.unit === 'kg' && p4.notes.includes('Loin Ribs'), 'p4 failed');

// Test 5: Full text parse & duplicate merging
const textInput = [
  "Für den Rub:",
  "3 EL Paprikapulver, edelsüß",
  "1 TL Salz",
  "Für die Soße:",
  "1 EL Paprikapulver",
  "500 g Mehl",
  "0,5 kg Mehl",
  "1 Zwiebel",
  "1 EL Zwiebel",
  "500 g Gelierzucker",
  "6 kg Rippchen (Loin Ribs)"
].join("\n");

const res = parseTextRecipe(textInput, 'Test BBQ');
console.log('res count:', res.ingredients.length);
for (const it of res.ingredients) {
  console.log(' - item:', it.name, '| qty:', it.display_quantity, '| unit:', it.unit, '| merged:', it.was_merged);
}

const pap = res.ingredients.find(i => i.name.toLowerCase().includes('paprika'));
console.assert(pap && pap.recipe_quantity === 4 && pap.quantity === 1 && pap.unit === 'EL' && pap.was_merged && pap.tags.includes('4 EL'), 'Paprikapulver merge failed');

const mehl = res.ingredients.find(i => i.name.toLowerCase() === 'mehl');
console.assert(mehl && mehl.recipe_quantity === 1 && mehl.quantity === 1 && mehl.unit === 'kg' && mehl.was_merged && mehl.tags.includes('1 kg'), 'Mehl merge failed');

const sugar = res.ingredients.find(i => i.name.toLowerCase().includes('gelierzucker'));
console.assert(sugar && !sugar.is_pantry_staple && sugar.selected, 'Gelierzucker should not be staple');

const ribs = res.ingredients.find(i => i.name.toLowerCase().includes('rippchen'));
console.assert(ribs && ribs.category === 'Fleisch & Fisch', `Rippchen category should be Fleisch & Fisch, got ${ribs?.category}`);

// Test 6: Schema v2 staples & new items
const v2Res = parseTextRecipe('1 TL Kreuzkümmel\n1 Dose Kidneybohnen\n6 Schraubgläser', 'Chili');
const cumin = v2Res.ingredients.find(i => i.name === 'Kreuzkümmel');
const kidney = v2Res.ingredients.find(i => i.name === 'Kidneybohnen');
const jars = v2Res.ingredients.find(i => i.name === 'Schraubgläser');
console.assert(cumin && cumin.is_pantry_staple === true && cumin.selected === false, 'Kreuzkümmel (1 TL) should be pantry staple');
console.assert(kidney && kidney.category === 'Vorratskammer' && !kidney.is_pantry_staple, 'Kidneybohnen should be Vorratskammer');
console.assert(jars && jars.category === 'Drogerie, Haushalt & Tierbedarf', 'Schraubgläser should be Drogerie, Haushalt & Tierbedarf');

// Test 7: (n) / /n stripping, no "n" or bare "1" pill, and no stepper vs unit double-counting
const cleanRes = parseTextRecipe(
  '1 Zwiebel(n)\n8 Scheibe/n Mozzarella\n200 g Sahne\n2 EL Öl\n3 Tomaten\n2 Becher Schlagsahne\n2 Dose/n stückige Tomaten',
  'Caprese & Co',
  null,
  4
);
const zw = cleanRes.ingredients.find(i => i.name.toLowerCase().includes('zwiebel'));
assert.ok(zw && !zw.name.includes('(n)') && !zw.tags.includes('n') && !zw.tags.includes('1'), 'Zwiebel(n) left stray markers/pills');

const mozz = cleanRes.ingredients.find(i => i.name === 'Mozzarella');
assert.ok(
  mozz && mozz.quantity === 1 && mozz.package_count_quantity === 1 && mozz.tags.includes('8 Scheiben') && !mozz.tags.includes('n'),
  `Mozzarella failed: ${JSON.stringify(mozz)}`
);

const checkout = computeListCheckoutSummary(
  [{ id: 'm1', name: mozz.name, quantity: mozz.package_count_quantity, unit: mozz.unit, status: 'active' }],
  { userPricesMap: new Map([['article:mozzarella', 1.79]]) }
);
assert.strictEqual(checkout.totalEur, 1.79, `Mozzarella should price as 1 package (1.79 EUR), got ${checkout.totalEur}`);

const tom = cleanRes.ingredients.find(i => i.name === 'Tomaten');
assert.strictEqual(tom?.quantity, 3, 'Countable whole item should keep quantity 3');

const becher = cleanRes.ingredients.find(i => i.unit === 'Becher' && i.name.toLowerCase().includes('sahne'));
assert.strictEqual(becher?.quantity, 2, '2 Becher Schlagsahne should keep quantity 2');
assert.strictEqual(becher?.package_count_quantity, 2);

const sahneG = cleanRes.ingredients.find(i => i.unit === 'g' && i.name.toLowerCase().includes('sahne'));
assert.strictEqual(sahneG?.quantity, 1, '200 g Sahne should keep stepper quantity 1');
assert.ok(sahneG?.tags.includes('200 g'));

// Test 8: Kitchen-friendly scaling rounding (4 -> 5 servings should NOT produce 1,2 Zwiebeln or 2,4 Becher)
const scaled = scaleRecipeIngredients(cleanRes.ingredients.map(i => ({ ...i })), 4, 5);
const scaledZw = scaled.find(i => i.name.toLowerCase().includes('zwiebel'));
const scaledBecher = scaled.find(i => i.unit === 'Becher' && i.name.toLowerCase().includes('sahne'));
assert.ok(scaledZw && !scaledZw.display_amount.includes(','), `Expected whole-rounded Zwiebel, got ${scaledZw?.display_amount}`);
assert.ok(scaledBecher && !scaledBecher.display_amount.includes('2,4'), `Expected kitchen-rounded Becher, got ${scaledBecher?.display_amount}`);

console.log('All clientRecipeParser tests PASSED successfully!');
