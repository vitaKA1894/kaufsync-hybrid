const URL_IN_TEXT_RE = /https?:\/\/[^\s<>"'`]+/gi;
const BARE_TIKTOK_RE = /\b(?:(?:www|m|vm|vt|v)\.)?tiktok\.com\/[^\s<>"'`]+/i;

const KEYCAP_EMOJI_RE = /[0-9#*]\uFE0F?\u20E3/g;
const EMOJI_SEPARATOR_RE = /[\u{1F300}-\u{1FAFF}\u2600-\u27BF]+(?:\uFE0F|\u200D[\u{1F300}-\u{1FAFF}\u2600-\u27BF])*\uFE0F?/gu;
const BULLET_SEPARATOR_RE = /[•●◦▪▸▹►✓✔✅👉➕🔸🔹📌★☆➤➢❖]+/g;
const LEADING_DECORATION_RE = /^[\s\-–—*+•●◦▪▸▹►✓✔·:|/\\~]+/;

const INLINE_METADATA_RE = /(?<=\S)\s+((?:Portion(?:en)?|Personen|Servings|Zeit|Arbeitszeit|Zubereitungszeit|Kochzeit|Backzeit|Gesamtzeit|Schwierigkeit|Aufwand|Nährwerte)\s*:)/gi;
const INLINE_PREP_HEADER_RE = /(?<=\S)\s+((?:Zubereitung|Anleitung|So\s+geht'?s|So\s+wird'?s\s+gemacht|Instructions|Method|Directions|Steps)(?:\s*\([^)]{1,30}\))?(?:\s*:|(?=\s+(?:[A-ZÄÖÜ0-9]|[\u{1F300}-\u{1FAFF}]))))/giu;
const INLINE_SUB_HEADER_RE = /(?<=\S)\s+((?:Für\s+(?:den|die|das)\s+[^\n:]{2,35}|Zum\s+(?:Servieren|Garnieren|Bestreuen|Braten|Anbraten|Verfeinern|Dekorieren|Tunken|Dippen|Abschmecken)|Soße|Sauce|Dressing|Teig|Boden|Füllung|Belag|Topping|Marinade|Glasur|Dip)\s*:)/gi;
const INLINE_ING_HEADER_CANDIDATE_RE = /(?:([A-Za-zÄÖÜäöüß]+)\s+)?\b((?:Zutaten(?:\s*\([^)]{1,30}\))?|Ingredients(?:\s*\([^)]{1,30}\))?|Was\s+du\s+brauchst|Du\s+brauchst|Ihr\s+braucht)(?:\s*:|(?=\s+(?:\d|[½¼¾⅓⅔⅛]|[A-ZÄÖÜ]))))/gi;
const NON_HEADER_PREV_WORDS = new Set([
  'alle', 'alles', 'die', 'der', 'den', 'das', 'restlichen', 'übrigen',
  'diese', 'diesen', 'dieser', 'mit', 'und', 'ohne', 'weitere', 'allem'
]);

const INGREDIENT_HEADER_RE = /^(?:zutaten(?:\s+liste|\s+für.*)?|was\s+du\s+brauchst|was\s+ihr\s+braucht|du\s+brauchst|ihr\s+braucht|man\s+braucht|das\s+brauchst\s+du|einkaufsliste|fürs\s+rezept|für\s+das\s+rezept|ingredients(?:\s+list|\s+for.*)?|you\s+need|what\s+you\s+need|shopping\s+list)(?:\s*\([^)]*\))?\s*:?\s*(.*)$/i;
const SUB_INGREDIENT_HEADER_RE = /^(?:für\s+(?:den|die|das)\s+[^\n:]{2,35}|zum\s+(?:garnieren|bestreuen|servieren|braten|verfeinern|dekorieren|tunken|dippen)|soße|sauce|dressing|teig|boden|füllung|belag|topping|marinade|glasur|dip|salat)\s*:?\s*$/i;
const PREP_HEADER_RE = /^(?:zubereitung|anleitung|so\s+geht'?s|so\s+wird'?s\s+gemacht|schritte|arbeitsschritte|step\s*by\s*step|steps|instructions|method|directions|preparation|vorbereitung|hinweis(?:e)?|tipp(?:s)?)(?:\s*\([^)]*\))?\s*:?\s*(.*)$/i;
const SERVINGS_RE = /(?:\b(?:portion(?:en)?|personen|pers\.?|servings)\s*:\s*(?:ca\.?\s*|circa\s+|zirka\s+|etwa\s+)?(?:(\d{1,2})\s*(?:[-–—]|bis)\s*)?(\d{1,2})\b(?!\s*(?:min\.?|minute(?:n)?|sek\.?|sekunde(?:n)?|std\.?|stunde(?:n)?|grad|°|g\b|kg\b|ml\b|l\b))|\b(?:ca\.?\s*|circa\s+|zirka\s+|etwa\s+)?(?:(\d{1,2})\s*(?:[-–—]|bis)\s*)?(\d{1,2})\s*(?:portion(?:en)?|personen|pers\.?|servings)\b|\b(?:für|ergibt|reicht\s+für)\s*:?\s*(?:ca\.?\s*|circa\s+|zirka\s+|etwa\s+)?(?:(\d{1,2})\s*(?:[-–—]|bis)\s*)?(\d{1,2})\s*(?=$|[):,;!?.]))/i;

const SOCIAL_FILLER_RE = /(?:\blink\s+in\s+(?:der\s+)?bio\b|\bmehr\s+rezepte\b|\bfolge?\s+mir\b|\bfolgt\s+mir\b|\bfollow\s+(?:me|for\s+more)\b|\bspeichern\s+nicht\s+vergessen\b|\babspeichern\b|\bmerk\s+dir\s+(?:das|dieses)\b|\bsave\s+this\b|\babonniere?\b|\bkommentiere?\b|\bmarkiere\s+(?:jemanden|freunde)\b|\brezept\s+(?:gibt'?s\s+)?im\s+(?:video|kommentar)\b|\bzutaten\s+im\s+(?:video|kommentar)\b|\bschau\s+dir\s+das\s+video\b|\berster\s+kommentar\b|\bkommentare?\b.*\bzutaten\b|\bunbezahlte\s+werbung\b|\bwerbung\b|\banzeige\b|\bguten\s+appetit\b|\bviel\s+spaß\s+beim\s+(?:nachkochen|nachmachen|ausprobieren)\b|\blasst\s+es\s+euch\s+schmecken\b|\bstory\s+time\b|\bfoodie?\b)/i;

const STEP_OR_TIME_PREFIX_RE = /^(?:schritt\s+\d+|\d+\s*[.)]\s+(?:alles|nun|dann|jetzt|zuerst|danach|anschließend|in\s+einer?|auf\s+|bei\s+|\S+\s+(?:anbraten|kochen|backen|verrühren|schneiden|waschen|erhitzen|servieren)))/i;
const TIME_TEMP_LINE_RE = /^\d+(?:[.,\-]\d+)?\s*(?:min\.?|minute(?:n)?|sek\.?|sekunde(?:n)?|std\.?|stunde(?:n)?|grad|°\s*[cf]?)\b/i;

const COOKING_INSTRUCTION_VERB_RE = /\b(?:anschwitzen|schwitzen|anrösten|rösten|anbraten|braten|köcheln|aufkochen|einkochen|abgießen|ablöschen|vorheizen|umrühren|verrühren|unterrühren|rühren|unterheben|abschmecken|beträufeln|bestreichen|ausrollen|belegen|anrichten|servieren|genießen|zubereiten|kochen|backen|dünsten|erhitzen|schneiden|pürieren|zerkleinern|mischen|vermengen|hinzufügen|dazugeben|zugeben|rein\s*geben|legen|stellen|ziehen\s+lassen|schmecken\s+lassen|schmeckt|probiert|probieren|nachmachen|nachkochen|gelingt|braucht|brauchen|kommt|kommen|müsst|musst|könnt|kannst|solltet|habt|habe|lieben|liebe|gemacht)\b/i;
const PURPOSE_PHRASE_RE = /\bzum\s+(?:anbraten|braten|anrösten|rösten|garnieren|bestreuen|servieren|verfeinern|kochen|abschmecken|backen|dünsten|einfetten|ablöschen|beträufeln)\b/gi;
const NARRATIVE_PRONOUN_RE = /\b(?:ich|mein(?:e|en|er|es)?|mich|mir|wir|uns|ihr|euch|euer|du|dich|dir|dieses|heute|gestern|unbedingt|wirklich|richtig|einfach|super|mega|absolut|lecker)\b/i;

const LEADING_QUANTITY_RE = /^(?:\d+\s+(?:\d+\/\d+|[½¼¾⅓⅔⅛⅜⅝⅞])(?:\s*[-–—]\s*\d+(?:\s*(?:\d+\/\d+|[½¼¾⅓⅔⅛⅜⅝⅞]))?)?|\d+(?:[.,/]\d+)?(?:\s*[-–—]\s*\d+(?:[.,/]\d+)?)?(?=\s|$|[a-zA-ZäöüÄÖÜß])|[½¼¾⅓⅔⅛⅜⅝⅞](?=\s|$|[a-zA-ZäöüÄÖÜß])|(?:ein(?:e|en|em|er|es)?|halbe(?:r|s|n)?|zwei|drei|vier|fünf|sechs)\b)/i;
const PREP_MODIFIER_ONLY_RE = /^(?:fein\s+gewürfelt|gewürfelt|fein\s+gehackt|grob\s+gehackt|gehackt|fein\s+gerieben|gerieben|geschält|entkernt|halbiert|geviertelt|in\s+scheiben|in\s+stücken?|in\s+streifen|gekocht|blanchiert|aufgetaut|getrocknet|frisch|zimmerwarm|weich|flüssig|kalt|warm|heiß|lauwarm|edelsüß|rosenscharf|scharf|mild|bio|laktosefrei|glutenfrei|nach\s+(?:geschmack|belieben|wahl|bedarf)|optional|etwas|ca\.?|circa|zirka|zum\s+(?:anbraten|braten|anrösten|rösten|garnieren|bestreuen|servieren|verfeinern|abschmecken))$/i;

export function isTikTokHost(hostname) {
  const host = String(hostname || '').trim().toLowerCase().replace(/\.$/, '');
  return host === 'tiktok.com' || host.endsWith('.tiktok.com');
}

export function extractRecipeUrlFromInput(rawText) {
  const text = String(rawText || '').trim();
  if (!text) return '';

  const matches = text.match(URL_IN_TEXT_RE) || [];
  const cleaned = matches
    .map(u => u.replace(/[.,!?;:"'»)>\]}]+$/g, ''))
    .filter(Boolean);

  for (const u of cleaned) {
    try {
      if (isTikTokHost(new URL(u).hostname)) return u;
    } catch {}
  }

  if (cleaned.length > 0) return cleaned[0];

  const bareMatch = text.match(BARE_TIKTOK_RE);
  if (bareMatch) {
    return `https://${bareMatch[0].replace(/[.,!?;:"'»)>\]}]+$/g, '')}`;
  }

  return text;
}

export function isTikTokUrl(rawInput) {
  const candidate = extractRecipeUrlFromInput(rawInput);
  if (!candidate) return false;
  const withScheme = /^https?:\/\//i.test(candidate) ? candidate : `https://${candidate}`;
  try {
    return isTikTokHost(new URL(withScheme).hostname);
  } catch {
    return false;
  }
}

function stripSocialTokens(text) {
  let s = String(text || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').replace(/\u00a0/g, ' ').replace(/\u200b/g, '');
  s = s.replace(URL_IN_TEXT_RE, ' ');
  s = s.replace(/(?:^|\s)#[A-Za-zÄÖÜäöüß0-9_]+/g, ' ');
  s = s.replace(/(?:^|\s)@[A-Za-z0-9._-]+/g, ' ');
  return s;
}

function splitCollapsedSections(text) {
  let s = String(text || '').replace(KEYCAP_EMOJI_RE, '\n');
  s = s.replace(INLINE_METADATA_RE, '\n$1');
  s = s.replace(INLINE_PREP_HEADER_RE, '\n$1');
  s = s.replace(INLINE_SUB_HEADER_RE, '\n$1');
  s = s.replace(INLINE_ING_HEADER_CANDIDATE_RE, (fullMatch, prev = '', hdr) => {
    const p = String(prev || '').trim();
    if (p && NON_HEADER_PREV_WORDS.has(p.toLowerCase())) {
      return fullMatch;
    }
    return p ? `${p}\n${hdr}` : `\n${hdr}`;
  });
  return s;
}

const INLINE_DASH_STAR_BULLET_RE = /(?<=\S)\s+([-–—*])\s+(?=\S)/g;

function splitInlineDashStarBullets(line) {
  if (!line) return [];
  const splitPoints = [];
  for (const m of line.matchAll(INLINE_DASH_STAR_BULLET_RE)) {
    const pos = m.index ?? 0;
    const prefix = line.slice(0, pos);
    const openParens = (prefix.match(/\(/g) || []).length;
    const closeParens = (prefix.match(/\)/g) || []).length;
    if (openParens > closeParens) continue;

    const sym = m[1];
    const strippedPrefix = prefix.trimEnd();
    const after = line.slice(pos + m[0].length).trimStart();
    if (
      (sym === '-' || sym === '–' || sym === '—') &&
      /(?:^|[:\-–—*•]|\bca\.?)\s*\d+(?:[.,/]\d+)?$/i.test(strippedPrefix) &&
      /^\d/.test(after)
    ) {
      continue;
    }
    if (sym === '*' && strippedPrefix && /\d$/.test(strippedPrefix) && /^\d/.test(after)) {
      continue;
    }
    splitPoints.push({ start: pos, end: pos + m[0].length - 1 });
  }

  if (splitPoints.length === 0) return [line];

  const out = [];
  let prev = 0;
  for (const m of line.matchAll(INLINE_DASH_STAR_BULLET_RE)) {
    const pos = m.index ?? 0;
    if (!splitPoints.some(sp => sp.start === pos)) continue;
    const chunk = line.slice(prev, pos).trim();
    if (chunk) out.push(chunk);
    prev = pos + m[0].length;
  }
  const tail = line.slice(prev).trim();
  if (tail) out.push(tail);
  return out.length > 0 ? out : [line];
}

function expandInlineEmojiAndBullets(rawLine) {
  const s = String(rawLine || '')
    .replace(KEYCAP_EMOJI_RE, '\n')
    .replace(EMOJI_SEPARATOR_RE, '\n')
    .replace(BULLET_SEPARATOR_RE, '\n');

  const expanded = [];
  for (const part of s.split('\n')) {
    expanded.push(...splitInlineDashStarBullets(part));
  }

  const out = [];
  for (const part of expanded) {
    let cleaned = part.replace(LEADING_DECORATION_RE, '').trim();
    cleaned = cleaned.replace(/^(\d+(?:[.,/]\d+)?)\s*[x×]\s+/i, '$1 ');
    cleaned = cleaned.replace(/^\d+\s*[.)]\s+(?=\d|[½¼¾⅓⅔⅛⅜⅝⅞])/, '');
    cleaned = cleaned.replace(/\s+/g, ' ').trim();
    if (cleaned) out.push(cleaned);
  }
  return out;
}

function detectServingsFromText(text) {
  for (const line of String(text || '').split('\n')) {
    const m = line.match(SERVINGS_RE);
    if (m) {
      const rawNum = m[2] || m[4] || m[6] || m[1] || m[3] || m[5];
      const val = parseInt(rawNum, 10);
      if (val >= 1 && val <= 24) return val;
    }
  }
  return 4;
}

const INLINE_QTY_START_RE = /\s+(?=((?:\d+\s+(?:\d+\/\d+|[½¼¾⅓⅔⅛⅜⅝⅞])|\d+(?:[.,/]\d+)?(?:\s*[-–—]\s*\d+(?:[.,/]\d+)?)?|[½¼¾⅓⅔⅛⅜⅝⅞])(?=\s*[a-zA-ZäöüÄÖÜß])))/g;
const PRECEDING_NON_SPLIT_TOKENS = new Set([
  'à', 'ca.', 'ca', 'circa', 'zirka', 'etwa', 'oder', 'bis', 'min.', 'auf', 'bei', 'für', 'zu', 'mit', 'von', 'x'
]);
const TRAILING_PREP_BOUNDARY_RE = /((?:zum\s+(?:Servieren|Anbraten|Braten|Anrösten|Rösten|Garnieren|Bestreuen|Verfeinern|Kochen|Abschmecken)|nach\s+(?:Wahl|Bedarf|Geschmack|Belieben)))\s+(?=(?:[Ee]twas\b|[Pp]rise\b|[Ss]pritzer\b|[Ss]chuss\b|[A-ZÄÖÜ]))/gi;
const TRAILING_STAPLE_START_RE = /(?<=\S)\s+(?=(?:Salz\s*(?:&|und)\s*Pfeffer|Pfeffer\s*(?:&|und)\s*Salz|Etwas\s+[A-ZÄÖÜ][A-Za-zÄÖÜäöüß]+(?:\s+nach\s+(?:Bedarf|Geschmack|Belieben|Wahl))?|Prise\s+[A-ZÄÖÜ][A-Za-zÄÖÜäöüß]+)\b)/gi;

function splitCollapsedIngredientLine(line) {
  if (!line || (line.length < 28 && line.split(' ').length - 1 < 3)) {
    return line ? [line] : [];
  }

  const splitPoints = [];
  for (const m of line.matchAll(INLINE_QTY_START_RE)) {
    const pos = m.index ?? 0;
    const prefix = line.slice(0, pos);
    const openParens = (prefix.match(/\(/g) || []).length;
    const closeParens = (prefix.match(/\)/g) || []).length;
    if (openParens > closeParens) continue;

    const strippedPrefix = prefix.trimEnd();
    if (!strippedPrefix) continue;
    const lastChar = strippedPrefix[strippedPrefix.length - 1];
    if (['-', '–', '—', '/', ':', '×', 'x', '('].includes(lastChar)) continue;

    const words = strippedPrefix.split(/\s+/);
    const prevWord = (words[words.length - 1] || '').toLowerCase();
    if (PRECEDING_NON_SPLIT_TOKENS.has(prevWord)) continue;

    const qtyToken = m[1] || '';
    if (/(?:^|\s)\d+$/.test(strippedPrefix) && /^(?:\d+\/\d+|[½¼¾⅓⅔⅛⅜⅝⅞])$/.test(qtyToken)) {
      continue;
    }

    const matchEnd = pos + m[0].length;
    const afterQtyPos = matchEnd + qtyToken.length;
    const afterQty = line.slice(afterQtyPos, afterQtyPos + 16);
    if (
      afterQty.startsWith(':') ||
      afterQty.startsWith('%') ||
      afterQty.startsWith('°') ||
      /^\s*(?:%|grad|°|min\.?|minute(?:n)?|std\.?|stunde(?:n)?|sek\.?|sekunde(?:n)?)\b/i.test(afterQty)
    ) {
      continue;
    }

    splitPoints.push(matchEnd);
  }

  let segments;
  if (splitPoints.length === 0) {
    segments = [line];
  } else {
    segments = [];
    let prev = 0;
    for (const pt of splitPoints) {
      const chunk = line.slice(prev, pt).trim();
      if (chunk) segments.push(chunk);
      prev = pt;
    }
    const tail = line.slice(prev).trim();
    if (tail) segments.push(tail);
  }

  const finalSegments = [];
  for (const seg of segments) {
    const s1 = seg.replace(TRAILING_PREP_BOUNDARY_RE, '$1\n');
    for (const sub1 of s1.split('\n')) {
      const sub1Clean = sub1.trim();
      if (!sub1Clean) continue;
      const s2 = sub1Clean.replace(TRAILING_STAPLE_START_RE, '\n');
      for (const sub2 of s2.split('\n')) {
        const c = sub2.trim();
        if (c) finalSegments.push(c);
      }
    }
  }

  return finalSegments.length > 0 ? finalSegments : [line];
}

function splitInlineCommasAndPairs(line, inExplicitIngredients, taxonomyMatchFn) {
  const ampMatch = line.match(/^([^,&\d][^,&]{1,28})\s*(?:&|\bund\b)\s*([^,&\d][^,&]{1,28})$/i);
  if (ampMatch && taxonomyMatchFn) {
    const left = ampMatch[1].trim();
    const right = ampMatch[2].trim();
    const lHit = taxonomyMatchFn(left);
    const rHit = taxonomyMatchFn(right);
    if (lHit?.item && lHit.confidence >= 0.85 && rHit?.item && rHit.confidence >= 0.85) {
      return [left, right];
    }
  }

  if (!line.includes(',')) return [line];
  let parts = line.split(/(?:(?<!\d),|,(?!\d))/).map(p => p.trim()).filter(Boolean);
  if (parts.length > 1 && /^(?:etc\.?|usw\.?|u\.?\s*ä\.?|und\s+so\s+weiter|u\.?\s*v\.?\s*m\.?)$/i.test(parts[parts.length - 1])) {
    parts = parts.slice(0, -1);
  }
  if (parts.length <= 1) return parts.length > 0 ? parts : [line];
  if (parts.length === 2 && PREP_MODIFIER_ONLY_RE.test(parts[1])) return [line];

  const quantifiedParts = parts.filter(p => LEADING_QUANTITY_RE.test(p)).length;
  if (quantifiedParts >= 2) return parts;

  if (inExplicitIngredients || quantifiedParts >= 1 || (taxonomyMatchFn && parts.length >= 2 && parts.length <= 6)) {
    let validSplit = true;
    for (let i = 0; i < parts.length; i++) {
      const p = parts[i];
      if (i > 0 && PREP_MODIFIER_ONLY_RE.test(p)) {
        validSplit = false;
        break;
      }
      if (LEADING_QUANTITY_RE.test(p)) continue;
      if (taxonomyMatchFn) {
        const hit = taxonomyMatchFn(p);
        if (hit?.item && hit.confidence >= 0.8) continue;
      }
      validSplit = false;
      break;
    }
    if (validSplit) return parts;
  }

  return [line];
}

function isInstructionOrProse(line, hasQuantity) {
  if (!line) return true;
  if (SOCIAL_FILLER_RE.test(line)) return true;
  if (TIME_TEMP_LINE_RE.test(line)) return true;
  if (STEP_OR_TIME_PREFIX_RE.test(line)) return true;
  const verbCheckText = line.replace(PURPOSE_PHRASE_RE, ' ');
  if (COOKING_INSTRUCTION_VERB_RE.test(verbCheckText)) return true;

  const words = line.split(/\s+/);
  if (!hasQuantity) {
    if (words.length > 5 || line.length > 55) return true;
    if (/[.!?]$/.test(line) && words.length > 2) return true;
    if (NARRATIVE_PRONOUN_RE.test(line) && words.length >= 2) return true;
  } else {
    if (words.length > 12 || line.length > 90) return true;
  }

  return false;
}

function deriveRecipeTitle(cleanedLines, defaultTitle = 'Importiertes Rezept') {
  for (const line of cleanedLines) {
    if (INGREDIENT_HEADER_RE.test(line) || PREP_HEADER_RE.test(line) || SUB_INGREDIENT_HEADER_RE.test(line)) {
      break;
    }
    if (/^(?:Portion(?:en)?|Personen|Servings|Zeit|Arbeitszeit|Zubereitungszeit|Kochzeit|Backzeit|Gesamtzeit|Schwierigkeit|Aufwand|Nährwerte)\s*:/i.test(line)) {
      continue;
    }
    if (SOCIAL_FILLER_RE.test(line)) continue;
    if (LEADING_QUANTITY_RE.test(line)) continue;
    const candidate = line
      .replace(/^(?:rezept|recipe)\s*:\s*/i, '')
      .replace(/^[:\-–—!?. ]+|[:\-–—!?. ]+$/g, '');
    if (candidate.length >= 3 && candidate.length <= 80 && !/^(?:part|teil)\s*\d+$/i.test(candidate)) {
      return candidate;
    }
  }
  return defaultTitle;
}

const NON_SENTENCE_END_ABBR = new Set([
  'z.', 'b.', 'ca.', 'd.', 'h.', 'u.', 'a.', 'o.', 'ä.', 'nr.', 'min.', 'sek.', 'std.', 't.', 'p.', 'kl.', 'gr.'
]);

function looksLikeImplicitPrepSentence(text) {
  if (!text) return false;
  if (PREP_HEADER_RE.test(text) || STEP_OR_TIME_PREFIX_RE.test(text)) return true;
  const noParens = text.replace(/\([^)]*\)/g, ' ');
  const proseCheck = noParens.replace(PURPOSE_PHRASE_RE, ' ').trim();
  const words = proseCheck.split(/\s+/).filter(Boolean);
  if (words.length < 4) return false;
  if (COOKING_INSTRUCTION_VERB_RE.test(proseCheck)) return true;
  if (words.length >= 6 && NARRATIVE_PRONOUN_RE.test(proseCheck)) return true;
  return false;
}

function splitSentenceBeforeImplicitPrep(line) {
  if (!line || line.length < 20) return line ? [line] : [];
  for (const m of line.matchAll(/([.!?])\s+(?=[A-ZÄÖÜ])/g)) {
    const pos = m.index ?? 0;
    const punctEnd = pos + 1;
    const prefix = line.slice(0, punctEnd);
    const openParens = (prefix.match(/\(/g) || []).length;
    const closeParens = (prefix.match(/\)/g) || []).length;
    if (openParens > closeParens) continue;

    const toks = prefix.trim().split(/\s+/);
    const lastTok = (toks[toks.length - 1] || '').toLowerCase();
    if (NON_SENTENCE_END_ABBR.has(lastTok)) continue;

    const tail = line.slice(pos + m[0].length).trim();
    if (looksLikeImplicitPrepSentence(tail)) {
      const head = prefix.trim();
      return [head, tail].filter(Boolean);
    }
  }
  return [line];
}

function isImplicitPrepLine(line, seenCount, hasExplicitIngHeader) {
  const minSeen = hasExplicitIngHeader ? 1 : 2;
  if (seenCount < minSeen) return false;
  if (STEP_OR_TIME_PREFIX_RE.test(line)) return true;
  const noParens = line.replace(/\([^)]*\)/g, ' ');
  const proseCheck = noParens.replace(PURPOSE_PHRASE_RE, ' ').trim();
  const words = proseCheck.split(/\s+/).filter(Boolean);
  const hasQty = LEADING_QUANTITY_RE.test(line);
  if (!hasQty) {
    if (
      words.length >= 4 &&
      (COOKING_INSTRUCTION_VERB_RE.test(proseCheck) || (words.length >= 6 && NARRATIVE_PRONOUN_RE.test(proseCheck)))
    ) {
      return true;
    }
  } else {
    if ((words.length >= 9 || /[.!]$/.test(line.trim())) && COOKING_INSTRUCTION_VERB_RE.test(proseCheck)) {
      return true;
    }
  }
  return false;
}

export function extractSocialCaptionCandidates(
  rawCaption,
  {
    matchFn = null,
    hasUserMappingFn = null,
    isSectionHeaderFn = null,
    defaultTitle = 'Importiertes Rezept'
  } = {}
) {
  const rawText = String(rawCaption || '').trim();
  if (!rawText) return { title: defaultTitle, servings: 4, lines: [] };

  const stripped = splitCollapsedSections(stripSocialTokens(rawText));
  const expandedLines = [];
  for (const rawL of stripped.split('\n')) {
    expandedLines.push(...expandInlineEmojiAndBullets(rawL));
  }

  const servings = detectServingsFromText(expandedLines.join('\n'));
  const title = deriveRecipeTitle(expandedLines, defaultTitle);

  const hasExplicitIngredientHeader = expandedLines.some(l => INGREDIENT_HEADER_RE.test(l));
  let inIngredientSection = !hasExplicitIngredientHeader;
  let inPrepSection = false;

  const sectionFiltered = [];
  for (const line of expandedLines) {
    const ingMatch = line.match(INGREDIENT_HEADER_RE);
    if (ingMatch) {
      inIngredientSection = true;
      inPrepSection = false;
      const trailing = (ingMatch[1] || '').trim();
      if (trailing) sectionFiltered.push(trailing);
      continue;
    }

    if (PREP_HEADER_RE.test(line)) {
      inPrepSection = true;
      inIngredientSection = false;
      continue;
    }

    if (SUB_INGREDIENT_HEADER_RE.test(line)) {
      inIngredientSection = true;
      inPrepSection = false;
      sectionFiltered.push(line);
      continue;
    }

    if (inPrepSection) continue;
    if (hasExplicitIngredientHeader && !inIngredientSection) continue;

    sectionFiltered.push(line);
  }

  const sentenceSplitLines = [];
  for (const line of sectionFiltered) {
    sentenceSplitLines.push(...splitSentenceBeforeImplicitPrep(line));
  }

  const prepTrimmedLines = [];
  let seenIngCandidates = 0;
  let inImplicitPrep = false;
  for (const line of sentenceSplitLines) {
    if (SUB_INGREDIENT_HEADER_RE.test(line)) {
      inImplicitPrep = false;
      prepTrimmedLines.push(line);
      continue;
    }
    if (inImplicitPrep) continue;
    if (isImplicitPrepLine(line, seenIngCandidates, hasExplicitIngredientHeader)) {
      inImplicitPrep = true;
      continue;
    }
    seenIngCandidates += 1;
    prepTrimmedLines.push(line);
  }

  const collapsedExpanded = [];
  for (const line of prepTrimmedLines) {
    if (hasExplicitIngredientHeader) {
      collapsedExpanded.push(...splitCollapsedIngredientLine(line));
    } else {
      collapsedExpanded.push(line);
    }
  }

  const splitCandidates = [];
  for (const line of collapsedExpanded) {
    splitCandidates.push(...splitInlineCommasAndPairs(line, hasExplicitIngredientHeader, matchFn));
  }

  const finalLines = [];
  for (const cand of splitCandidates) {
    const c = cand.replace(LEADING_DECORATION_RE, '').replace(/\s+/g, ' ').trim();
    if (!c) continue;
    if (isSectionHeaderFn && isSectionHeaderFn(c)) continue;

    const hasQty = LEADING_QUANTITY_RE.test(c);
    if (isInstructionOrProse(c, hasQty)) continue;

    if (hasQty) {
      finalLines.push(c);
      continue;
    }

    let matchedOk = false;
    if (hasUserMappingFn && hasUserMappingFn(c)) {
      matchedOk = true;
    } else if (matchFn) {
      const hit = matchFn(c);
      if (hit?.item && hit.confidence >= 0.8) {
        matchedOk = true;
      }
    }

    if (matchedOk) {
      finalLines.push(c);
    }
  }

  return { title, servings, lines: finalLines };
}
