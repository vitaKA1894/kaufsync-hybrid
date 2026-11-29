import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { resolveItemIcon, isLetterIcon } from './iconResolver.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const iconsDir = path.resolve(__dirname, '../../public/icons');
const lettersDir = path.join(iconsDir, 'letters');
const categoryIconVue = fs.readFileSync(
  path.resolve(__dirname, '../components/CategoryIcon.vue'),
  'utf8'
);

console.log('Testing iconResolver & Nordic Paper-Cut SVG pack...');

// 1. All 32 Batch 1 fruit SVGs exist verbatim with multi-color fills (no currentColor)
const expectedFruits = [
  'Aepfel.svg', 'Ananas.svg', 'Aprikosen.svg', 'Avocado.svg',
  'Bananen.svg', 'Beeren.svg', 'Birnen.svg', 'Brombeeren.svg',
  'Datteln.svg', 'Erdbeeren.svg', 'Feigen.svg', 'Fruechte.svg',
  'Grapefruit.svg', 'Heidelbeeren.svg', 'Himbeeren.svg', 'Kaki.svg',
  'Kirschen.svg', 'Kiwi.svg', 'Limette.svg', 'Mandarinen.svg',
  'Mango.svg', 'Melone.svg', 'Nektarine.svg', 'Obst.svg',
  'Orange.svg', 'Passionsfrucht.svg', 'Pfirsich.svg', 'Pflaumen.svg',
  'Trauben.svg', 'Trockenobst.svg', 'Wassermelone.svg', 'Zitrone.svg'
];

for (const file of expectedFruits) {
  const fullPath = path.join(iconsDir, file);
  assert.ok(fs.existsSync(fullPath), `Missing fruit SVG: ${file}`);
  const svg = fs.readFileSync(fullPath, 'utf8');
  assert.ok(svg.includes('viewBox="0 0 64 64"'), `${file} must have 64x64 viewBox`);
  assert.ok(!svg.includes('currentColor'), `${file} must NOT use currentColor`);
  assert.ok(svg.includes('fill="#'), `${file} must contain multi-color hex fills`);
}

// 1b. All 39 Batch 2A vegetable & 10 Batch 2B herb SVGs exist verbatim with multi-color fills
const expectedBatch2 = [
  'Artischocken.svg', 'Aubergine.svg', 'Blumenkohl.svg', 'Bohnen.svg',
  'Brokkoli.svg', 'Champignons.svg', 'Cherrytomaten.svg', 'Chili.svg',
  'Erbsen.svg', 'Fenchel.svg', 'Fruehlingszwiebeln.svg', 'Gemuese.svg',
  'Gemuese gefroren.svg', 'Gurke.svg', 'Ingwer.svg', 'Karotten.svg',
  'Kartoffeln.svg', 'Knoblauch.svg', 'Kohl.svg', 'Kohlrabi.svg',
  'Kuerbis.svg', 'Lauch.svg', 'Mais.svg', 'Oliven.svg',
  'Paprika.svg', 'Pilze.svg', 'Radieschen.svg', 'Rhabarber.svg',
  'Roemersalat.svg', 'Rote Bete.svg', 'Rucola.svg', 'Salat.svg',
  'Sellerie.svg', 'Spargel.svg', 'Spinat.svg', 'Suesskartoffeln.svg',
  'Tomaten.svg', 'Zucchini.svg', 'Zwiebeln.svg',
  'Basilikum.svg', 'Koriander.svg', 'Kraeuter.svg', 'Oregano.svg',
  'Petersilie.svg', 'Pfefferminze.svg', 'Rosmarin.svg', 'Salbei.svg',
  'Schnittlauch.svg', 'Thymian.svg'
];
assert.strictEqual(expectedBatch2.length, 49);

for (const file of expectedBatch2) {
  const fullPath = path.join(iconsDir, file);
  assert.ok(fs.existsSync(fullPath), `Missing Batch 2 SVG: ${file}`);
  const svg = fs.readFileSync(fullPath, 'utf8');
  assert.ok(svg.includes('viewBox="0 0 64 64"'), `${file} must have 64x64 viewBox`);
  assert.ok(!svg.includes('currentColor'), `${file} must NOT use currentColor`);
  assert.ok(svg.includes('fill="#') || svg.includes('stroke="#'), `${file} must contain multi-color hex fills/strokes`);
}

// 2. All 29 alphabet fallback SVGs (a-z + ae/oe/ue) exist with multi-color fills
const expectedLetters = [
  ...'abcdefghijklmnopqrstuvwxyz'.split('').map(ch => `${ch}.svg`),
  'ae.svg', 'oe.svg', 'ue.svg'
];
assert.strictEqual(expectedLetters.length, 29);

for (const file of expectedLetters) {
  const fullPath = path.join(lettersDir, file);
  assert.ok(fs.existsSync(fullPath), `Missing letter fallback SVG: letters/${file}`);
  const svg = fs.readFileSync(fullPath, 'utf8');
  assert.ok(svg.includes('viewBox="0 0 64 64"'), `letters/${file} must have 64x64 viewBox`);
  assert.ok(!svg.includes('currentColor'), `letters/${file} must NOT use currentColor`);
  assert.ok(svg.includes('clipPath'), `letters/${file} must preserve paper-cut clipPath`);
}

// 3. Fruit, alphabet, umlaut & symbol resolution
assert.strictEqual(resolveItemIcon('Äpfel'), '/icons/Aepfel.svg');
assert.strictEqual(resolveItemIcon('Früchte'), '/icons/Fruechte.svg');
assert.strictEqual(resolveItemIcon('Passionsfrucht'), '/icons/Passionsfrucht.svg');
assert.strictEqual(resolveItemIcon('Rote Bete'), '/icons/Rote Bete.svg');
assert.strictEqual(resolveItemIcon('Gemüse gefroren'), '/icons/Gemuese gefroren.svg');
assert.strictEqual(resolveItemIcon('Kräuter'), '/icons/Kraeuter.svg');
assert.strictEqual(resolveItemIcon('Frühlingszwiebeln'), '/icons/Fruehlingszwiebeln.svg');
assert.strictEqual(resolveItemIcon('Süßkartoffeln'), '/icons/Suesskartoffeln.svg');
assert.strictEqual(resolveItemIcon('Römersalat'), '/icons/Roemersalat.svg');
assert.strictEqual(resolveItemIcon('Xylophon-Fantasieartikel'), '/icons/letters/x.svg');
assert.strictEqual(isLetterIcon(resolveItemIcon('Xylophon-Fantasieartikel')), true);
assert.strictEqual(resolveItemIcon('Ärmelschoner-Unbekannt'), '/icons/letters/ae.svg');
assert.strictEqual(resolveItemIcon('Öko-Unbekannt-Kerze'), '/icons/letters/oe.svg');
assert.strictEqual(resolveItemIcon('Überraschungsbox-Unbekannt'), '/icons/letters/ue.svg');
assert.strictEqual(resolveItemIcon('123 Spezialartikel'), '/icons/Allgemein.svg');
assert.strictEqual(resolveItemIcon('★ Sonderwunsch'), '/icons/Allgemein.svg');

// 4. CategoryIcon.vue must render all icons as full-color <img> without monochrome mask-image tinting
assert.ok(!categoryIconVue.includes('mask-image'), 'CategoryIcon.vue must not tint icons via mask-image');
assert.ok(!categoryIconVue.includes('item-icon-svg'), 'CategoryIcon.vue must not use masked div for letters');
assert.ok(categoryIconVue.includes('<img'), 'CategoryIcon.vue must render SVG icons via <img>');

console.log('All iconResolver & Nordic Paper-Cut SVG tests PASSED!');
