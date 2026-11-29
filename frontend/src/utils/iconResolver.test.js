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

// 1c. All 22 Meat/Cold-Cut + 7 Fish/Seafood + 14 Bakery/Pastry Batch 3 SVGs (43 total)
const expectedBatch3 = [
  'Aufschnitt.svg', 'Bratwurst.svg', 'Chicken Wings.svg', 'Fleisch.svg',
  'fleisch_allgemein.svg', 'Frankfurter.svg', 'Hackfleisch.svg', 'Haehnchen.svg',
  'Haehnchenbrust.svg', 'Kalbfleisch.svg', 'Lamm.svg', 'Mettigel.svg',
  'Rindergeschnetzeltes.svg', 'Rindfleisch.svg', 'Rohschinken.svg', 'Salami.svg',
  'Schinken.svg', 'Schnitzel.svg', 'Schweinefleisch.svg', 'Speck.svg',
  'Steak.svg', 'Wurst.svg',
  'Fisch.svg', 'Fischstaebchen.svg', 'Garnelen.svg', 'Lachs.svg',
  'Muscheln.svg', 'Sardellen.svg', 'Thunfisch.svg',
  'Baguette.svg', 'Blaetterteig.svg', 'Brezeln.svg', 'Broetchen.svg',
  'Brot.svg', 'Croissant.svg', 'Knaeckebrot.svg', 'Kuchen.svg',
  'Lebkuchen.svg', 'Muffins.svg', 'Pizzateig.svg', 'Toast.svg',
  'Torte.svg', 'Waffeln.svg'
];
assert.strictEqual(expectedBatch3.length, 43);

for (const file of expectedBatch3) {
  const fullPath = path.join(iconsDir, file);
  assert.ok(fs.existsSync(fullPath), `Missing Batch 3 SVG: ${file}`);
  const svg = fs.readFileSync(fullPath, 'utf8');
  assert.ok(svg.includes('viewBox="0 0 64 64"'), `${file} must have 64x64 viewBox`);
  assert.ok(!svg.includes('currentColor'), `${file} must NOT use currentColor`);
  assert.ok(svg.includes('fill="#') || svg.includes('stroke="#'), `${file} must contain multi-color hex fills/strokes`);
}

// 1d. All 17 Dairy/Eggs + 13 Cheese + 10 Frozen/Ready-Meal Batch 4 SVGs (40 total)
const expectedBatch4 = [
  'Butter.svg', 'Creme fraiche.svg', 'Dessert.svg', 'Eier.svg',
  'Joghurt.svg', 'Kokosmilch.svg', 'Kraeuterbutter.svg', 'Margarine.svg',
  'Mascarpone.svg', 'Milch.svg', 'Pudding.svg', 'Quark.svg',
  'Sahne.svg', 'Saure Sahne.svg', 'Soya Milch.svg', 'Tofu.svg',
  'Vanille Sauce.svg',
  'Blauschimmelkaese.svg', 'Burrata.svg', 'Feta.svg', 'Fondue.svg',
  'Frischkaese.svg', 'Gorgonzola.svg', 'Huettenkaese.svg', 'Kaese.svg',
  'Mozzarella.svg', 'Parmesan.svg', 'Raclette.svg', 'Reibkaese.svg',
  'Ricotta.svg',
  'Eis.svg', 'Gemuese gefroren.svg', 'Lasagne.svg', 'Pizza.svg',
  'Pommes Frites.svg', 'Suppe.svg', 'Chinese To Go.svg', 'Indian To Go.svg',
  'Italian To Go.svg', 'Thai To Go.svg'
];
assert.strictEqual(expectedBatch4.length, 40);

for (const file of expectedBatch4) {
  const fullPath = path.join(iconsDir, file);
  assert.ok(fs.existsSync(fullPath), `Missing Batch 4 SVG: ${file}`);
  const svg = fs.readFileSync(fullPath, 'utf8');
  assert.ok(svg.includes('viewBox="0 0 64 64"'), `${file} must have 64x64 viewBox`);
  assert.ok(!svg.includes('currentColor'), `${file} must NOT use currentColor`);
  assert.ok(svg.includes('fill="#') || svg.includes('stroke="#'), `${file} must contain multi-color hex fills/strokes`);
}

// 1e. All 57 Pantry Batch 5 SVGs (16 Pasta/Rice/Grains + 21 Sauces/Oils/Jars + 20 Baking/Spices/Spreads)
const expectedBatch5 = [
  'Basmatireis.svg', 'Corn Flakes.svg', 'Couscous.svg', 'Gnocchi.svg',
  'Griess.svg', 'Haferflocken.svg', 'Kartoffelpueree.svg', 'Kichererbsen.svg',
  'Knoedel.svg', 'Linsen.svg', 'Muesli.svg', 'Nudeln.svg',
  'Penne.svg', 'Reis.svg', 'Risottoreis.svg', 'Spaghetti.svg',
  'Apfelmus.svg', 'Balsamico.svg', 'BBQ Sauce.svg', 'Bratensauce.svg',
  'Dip.svg', 'Dosentomaten.svg', 'Essig.svg', 'getrocknete Tomaten.svg',
  'Gewuerzgurken.svg', 'Ketchup.svg', 'Mayonnaise.svg', 'Oel.svg',
  'Olivenoel.svg', 'Pasta Sauce.svg', 'Preiselbeer Sauce.svg', 'Salatsauce.svg',
  'Senf.svg', 'Silberzwiebeln.svg', 'Soyasauce.svg', 'Tomatenmark.svg',
  'Tomatensauce.svg',
  'Ahornsirup.svg', 'Backpulver.svg', 'Bouillon.svg', 'Gelee.svg',
  'Hefe.svg', 'Honig.svg', 'Mandelmus.svg', 'Marmelade.svg',
  'Mehl.svg', 'Nougatcreme.svg', 'Nutella.svg', 'Paniermehl.svg',
  'Paprikapulver.svg', 'Pfefferkoerner.svg', 'Puderzucker.svg', 'Salz.svg',
  'Speisestaerke.svg', 'Vanillezucker.svg', 'Zimt.svg', 'Zucker.svg'
];
assert.strictEqual(expectedBatch5.length, 57);

for (const file of expectedBatch5) {
  const fullPath = path.join(iconsDir, file);
  assert.ok(fs.existsSync(fullPath), `Missing Batch 5 SVG: ${file}`);
  const svg = fs.readFileSync(fullPath, 'utf8');
  assert.ok(svg.includes('viewBox="0 0 64 64"'), `${file} must have 64x64 viewBox`);
  assert.ok(!svg.includes('currentColor'), `${file} must NOT use currentColor`);
  assert.ok(svg.includes('fill="#') || svg.includes('stroke="#'), `${file} must contain multi-color hex fills/strokes`);
}

// 1f. All 47 Drinks, Alcohol, Snacks, Sweets & Nuts Batch 6 SVGs
const expectedBatch6 = [
  'Apfelsaft.svg', 'Cola.svg', 'Cola Light.svg', 'Eistee.svg',
  'Energy Drink.svg', 'Fruchtsaft.svg', 'Getraenke.svg', 'Getraenke_allgemein.svg',
  'Kaffee.svg', 'Kakao.svg', 'Light Limonade.svg', 'Limonade.svg',
  'Mineralwasser.svg', 'Orangensaft.svg', 'Sirup.svg', 'Smoothie.svg',
  'Sportgetraenk.svg', 'Tee.svg', 'Tonic Water.svg', 'Wasser.svg',
  'Bier.svg', 'Champagner.svg', 'Gin.svg', 'Prosecco.svg',
  'Rotwein.svg', 'Rum.svg', 'Schnaps.svg', 'Vodka.svg',
  'Weisswein.svg', 'Whisky.svg',
  'Erdnuesse.svg', 'Getreideriegel.svg', 'Haselnuesse.svg', 'Kaugummi.svg',
  'Kekse.svg', 'Mandeln.svg', 'Nuesse.svg', 'Pinienkerne.svg',
  'Pommes Chips.svg', 'Pop Corn.svg', 'Salzstangen.svg', 'Schokolade.svg',
  'Snacks.svg', 'snacks_allgemein.svg', 'Suessigkeiten.svg', 'Tortilla Chips.svg',
  'Walnuesse.svg'
];
assert.strictEqual(expectedBatch6.length, 47);

for (const file of expectedBatch6) {
  const fullPath = path.join(iconsDir, file);
  assert.ok(fs.existsSync(fullPath), `Missing Batch 6 SVG: ${file}`);
  const svg = fs.readFileSync(fullPath, 'utf8');
  assert.ok(svg.includes('viewBox="0 0 64 64"'), `${file} must have 64x64 viewBox`);
  assert.ok(!svg.includes('currentColor'), `${file} must NOT use currentColor`);
  assert.ok(svg.includes('fill="#') || svg.includes('stroke="#'), `${file} must contain multi-color hex fills/strokes`);
}

// 1g. All 37 Body/Hair/Oral, Cosmetics/Hygiene/Baby & Medicine/Protection Batch 7 SVGs
const expectedBatch7 = [
  'Bodylotion.svg', 'Conditioner.svg', 'Deo.svg', 'Duschmittel.svg',
  'Gesichtscreme.svg', 'Haargel.svg', 'Haarspray.svg', 'Handcreme.svg',
  'Mundspuelung.svg', 'Rasierer.svg', 'Rasierklingen.svg', 'Rasierschaum.svg',
  'Seife.svg', 'Shampoo.svg', 'Zahnbuersten.svg', 'Zahnpasta.svg',
  'Zahnseide.svg',
  'Babynahrung.svg', 'Binden.svg', 'Feuchttuecher.svg', 'Kosmetiktuecher.svg',
  'Lippenbalsam.svg', 'Makeup Entferner.svg', 'Nagellack.svg', 'Nagellackentferner.svg',
  'Sonnencreme.svg', 'Tampons.svg', 'Taschentuecher.svg', 'Wattepads.svg',
  'Wattestaebchen.svg', 'Windeln.svg',
  'Insektenschutzmittel.svg', 'Kondome.svg', 'Linsenmittel.svg', 'Pflaster.svg',
  'Schmerzmittel.svg', 'Vitamine.svg'
];
assert.strictEqual(expectedBatch7.length, 37);

for (const file of expectedBatch7) {
  const fullPath = path.join(iconsDir, file);
  assert.ok(fs.existsSync(fullPath), `Missing Batch 7 SVG: ${file}`);
  const svg = fs.readFileSync(fullPath, 'utf8');
  assert.ok(svg.includes('viewBox="0 0 64 64"'), `${file} must have 64x64 viewBox`);
  assert.ok(!svg.includes('currentColor'), `${file} must NOT use currentColor`);
  assert.ok(svg.includes('fill="#') || svg.includes('stroke="#'), `${file} must contain multi-color hex fills/strokes`);
}

const expectedBatch8 = [
  'Alufolie.svg', 'Backpapier.svg', 'Badreiniger.svg', 'Frischhaltefolie.svg',
  'Geschirrglanz.svg', 'Geschirrsalz.svg', 'Geschirrtabs.svg', 'Glasreiniger.svg',
  'Haushaltspapier.svg', 'Muellbeutel.svg', 'Putzmittel.svg', 'Schwamm.svg',
  'Servietten.svg', 'Spuelmittel.svg', 'Strohhalme.svg', 'Toepfe.svg',
  'Waschmittel.svg', 'WC Reiniger.svg', 'Weichspueler.svg', 'Zahnstocher.svg',
  'Batterien.svg', 'Blumen.svg', 'Blumenerde.svg', 'Duenger.svg',
  'Gartenwerkzeug.svg', 'Giesskanne.svg', 'Gluehbirne.svg', 'Grill.svg',
  'Holzkohle.svg', 'Naegel.svg', 'Pflanzen.svg', 'Pinsel.svg',
  'Propangas.svg', 'Rasenmaeher.svg', 'Samen.svg', 'Schrauben.svg',
  'Sonnenschirm.svg', 'Fischfutter.svg', 'Hundefutter.svg', 'Hundesnack.svg',
  'Katzenfutter.svg', 'Katzensnack.svg', 'Katzenstreu.svg', 'Vogelfutter.svg',
  'Allgemein.svg', 'Briefmarken.svg', 'Geschenk.svg', 'Geschenkpapier.svg',
  'Kerzen.svg', 'Streichhoelzer.svg', 'Zigaretten.svg',
];

for (const file of expectedBatch8) {
  const fullPath = path.join(iconsDir, file);
  assert.ok(fs.existsSync(fullPath), `Missing Batch 8 SVG: ${file}`);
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
assert.strictEqual(resolveItemIcon('Chicken Wings'), '/icons/Chicken Wings.svg');
assert.strictEqual(resolveItemIcon('Hähnchen'), '/icons/Haehnchen.svg');
assert.strictEqual(resolveItemIcon('Hähnchenbrust'), '/icons/Haehnchenbrust.svg');
assert.strictEqual(resolveItemIcon('Fischstäbchen'), '/icons/Fischstaebchen.svg');
assert.strictEqual(resolveItemIcon('Blätterteig'), '/icons/Blaetterteig.svg');
assert.strictEqual(resolveItemIcon('Brötchen'), '/icons/Broetchen.svg');
assert.strictEqual(resolveItemIcon('Knäckebrot'), '/icons/Knaeckebrot.svg');
assert.strictEqual(resolveItemIcon('Kräuterbutter'), '/icons/Kraeuterbutter.svg');
assert.strictEqual(resolveItemIcon('Saure Sahne'), '/icons/Saure Sahne.svg');
assert.strictEqual(resolveItemIcon('Soya Milch'), '/icons/Soya Milch.svg');
assert.strictEqual(resolveItemIcon('Vanille Sauce'), '/icons/Vanille Sauce.svg');
assert.strictEqual(resolveItemIcon('Blauschimmelkäse'), '/icons/Blauschimmelkaese.svg');
assert.strictEqual(resolveItemIcon('Frischkäse'), '/icons/Frischkaese.svg');
assert.strictEqual(resolveItemIcon('Hüttenkäse'), '/icons/Huettenkaese.svg');
assert.strictEqual(resolveItemIcon('Käse'), '/icons/Kaese.svg');
assert.strictEqual(resolveItemIcon('Reibkäse'), '/icons/Reibkaese.svg');
assert.strictEqual(resolveItemIcon('Pommes Frites'), '/icons/Pommes Frites.svg');
assert.strictEqual(resolveItemIcon('Chinese To Go'), '/icons/Chinese To Go.svg');
assert.strictEqual(resolveItemIcon('Thai To Go'), '/icons/Thai To Go.svg');
assert.strictEqual(resolveItemIcon('Corn Flakes'), '/icons/Corn Flakes.svg');
assert.strictEqual(resolveItemIcon('Kartoffelpüree'), '/icons/Kartoffelpueree.svg');
assert.strictEqual(resolveItemIcon('Knödel'), '/icons/Knoedel.svg');
assert.strictEqual(resolveItemIcon('Müsli'), '/icons/Muesli.svg');
assert.strictEqual(resolveItemIcon('BBQ Sauce'), '/icons/BBQ Sauce.svg');
assert.strictEqual(resolveItemIcon('getrocknete Tomaten'), '/icons/getrocknete Tomaten.svg');
assert.strictEqual(resolveItemIcon('Gewürzgurken'), '/icons/Gewuerzgurken.svg');
assert.strictEqual(resolveItemIcon('Öl'), '/icons/Oel.svg');
assert.strictEqual(resolveItemIcon('Olivenöl'), '/icons/Olivenoel.svg');
assert.strictEqual(resolveItemIcon('Pasta Sauce'), '/icons/Pasta Sauce.svg');
assert.strictEqual(resolveItemIcon('Preiselbeer Sauce'), '/icons/Preiselbeer Sauce.svg');
assert.strictEqual(resolveItemIcon('Pfefferkörner'), '/icons/Pfefferkoerner.svg');
assert.strictEqual(resolveItemIcon('Speisestärke'), '/icons/Speisestaerke.svg');
assert.strictEqual(resolveItemIcon('Cola Light'), '/icons/Cola Light.svg');
assert.strictEqual(resolveItemIcon('Energy Drink'), '/icons/Energy Drink.svg');
assert.strictEqual(resolveItemIcon('Getränke'), '/icons/Getraenke.svg');
assert.strictEqual(resolveItemIcon('Light Limonade'), '/icons/Light Limonade.svg');
assert.strictEqual(resolveItemIcon('Sportgetränk'), '/icons/Sportgetraenk.svg');
assert.strictEqual(resolveItemIcon('Tonic Water'), '/icons/Tonic Water.svg');
assert.strictEqual(resolveItemIcon('Weißwein'), '/icons/Weisswein.svg');
assert.strictEqual(resolveItemIcon('Erdnüsse'), '/icons/Erdnuesse.svg');
assert.strictEqual(resolveItemIcon('Haselnüsse'), '/icons/Haselnuesse.svg');
assert.strictEqual(resolveItemIcon('Nüsse'), '/icons/Nuesse.svg');
assert.strictEqual(resolveItemIcon('Pommes Chips'), '/icons/Pommes Chips.svg');
assert.strictEqual(resolveItemIcon('Pop Corn'), '/icons/Pop Corn.svg');
assert.strictEqual(resolveItemIcon('Süßigkeiten'), '/icons/Suessigkeiten.svg');
assert.strictEqual(resolveItemIcon('Tortilla Chips'), '/icons/Tortilla Chips.svg');
assert.strictEqual(resolveItemIcon('Walnüsse'), '/icons/Walnuesse.svg');
assert.strictEqual(resolveItemIcon('Mundspülung'), '/icons/Mundspuelung.svg');
assert.strictEqual(resolveItemIcon('Zahnbürsten'), '/icons/Zahnbuersten.svg');
assert.strictEqual(resolveItemIcon('Feuchttücher'), '/icons/Feuchttuecher.svg');
assert.strictEqual(resolveItemIcon('Kosmetiktücher'), '/icons/Kosmetiktuecher.svg');
assert.strictEqual(resolveItemIcon('Makeup Entferner'), '/icons/Makeup Entferner.svg');
assert.strictEqual(resolveItemIcon('Taschentücher'), '/icons/Taschentuecher.svg');
assert.strictEqual(resolveItemIcon('Wattestäbchen'), '/icons/Wattestaebchen.svg');
assert.strictEqual(resolveItemIcon('Müllbeutel'), '/icons/Muellbeutel.svg');
assert.strictEqual(resolveItemIcon('Spülmittel'), '/icons/Spuelmittel.svg');
assert.strictEqual(resolveItemIcon('Töpfe'), '/icons/Toepfe.svg');
assert.strictEqual(resolveItemIcon('WC Reiniger'), '/icons/WC Reiniger.svg');
assert.strictEqual(resolveItemIcon('Weichspüler'), '/icons/Weichspueler.svg');
assert.strictEqual(resolveItemIcon('Dünger'), '/icons/Duenger.svg');
assert.strictEqual(resolveItemIcon('Gießkanne'), '/icons/Giesskanne.svg');
assert.strictEqual(resolveItemIcon('Glühbirne'), '/icons/Gluehbirne.svg');
assert.strictEqual(resolveItemIcon('Nägel'), '/icons/Naegel.svg');
assert.strictEqual(resolveItemIcon('Rasenmäher'), '/icons/Rasenmaeher.svg');
assert.strictEqual(resolveItemIcon('Streichhölzer'), '/icons/Streichhoelzer.svg');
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
