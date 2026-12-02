import assert from 'node:assert';
import taxonomyData from '../assets/taxonomy.json' with { type: 'json' };
import {
  resolveOpenFoodFactsProduct,
  isGenericRetailerBrand,
  extractCleanBrands
} from './barcodeMatcher.js';

console.log('Testing barcodeMatcher & retailer brand hygiene...');

// 1. Verify "Edeka" was removed from Burger Buns in taxonomy.json
const burgerBuns = taxonomyData.find(x => x.name === 'Burger Buns');
assert.ok(burgerBuns, 'Burger Buns must exist in taxonomy');
assert.ok(
  !(burgerBuns.brands || []).some(b => b.toLowerCase() === 'edeka'),
  'Edeka must be removed from Burger Buns brands'
);

// 2. Verify generic retailer brand blocklist
assert.strictEqual(isGenericRetailerBrand('Edeka'), true);
assert.strictEqual(isGenericRetailerBrand('GUT&GÜNSTIG'), true);
assert.strictEqual(isGenericRetailerBrand('ja!'), true);
assert.strictEqual(isGenericRetailerBrand('REWE'), true);
assert.strictEqual(isGenericRetailerBrand('Nutella'), false);
assert.deepStrictEqual(extractCleanBrands('GUT&GÜNSTIG, Edeka'), []);
assert.deepStrictEqual(extractCleanBrands('Edeka, Gerolsteiner'), ['Gerolsteiner']);

// 3. EAN 40554907-style Mineralwasser Classic (Edeka / GUT&GÜNSTIG)
const waterRes = resolveOpenFoodFactsProduct({
  product_name_de: 'Mineralwasser Classic',
  product_name: 'Mineralwasser Classic',
  generic_name_de: 'Natürliches Mineralwasser mit Kohlensäure versetzt',
  brands: 'GUT&GÜNSTIG, Edeka',
  quantity: '0,5 l',
  categories_tags: ['en:beverages', 'en:waters', 'en:mineral-waters']
});
assert.strictEqual(waterRes.item.name, 'Mineralwasser');
assert.strictEqual(waterRes.item.category, 'Getränke');
assert.strictEqual(waterRes.isCustomNew, false);
assert.ok(waterRes.extractedTags.includes('0,5 l'), 'Should include pack size tag');
assert.ok(!waterRes.extractedTags.some(t => /edeka|gut/i.test(t)), 'Must not include generic retailer brand tags');

// 4. Retailer brand alone must NEVER match Burger Buns or any unrelated item
const unknownEdekaRes = resolveOpenFoodFactsProduct({
  product_name_de: 'Spezial Gewürzmischung XY',
  brands: 'Edeka',
  categories_tags: ['en:spices']
});
assert.notStrictEqual(unknownEdekaRes.item.name, 'Burger Buns');
assert.strictEqual(unknownEdekaRes.item.category, 'Öle, Saucen & Gewürze');
assert.strictEqual(unknownEdekaRes.isCustomNew, true);

// 5. Multi-word specificity: Apfelsaft beats Apfel
const juiceRes = resolveOpenFoodFactsProduct({
  product_name_de: 'Bio Apfelsaft naturtrüb',
  brands: 'Alnatura',
  quantity: '1 L'
});
assert.strictEqual(juiceRes.item.name, 'Apfelsaft');
assert.strictEqual(juiceRes.item.category, 'Getränke');

console.log('All barcodeMatcher tests PASSED!');
