import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  extractRecipeUrlFromInput,
  extractYouTubeVideoId,
  isTikTokUrl,
  isYouTubeHost,
  isYouTubeUrl,
  parseRecipeClientSide,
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

test('parseTextRecipe handles collapsed dash/asterisk bullets, mixed fractions, implicit prep cutoff, and servings false-positives (Linsen Dal)', () => {
  const linsenDalCaption =
    'Schnell, lecker, easy & perfekt als #mealprep  Hier mein Linsen Dal in nur 30 min  ' +
    '#linsensuppe #dal #healthyfood #familyfood  Zutaten: - 2 EL Kokosöl - 2 TL getrocknete Zwiebeln ' +
    '(geschmacklich super Alternative zu frischen Zwiebeln) - 1 TL getrockneter Knoblauch ' +
    '- 2-3 TL Ingwer gerieben - 1 TL Kurkuma - 1 1/2 TL Paprikapulver süß - 1 1/2 TL Curry ' +
    '- 400g rote Linsen - 1 L Gemüsebrühe - 400ml Kokosmilch (1 Dose) - 300ml passierte Tomaten ' +
    '- 2 TL Dattelrohmasse  - Salz & Pfeffer zum Abschmecken Zum Servieren: - Zitrone oder Limette  ' +
    '- Sesam - Petersilie oder Koriander - Joghurt oder Schmand - Reis, Fladenbrot, etc.  ' +
    'Zwiebeln, Knoblauch und Ingwer mit dem Kokosöl für ca. 1 Min unter rühren anschwitzen. ' +
    'Die restlichen Gewürze ein paar Sek. anrösten und die Linsen (unter kaltem Wasser abgespült) ' +
    'dazugeben, gut unterheben und mit der Gemüsebrühe ablöschen. Zugedeckt für 10 Min leicht köcheln lassen. ' +
    'Kokosmilch & Tomaten unterheben und weitere 5-10 Min köcheln bis die Linsen durch sind. ' +
    'Mit Salz & Pfeffer abschmecken.  Servieren und schmecken lassen. Man fügt Pfeffer hinzu, ' +
    'weil schwarzer Pfeffer die Aufnahme von Kurkuma im Körper um das Bis zu 2000-fache steigert ' +
    '* Das Problem bei Kurkuma: ... * Etwas Fett dazugeben: Curcumin ist fettlöslich. ' +
    'Um die Aufnahme perfekt zu machen, solltest du das Gericht immer mit etwas gesundem Fett ' +
    '(wie Olivenöl, Kokosöl oder Ghee) zubereiten.';

  const res = parseTextRecipe(linsenDalCaption);
  assert.equal(res.servings, 4); // Must NOT pick up "für ca. 1 Min" or "für 10 Min"

  const byName = new Map(res.ingredients.map(i => [i.name.toLowerCase(), i]));
  assert.equal(byName.get('kokosöl')?.recipe_quantity, 2);
  assert.equal(byName.get('kokosöl')?.unit, 'EL');
  assert.equal(byName.get('zwiebeln')?.recipe_quantity, 2);
  assert.equal(byName.get('knoblauch')?.recipe_quantity, 1);
  assert.equal(byName.get('ingwer')?.recipe_quantity, 3);
  assert.equal(byName.get('kurkuma')?.recipe_quantity, 1);
  assert.equal(byName.get('paprikapulver')?.recipe_quantity, 1.5);
  assert.equal(byName.get('paprikapulver')?.unit, 'TL');
  assert.equal(byName.get('currypulver')?.recipe_quantity, 1.5);
  assert.equal(byName.get('currypulver')?.unit, 'TL');
  assert.equal(byName.get('linsen')?.recipe_quantity, 400);
  assert.equal(byName.get('gemüsebrühe')?.recipe_quantity, 1);
  assert.equal(byName.get('gemüsebrühe')?.unit, 'l');
  assert.equal(byName.get('kokosmilch')?.recipe_quantity, 400);
  assert.equal(byName.get('passierte tomaten')?.recipe_quantity, 300);
  assert.equal(byName.get('dattelrohmasse')?.recipe_quantity, 2);
  assert.ok(byName.has('salz'));
  assert.ok(byName.has('pfeffer'));
  assert.ok(byName.has('zitronen'));
  assert.ok(byName.has('petersilie'));
  assert.ok(byName.has('joghurt'));
  assert.ok(byName.has('reis'));
  assert.ok(byName.has('fladenbrot'));

  const joined = [...byName.keys()].join(' | ');
  for (const forbidden of ['mett', 'olivenöl', 'ghee', 'wasser', 'curcumin', 'problem', '2000', 'anschwitzen']) {
    assert.equal(joined.includes(forbidden), false, `Did not expect '${forbidden}' in ${joined}`);
  }

  const unicodeMixed = parseTextRecipe('Zutaten: 1 ½ TL Zucker');
  assert.equal(unicodeMixed.ingredients[0]?.recipe_quantity, 1.5);
  assert.equal(unicodeMixed.ingredients[0]?.unit, 'TL');
});

test('extractRecipeUrlFromInput, extractYouTubeVideoId, and isYouTubeUrl handle all YouTube formats and reject spoofs', () => {
  const valid = [
    ['https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'dQw4w9WgXcQ'],
    ['https://www.youtube.com/shorts/AbCdEfGhIjK?feature=share', 'AbCdEfGhIjK'],
    ['https://m.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123&t=12s', 'dQw4w9WgXcQ'],
    ['https://youtu.be/XyZ_1234-ab?si=tracking99', 'XyZ_1234-ab'],
    ['https://www.youtube.com/embed/dQw4w9WgXcQ', 'dQw4w9WgXcQ'],
    ['https://www.youtube.com/live/dQw4w9WgXcQ?si=live', 'dQw4w9WgXcQ'],
    ['Mega Rezept! https://youtu.be/XyZ_1234-ab?si=share #orzo', 'XyZ_1234-ab'],
    ['youtube.com/shorts/ShortVid_12', 'ShortVid_12'],
    ['youtu.be/dQw4w9WgXcQ', 'dQw4w9WgXcQ'],
  ];

  for (const [input, expectedId] of valid) {
    assert.equal(isYouTubeUrl(input), true, `Expected YouTube URL for ${input}`);
    assert.equal(extractYouTubeVideoId(input), expectedId, `Expected ID ${expectedId} for ${input}`);
  }

  assert.equal(isYouTubeHost('music.youtube.com'), true);
  assert.equal(isYouTubeHost('youtube-nocookie.com'), true);
  assert.equal(isYouTubeHost('evil-youtube.com'), false);

  assert.equal(isYouTubeUrl('https://youtube.com.attacker.org/watch?v=dQw4w9WgXcQ'), false);
  assert.equal(isYouTubeUrl('https://www.youtube.com/@kochkanal'), false);
  assert.equal(isYouTubeUrl('https://www.youtube.com/watch?v=short'), false);
  assert.equal(isYouTubeUrl('https://vm.tiktok.com/ZGeAbc123/'), false);
  assert.equal(isTikTokUrl('https://www.youtube.com/shorts/AbCdEfGhIjK'), false);
});

test('parseTextRecipe accurately parses Orzo Hähnchen Pfanne with servings header, branded blends, and alternatives', () => {
  const orzoCaption = `Teil 4 | Kinderrezepte

Anzeige - eigene Gewürze

Orzo Hähnchen Pfanne #kinderrezepte #onepot

Zutaten 4 Personen:
✳️2 Zwiebeln
✳️2 Knoblauchzehen
✳️500g Hähnchen
✳️etwas Öl zum Anbraten
✳️Joe’s Wingman Buddy
✳️Joe’s Paprika Buddy
✳️Salz
alternativ: Hähnchengewürz, Paprikapulver und Salz
✳️3 EL Tomatenmark
✳️500 ml Rinderbrühe
✳️200 ml Schlagsahne
✳️350 g Orzo (Reisnudeln)
✳️Parmesan
✳️Blattspinat

Zubereitung:
Hähnchen anbraten, mit Brühe und Schlagsahne ablöschen und Orzo gar köcheln.`;

  const res = parseTextRecipe(orzoCaption);
  assert.equal(res.title, 'Orzo Hähnchen Pfanne');
  assert.equal(res.servings, 4);

  const regular = res.ingredients.filter(i => !i.is_alternative);
  const alternatives = res.ingredients.filter(i => i.is_alternative);
  const regMap = new Map(regular.map(i => [i.name.toLowerCase(), i]));
  const altMap = new Map(alternatives.map(i => [i.name.toLowerCase(), i]));

  assert.equal(regMap.get('zwiebeln')?.recipe_quantity, 2);
  assert.equal(regMap.get('knoblauch')?.recipe_quantity, 2);
  assert.equal(regMap.get('hähnchen')?.recipe_quantity, 500);
  assert.equal(regMap.get('hähnchen')?.unit, 'g');
  assert.ok(regMap.has('öl'));
  assert.equal(regMap.get('joe’s wingman buddy')?.category, 'Öle, Saucen & Gewürze');
  assert.equal(regMap.get('joe’s paprika buddy')?.category, 'Öle, Saucen & Gewürze');
  assert.equal(regMap.has('paprika'), false);
  assert.equal(regMap.get('salz')?.selected, false);
  assert.equal(regMap.get('tomatenmark')?.recipe_quantity, 3);
  assert.equal(regMap.get('tomatenmark')?.unit, 'EL');
  assert.equal(regMap.get('rinderbrühe')?.recipe_quantity, 500);
  assert.equal(regMap.get('rinderbrühe')?.unit, 'ml');
  assert.equal(regMap.get('rinderbrühe')?.category, 'Öle, Saucen & Gewürze');
  assert.equal(regMap.get('schlagsahne')?.recipe_quantity, 200);
  assert.equal(regMap.get('schlagsahne')?.category, 'Kühlregal & Molkerei');
  assert.ok(regular.some(i => (i.name.toLowerCase().includes('orzo') || i.name.toLowerCase().includes('nudel')) && i.recipe_quantity === 350));
  assert.ok(regMap.has('parmesan'));
  assert.ok(regMap.has('spinat') || regMap.has('blattspinat'));

  for (const altKey of ['hähnchengewürz', 'paprikapulver', 'salz']) {
    const item = altMap.get(altKey);
    assert.ok(item, `Expected alternative '${altKey}'`);
    assert.equal(item.selected, false);
    assert.equal(item.is_alternative, true);
    assert.ok((item.tags || []).includes('Alternative'));
  }

  const allLower = res.ingredients.map(i => i.name.toLowerCase()).join(' | ');
  for (const forbidden of ['4 personen', 'teil 4', 'kinderrezepte', 'anzeige', 'eigene gewürze', 'zubereitung', 'anbraten']) {
    assert.equal(allLower.includes(forbidden), false, `Did not expect '${forbidden}' in ${allLower}`);
  }
  assert.ok(res.ingredients.every(i => i.name.trim() !== '4'));

  // Inline servings variants & oder alternativ
  const altVariant = parseTextRecipe('Auflauf\nZutaten (2 Pers.):\n- 300 g Nudeln\noder alternativ: Reis & Couscous');
  assert.equal(altVariant.servings, 2);
  const altItems = altVariant.ingredients.filter(i => i.is_alternative);
  assert.equal(altItems.length, 2);
  assert.ok(altItems.every(i => i.selected === false && (i.tags || []).includes('Alternative')));
});

test('parseRecipeClientSide defers YouTube URLs to server and RecipeImportModal includes YouTube UI affordances', async () => {
  await assert.rejects(
    () => parseRecipeClientSide('https://www.youtube.com/shorts/AbCdEfGhIjK'),
    (err) => err?.code === 'blocked_or_unavailable'
  );

  const here = path.dirname(fileURLToPath(import.meta.url));
  const modalSrc = fs.readFileSync(path.join(here, '../components/RecipeImportModal.vue'), 'utf-8');
  assert.ok(modalSrc.includes('YouTube-Beschreibung wird ausgelesen...'));
  assert.ok(modalSrc.includes('alternative-pill'));
  assert.ok(modalSrc.includes('isYouTubeUrl'));
  assert.ok(modalSrc.includes('Chefkoch, TikTok, YouTube'));
  for (const emoji of ['✅', '⚠️', '❌', '🎬']) {
    assert.equal(modalSrc.includes(emoji), false, `RecipeImportModal.vue must not use emoji ${emoji}`);
  }
});
