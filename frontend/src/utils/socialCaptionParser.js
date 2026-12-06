const URL_IN_TEXT_RE = /https?:\/\/[^\s<>"'`]+/gi;
const BARE_TIKTOK_RE = /\b(?:(?:www|m|vm|vt|v)\.)?tiktok\.com\/[^\s<>"'`]+/i;

const EMOJI_SEPARATOR_RE = /[\u{1F300}-\u{1FAFF}\u2600-\u27BF]+(?:\uFE0F|\u200D[\u{1F300}-\u{1FAFF}\u2600-\u27BF])*\uFE0F?/gu;
const BULLET_SEPARATOR_RE = /[•●◦▪▸▹►✓✔✅👉➕🔸🔹📌★☆➤➢❖]+/g;
const LEADING_DECORATION_RE = /^[\s\-–—*+•●◦▪▸▹►✓✔·:|/\\~]+/;

const INGREDIENT_HEADER_RE = /^(?:zutaten(?:\s+liste|\s+für.*)?|was\s+du\s+brauchst|was\s+ihr\s+braucht|du\s+brauchst|ihr\s+braucht|man\s+braucht|das\s+brauchst\s+du|einkaufsliste|fürs\s+rezept|für\s+das\s+rezept|ingredients(?:\s+list|\s+for.*)?|you\s+need|what\s+you\s+need|shopping\s+list)(?:\s*\([^)]*\))?\s*:?\s*(.*)$/i;
const SUB_INGREDIENT_HEADER_RE = /^(?:für\s+(?:den|die|das)\s+[^\n:]{2,35}|zum\s+(?:garnieren|bestreuen|servieren|braten|verfeinern|dekorieren|tunken|dippen)|soße|sauce|dressing|teig|boden|füllung|belag|topping|marinade|glasur|dip|salat)\s*:?\s*$/i;
const PREP_HEADER_RE = /^(?:zubereitung|anleitung|so\s+geht'?s|so\s+wird'?s\s+gemacht|schritte|arbeitsschritte|step\s*by\s*step|steps|instructions|method|directions|preparation|vorbereitung|hinweis(?:e)?|tipp(?:s)?)(?:\s*\([^)]*\))?\s*:?\s*(.*)$/i;
const SERVINGS_RE = /(?:\b(?:für|ergibt|reicht\s+für|ca\.?|portions?|personen|pers\.?|servings)\s*:?\s*(\d{1,2})\s*(?:portion(?:en)?|personen|pers\.?|servings)?\b|\b(\d{1,2})\s*(?:portion(?:en)?|personen|pers\.?|servings)\b)/i;

const SOCIAL_FILLER_RE = /(?:\blink\s+in\s+(?:der\s+)?bio\b|\bmehr\s+rezepte\b|\bfolge?\s+mir\b|\bfolgt\s+mir\b|\bfollow\s+(?:me|for\s+more)\b|\bspeichern\s+nicht\s+vergessen\b|\babspeichern\b|\bmerk\s+dir\s+(?:das|dieses)\b|\bsave\s+this\b|\babonniere?\b|\bkommentiere?\b|\bmarkiere\s+(?:jemanden|freunde)\b|\brezept\s+(?:gibt'?s\s+)?im\s+(?:video|kommentar)\b|\bzutaten\s+im\s+(?:video|kommentar)\b|\bschau\s+dir\s+das\s+video\b|\berster\s+kommentar\b|\bkommentare?\b.*\bzutaten\b|\bunbezahlte\s+werbung\b|\bwerbung\b|\banzeige\b|\bguten\s+appetit\b|\bviel\s+spaß\s+beim\s+(?:nachkochen|nachmachen|ausprobieren)\b|\blasst\s+es\s+euch\s+schmecken\b|\bstory\s+time\b|\bfoodie?\b)/i;

const STEP_OR_TIME_PREFIX_RE = /^(?:schritt\s+\d+|\d+\s*[.)]\s+(?:alles|nun|dann|jetzt|zuerst|danach|anschließend|in\s+einer?|auf\s+|bei\s+|\S+\s+(?:anbraten|kochen|backen|verrühren|schneiden|waschen|erhitzen|servieren)))/i;
const TIME_TEMP_LINE_RE = /^\d+(?:[.,\-]\d+)?\s*(?:min\.?|minute(?:n)?|sek\.?|sekunde(?:n)?|std\.?|stunde(?:n)?|grad|°\s*[cf]?)\b/i;

const COOKING_INSTRUCTION_VERB_RE = /\b(?:anbraten|braten|köcheln|aufkochen|abgießen|ablöschen|vorheizen|umrühren|verrühren|unterrühren|unterheben|abschmecken|beträufeln|bestreichen|ausrollen|belegen|servieren|genießen|kochen|backen|dünsten|erhitzen|schneiden|pürieren|zerkleinern|mischen|vermengen|hinzufügen|dazugeben|zugeben|rein\s*geben|legen|stellen|ziehen\s+lassen|schmeckt|probiert|probieren|nachmachen|nachkochen|gelingt|braucht|brauchen|kommt|kommen|müsst|musst|könnt|kannst|solltet|habt|habe|lieben|liebe|gemacht)\b/i;
const NARRATIVE_PRONOUN_RE = /\b(?:ich|mein(?:e|en|er|es)?|mich|mir|wir|uns|ihr|euch|euer|du|dich|dir|dieses|heute|gestern|unbedingt|wirklich|richtig|einfach|super|mega|absolut|lecker)\b/i;

const LEADING_QUANTITY_RE = /^(?:\d+(?:[.,/]\d+)?(?:\s*[-–]\s*\d+(?:[.,/]\d+)?)?|[½¼¾⅓⅔⅛⅜⅝⅞]|ein(?:e|en|em|er|es)?|halbe(?:r|s|n)?|zwei|drei|vier|fünf|sechs)\b/i;
const PREP_MODIFIER_ONLY_RE = /^(?:fein\s+gewürfelt|gewürfelt|fein\s+gehackt|grob\s+gehackt|gehackt|fein\s+gerieben|gerieben|geschält|entkernt|halbiert|geviertelt|in\s+scheiben|in\s+stücken?|in\s+streifen|gekocht|blanchiert|aufgetaut|getrocknet|frisch|zimmerwarm|weich|flüssig|kalt|warm|heiß|lauwarm|edelsüß|rosenscharf|scharf|mild|bio|laktosefrei|glutenfrei|nach\s+geschmack|nach\s+belieben|optional|etwas|ca\.?|circa|zirka|zum\s+(?:braten|garnieren|bestreuen|servieren|verfeinern))$/i;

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

function expandInlineEmojiAndBullets(rawLine) {
  const s = rawLine
    .replace(EMOJI_SEPARATOR_RE, '\n')
    .replace(BULLET_SEPARATOR_RE, '\n');

  const out = [];
  for (const part of s.split('\n')) {
    let cleaned = part.replace(LEADING_DECORATION_RE, '').trim();
    cleaned = cleaned.replace(/^(\d+(?:[.,/]\d+)?)\s*[x×]\s+/i, '$1 ');
    cleaned = cleaned.replace(/^\d+\s*[.)]\s+(?=\d|[½¼¾⅓⅔⅛])/, '');
    cleaned = cleaned.replace(/\s+/g, ' ').trim();
    if (cleaned) out.push(cleaned);
  }
  return out;
}

function detectServingsFromText(text) {
  for (const line of String(text || '').split('\n')) {
    const m = line.match(SERVINGS_RE);
    if (m) {
      const val = parseInt(m[1] || m[2], 10);
      if (val >= 1 && val <= 24) return val;
    }
  }
  return 4;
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
  const parts = line.split(/(?:(?<!\d),|,(?!\d))/).map(p => p.trim()).filter(Boolean);
  if (parts.length <= 1) return [line];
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
  if (COOKING_INSTRUCTION_VERB_RE.test(line)) return true;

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

  const stripped = stripSocialTokens(rawText);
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

  const splitCandidates = [];
  for (const line of sectionFiltered) {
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
