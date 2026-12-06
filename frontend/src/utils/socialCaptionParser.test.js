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
