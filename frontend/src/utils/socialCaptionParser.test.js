import test from 'node:test';
import assert from 'node:assert/strict';
import {
  extractRecipeUrlFromInput,
  isTikTokUrl,
  parseTextRecipe
} from './clientRecipeParser.js';

test('extractRecipeUrlFromInput and isTikTokUrl recognize standard, photo, short links, and share text', () => {
  assert.equal(
    extractRecipeUrlFromInput('Schau dir das mal an! https://vm.tiktok.com/ZGeAbc123/, #pasta'),
    'https://vm.tiktok.com/ZGeAbc123/'
  );
  assert.equal(isTikTokUrl('Schau dir das mal an! https://vm.tiktok.com/ZGeAbc123/, #pasta'), true);
  assert.equal(isTikTokUrl('https://vt.tiktok.com/ZSxy123/'), true);
  assert.equal(isTikTokUrl('https://www.tiktok.com/@chef/photo/7345678901234567890'), true);
  assert.equal(isTikTokUrl('https://m.tiktok.com/v/7345678901234567890.html'), true);
  assert.equal(isTikTokUrl('www.tiktok.com/t/ZT8xyz/'), true);

  assert.equal(isTikTokUrl('https://tiktok.com.attacker.org/@chef/video/1'), false);
  assert.equal(isTikTokUrl('https://www.chefkoch.de/rezepte/12345/pasta.html'), false);
});

test('parseTextRecipe cleanly parses copied TikTok comment with hashtags, emojis, sections, decimals, and prose filtering', () => {
  const commentText = `
    Schnelle Ofen-Pasta 😍🍅
    Das müsst ihr unbedingt probieren! Link in Bio #pasta #fyp @foodie

    Zutaten (für 2 Portionen):
    • 250 g Pasta
    • 0,5 kg Tomaten
    • ½ Zitrone
    • Olivenöl
    • Knoblauch
    • frischer Basilikum
    • Salz & Pfeffer

    Zubereitung:
    1. Alles in eine Auflaufform geben und 25 Minuten bei 200 Grad backen.
    2. Nudeln kochen, verrühren und sofort servieren!
  `;

  const res = parseTextRecipe(commentText);
  assert.equal(res.servings, 2);
  assert.ok(res.title.includes('Ofen-Pasta'), `Expected clean title, got ${res.title}`);

  const names = res.ingredients.map(i => i.name.toLowerCase());
  assert.ok(names.some(n => n.includes('pasta') || n.includes('nudel')));
  assert.ok(names.some(n => n.includes('tomaten')));
  assert.ok(names.some(n => n.includes('zitrone')));
  assert.ok(names.some(n => n.includes('olivenöl')));
  assert.ok(names.some(n => n.includes('knoblauch')));
  assert.ok(names.some(n => n.includes('basilikum')));
  assert.ok(names.includes('salz'));
  assert.ok(names.includes('pfeffer'));

  const tom = res.ingredients.find(i => i.name.toLowerCase().includes('tomaten'));
  assert.equal(tom.recipe_quantity, 0.5);
  assert.equal(tom.unit, 'kg');

  const joined = names.join(' | ');
  for (const forbidden of ['link', 'bio', 'fyp', 'backen', 'grad', 'servieren', 'auflaufform']) {
    assert.equal(joined.includes(forbidden), false, `Did not expect '${forbidden}' in ${joined}`);
  }
});

test('parseTextRecipe handles collapsed single-line TikTok caption with inline headers, en-dash ranges, and keycap emojis', () => {
  const collapsedCaption =
    'Schmorbraten mit Nudeln ' +
    'Portionen: ca. 5–6 Personen ' +
    'Zeit: ca. 4 Stunden ' +
    'Schwierigkeit: Einfach ' +
    'Zutaten ' +
    '1 kg Rindfleisch (z. B. Rinderschulter) ' +
    '4-5 mittelgroße Zwiebeln ' +
    '1–2 Karotten ' +
    '2–3 Knoblauchzehen ' +
    '800 ml Rinderbrühe oder Gemüsebrühe ' +
    '400 g Nudeln nach Wahl ' +
    '2 EL Schmalz zum Anbraten ' +
    '150–200 g Schmand zum Servieren ' +
    'Salz und Pfeffer ' +
    'Etwas Wasser nach Bedarf ' +
    'Zubereitung ' +
    'Hallo meine Schönen! Wolgadeutscher Tipp: Fleisch anbraten.';

  const res = parseTextRecipe(collapsedCaption);
  assert.equal(res.title, 'Schmorbraten mit Nudeln');
  assert.equal(res.servings, 6);

  const byName = new Map(res.ingredients.map(i => [i.name.toLowerCase(), i]));
  const hasName = (substr) => [...byName.keys()].some(k => k.includes(substr));

  assert.ok(hasName('rind'), `Expected Rindfleisch/Rindergulasch in ${[...byName.keys()]}`);

  const zwiebeln = res.ingredients.find(i => i.name.toLowerCase().includes('zwiebel'));
  assert.equal(zwiebeln?.quantity, 5);

  const karotten = res.ingredients.find(i => i.name.toLowerCase().includes('karott') || i.name.toLowerCase().includes('möhre'));
  assert.equal(karotten?.quantity, 2);

  const knoblauch = res.ingredients.find(i => i.name.toLowerCase().includes('knoblauch'));
  assert.equal(knoblauch?.recipe_quantity, 3);

  const bruehe = res.ingredients.find(i => i.name.toLowerCase().includes('brühe'));
  assert.equal(bruehe?.recipe_quantity, 800);
  assert.equal(bruehe?.unit, 'ml');

  const nudeln = res.ingredients.find(i => i.name.toLowerCase().includes('nudel'));
  assert.equal(nudeln?.recipe_quantity, 400);
  assert.equal(nudeln?.unit, 'g');

  const schmalz = res.ingredients.find(i => i.name.toLowerCase().includes('schmalz'));
  assert.equal(schmalz?.recipe_quantity, 2);
  assert.equal(schmalz?.unit, 'EL');

  const schmand = res.ingredients.find(i => i.name.toLowerCase().includes('schmand'));
  assert.equal(schmand?.recipe_quantity, 200);
  assert.equal(schmand?.unit, 'g');

  assert.ok(hasName('salz'));
  assert.ok(hasName('pfeffer'));

  const joined = [...byName.keys()].join(' | ');
  for (const forbidden of ['zubereitung', 'hallo', 'wolgadeutscher', 'tipp', 'schwierigkeit']) {
    assert.equal(joined.includes(forbidden), false, `Did not expect '${forbidden}' in ${joined}`);
  }

  const keycapCaption = 'Schnelle Pasta Portionen: 2–3 Personen Zutaten 1️⃣ 200 g Pasta 2️⃣ 1–2 Tomaten 3️⃣ 150 g Mozzarella';
  const keycapRes = parseTextRecipe(keycapCaption);
  assert.equal(keycapRes.servings, 3);
  assert.equal(keycapRes.title, 'Schnelle Pasta');
  const kNames = keycapRes.ingredients.map(i => i.name.toLowerCase());
  assert.ok(kNames.some(n => n.includes('pasta') || n.includes('nudel')));
  assert.ok(kNames.some(n => n.includes('tomaten')));
  assert.ok(kNames.some(n => n.includes('mozzarella')));
});
