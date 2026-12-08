const URL_IN_TEXT_RE = /https?:\/\/[^\s<>"'`]+/gi;
const BARE_TIKTOK_RE = /\b(?:(?:www|m|vm|vt|v)\.)?tiktok\.com\/[^\s<>"'`]+/i;
const BARE_YOUTUBE_RE = /\b(?:(?:www|m|music)\.)?(?:youtube\.com\/[^\s<>"'`]+|youtu\.be\/[A-Za-z0-9_-]{11}(?:[?&#/][^\s<>"'`]*)?)/i;
const YOUTUBE_VIDEO_ID_RE = /^[A-Za-z0-9_-]{11}$/;
const YOUTUBE_HOST_SET = new Set([
  'youtube.com',
  'www.youtube.com',
  'm.youtube.com',
  'music.youtube.com',
  'youtube-nocookie.com',
  'www.youtube-nocookie.com',
  'youtu.be',
  'www.youtu.be'
]);

const KEYCAP_EMOJI_RE = /[0-9#*]\uFE0F?\u20E3/g;
const EMOJI_SEPARATOR_RE = /[\u{1F300}-\u{1FAFF}\u2600-\u27BF]+(?:\uFE0F|\u200D[\u{1F300}-\u{1FAFF}\u2600-\u27BF])*\uFE0F?/gu;
const BULLET_SEPARATOR_RE = /[•●◦▪▸▹►✓✔✅👉➕🔸🔹📌★☆➤➢❖]+/g;
const LEADING_BULLET_MARKER_RE = /^[\s]*([-–—*+•●◦▪▸▹►✓✔✅➤➢❖✳])(?:\uFE0F)?\s*/u;
const LEADING_DECORATION_RE = /^[\s\-–—*+•●◦▪▸▹►✓✔·:|/\\~]+/;

const INLINE_METADATA_RE = /(?<=\S)(?<!\d)\s+((?:Portion(?:en)?|Personen|Servings|Zeit|Arbeitszeit|Zubereitungszeit|Kochzeit|Backzeit|Gesamtzeit|Schwierigkeit|Aufwand|Nährwerte)\s*:)/gi;
const INLINE_PREP_HEADER_RE = /(?<=\S)\s+((?:Zubereitung|Anleitung|So\s+geht'?s|So\s+wird'?s\s+gemacht|Instructions|Method|Directions|Steps)(?:\s*\([^)]{1,30}\))?(?:\s*:|(?=\s+(?:[A-ZÄÖÜ0-9]|[\u{1F300}-\u{1FAFF}]))))/giu;
const INLINE_SUB_HEADER_RE = /(?<=\S)\s+((?:Für\s+(?:den|die|das)\s+[^\n:]{2,35}|Zum\s+(?:Servieren|Garnieren|Bestreuen|Braten|Anbraten|Verfeinern|Dekorieren|Tunken|Dippen|Abschmecken)|Soße|Sauce|Dressing|Teig|Boden|Füllung|Belag|Topping|Marinade|Glasur|Dip)\s*:)/gi;
const INLINE_ALTERNATIVE_RE = /(?<=\S)\s+((?:oder\s+)?alternativ\s*:)/gi;
const INLINE_ING_HEADER_CANDIDATE_RE = /(?:([A-Za-zÄÖÜäöüß]+)\s+)?\b((?:Zutaten(?:\s*\([^)]{1,30}\))?|Ingredients(?:\s*\([^)]{1,30}\))?|Was\s+du\s+brauchst|Du\s+brauchst|Ihr\s+braucht)(?:\s*:|(?=\s+(?:\d|[½¼¾⅓⅔⅛]|[A-ZÄÖÜ]))))/gi;
const NON_HEADER_PREV_WORDS = new Set([
  'alle', 'alles', 'die', 'der', 'den', 'das', 'restlichen', 'übrigen',
  'diese', 'diesen', 'dieser', 'mit', 'und', 'ohne', 'weitere', 'allem'
]);

const INGREDIENT_HEADER_RE = /^(?:zutaten(?:\s+liste)?|was\s+du\s+brauchst|was\s+ihr\s+braucht|du\s+brauchst|ihr\s+braucht|man\s+braucht|das\s+brauchst\s+du|einkaufsliste|fürs\s+rezept|für\s+das\s+rezept|ingredients(?:\s+list)?|you\s+need|what\s+you\s+need|shopping\s+list)(?:\s+(?:für|for)\s+(?:ca\.?\s*|circa\s+|zirka\s+|etwa\s+)?(?:\d{1,2}(?:\s*(?:[-–—]|bis)\s*\d{1,2})?\s*(?:portion(?:en)?|personen|pers\.|pers\b|servings\b)|[^\n:]{1,40}(?=:))|\s+(?:ca\.?\s*|circa\s+|zirka\s+|etwa\s+)?\d{1,2}(?:\s*(?:[-–—]|bis)\s*\d{1,2})?\s*(?:portion(?:en)?|personen|pers\.|pers\b|servings\b))?(?:\s*\([^)]*\))?\s*:?\s*(.*)$/i;
const SUB_INGREDIENT_HEADER_RE = /^(?:für\s+(?:den|die|das)\s+[^\n:]{2,35}|zum\s+(?:garnieren|bestreuen|servieren|braten|verfeinern|dekorieren|tunken|dippen)|soße|sauce|dressing|teig|boden|füllung|belag|topping|marinade|glasur|dip|salat)\s*:?\s*$/i;
const ALTERNATIVE_PREFIX_RE = /^(?:oder\s+)?alternativ\s*:\s*(.+)$/i;
const PREP_HEADER_RE = /^(?:zubereitung|anleitung|so\s+geht'?s|so\s+wird'?s\s+gemacht|schritte|arbeitsschritte|step\s*by\s*step|steps|instructions|method|directions|preparation|vorbereitung|hinweis(?:e)?|tipp(?:s)?)(?:\s*\([^)]*\))?\s*:?\s*(.*)$/i;
const SERVINGS_RE = /(?:\b(?:portion(?:en)?|personen|pers\.?|servings)\s*:\s*(?:ca\.?\s*|circa\s+|zirka\s+|etwa\s+)?(?:(\d{1,2})\s*(?:[-–—]|bis)\s*)?(\d{1,2})\b(?!\s*(?:min\.?|minute(?:n)?|sek\.?|sekunde(?:n)?|std\.?|stunde(?:n)?|grad|°|g\b|kg\b|ml\b|l\b))|\b(?:ca\.?\s*|circa\s+|zirka\s+|etwa\s+)?(?:(\d{1,2})\s*(?:[-–—]|bis)\s*)?(\d{1,2})\s*(?:portion(?:en)?|personen|pers\.|pers\b|servings\b)|\b(?:für|ergibt|reicht\s+für)\s*:?\s*(?:ca\.?\s*|circa\s+|zirka\s+|etwa\s+)?(?:(\d{1,2})\s*(?:[-–—]|bis)\s*)?(\d{1,2})\s*(?=$|[):,;!?.]))/i;
const BARE_SERVINGS_LINE_RE = /^(?:ca\.?\s*|circa\s+|zirka\s+|etwa\s+)?\d{1,2}(?:\s*(?:[-–—]|bis)\s*\d{1,2})?\s*(?:portion(?:en)?|personen|pers\.?|servings|pax)\s*:?$/i;

const SOCIAL_FILLER_RE = /(?:\blink\s+in\s+(?:der\s+)?bio\b|\bmehr\s+rezepte\b|\bfolge?\s+mir\b|\bfolgt\s+mir\b|\bfollow\s+(?:me|for\s+more)\b|\bspeichern\s+nicht\s+vergessen\b|\babspeichern\b|\bmerk\s+dir\s+(?:das|dieses)\b|\bsave\s+this\b|\babonniere?\b|\babonnieren\b|\bkommentiere?\b|\bmarkiere\s+(?:jemanden|freunde)\b|\brezept\s+(?:gibt'?s\s+)?im\s+(?:video|kommentar)\b|\bzutaten\s+im\s+(?:video|kommentar)\b|\bschau\s+dir\s+das\s+video\b|\berster\s+kommentar\b|\bkommentare?\b.*\bzutaten\b|\bunbezahlte\s+werbung\b|\bwerbung\b|\banzeige\b|\bkooperation\b|\bguten\s+appetit\b|\bviel\s+spaß\s+beim\s+(?:nachkochen|nachmachen|ausprobieren)\b|\blasst\s+es\s+euch\s+schmecken\b|\bstory\s+time\b|\bfoodie?\b)/i;
const SERIES_OR_PROMO_LINE_RE = /^(?:(?:teil|part|folge|episode|tag|day|rezept)\s*#?\d+(?:\s*[|/:\-–—]\s*.*)?$|(?:unbezahlte\s+)?(?:werbung|anzeige|kooperation|ad)\b.*$|(?:für\s+mehr\s+rezepte|mehr\s+rezepte|rezept\s+speichern|speicher\s+dir|markiert\s+jemanden|abonnieren\s+nicht\s+vergessen).*$)/i;
const UNCOUNTED_QTY_WORD_RE = /^(?:etwas|ein(?:e|en|em|er|es)?\s+(?:bisschen|wenig|prise|spritzer|schuss|handvoll)|prise|spritzer|schuss|handvoll|nach\s+(?:geschmack|belieben|bedarf))\b/i;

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

export function isYouTubeHost(hostname) {
  const host = String(hostname || '').trim().toLowerCase().replace(/\.$/, '');
  return YOUTUBE_HOST_SET.has(host);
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
      const host = new URL(u).hostname;
      if (isTikTokHost(host) || isYouTubeHost(host)) return u;
    } catch {}
  }

  if (cleaned.length > 0) return cleaned[0];

  const bareTikTok = text.match(BARE_TIKTOK_RE);
  if (bareTikTok) {
    return `https://${bareTikTok[0].replace(/[.,!?;:"'»)>\]}]+$/g, '')}`;
  }

  const bareYouTube = text.match(BARE_YOUTUBE_RE);
  if (bareYouTube) {
    return `https://${bareYouTube[0].replace(/[.,!?;:"'»)>\]}]+$/g, '')}`;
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

export function extractYouTubeVideoId(rawInput) {
  const candidate = extractRecipeUrlFromInput(rawInput);
  if (!candidate) return '';
  const withScheme = /^https?:\/\//i.test(candidate) ? candidate : `https://${candidate}`;
  try {
    const parsed = new URL(withScheme);
    const host = parsed.hostname.trim().toLowerCase().replace(/\.$/, '');
    if (!isYouTubeHost(host)) return '';
    const segments = parsed.pathname.split('/').filter(Boolean);
    if (host === 'youtu.be' || host === 'www.youtu.be') {
      const vid = segments[0] || '';
      return YOUTUBE_VIDEO_ID_RE.test(vid) ? vid : '';
    }
    const vParam = parsed.searchParams.get('v') || '';
    if (YOUTUBE_VIDEO_ID_RE.test(vParam)) return vParam;
    if (segments.length >= 2 && ['shorts', 'embed', 'live', 'v', 'e'].includes(segments[0].toLowerCase())) {
      const vid = segments[1] || '';
      return YOUTUBE_VIDEO_ID_RE.test(vid) ? vid : '';
    }
    if (segments[0] && segments[0].toLowerCase() === 'attribution_link') {
      const innerU = parsed.searchParams.get('u');
      if (innerU) {
        return extractYouTubeVideoId(`https://www.youtube.com${innerU.startsWith('/') ? innerU : `/${innerU}`}`);
      }
    }
    return '';
  } catch {
    return '';
  }
}

export function isYouTubeUrl(rawInput) {
  return Boolean(extractYouTubeVideoId(rawInput));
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
  s = s.replace(INLINE_ALTERNATIVE_RE, '\n$1');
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

function splitInlineDashStarBulletsWithMeta(line) {
  if (!line) return [];
  if (SERIES_OR_PROMO_LINE_RE.test(line.trim())) {
    return [{ text: line.trim(), hadBullet: false }];
  }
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

  if (splitPoints.length === 0) return [{ text: line, hadBullet: false }];

  const out = [];
  let prev = 0;
  let hadInlineSplit = false;
  for (const m of line.matchAll(INLINE_DASH_STAR_BULLET_RE)) {
    const pos = m.index ?? 0;
    if (!splitPoints.some(sp => sp.start === pos)) continue;
    const chunk = line.slice(prev, pos).trim();
    if (chunk) out.push({ text: chunk, hadBullet: hadInlineSplit });
    prev = pos + m[0].length;
    hadInlineSplit = true;
  }
  const tail = line.slice(prev).trim();
  if (tail) out.push({ text: tail, hadBullet: hadInlineSplit });
  return out.length > 0 ? out : [{ text: line, hadBullet: false }];
}

function expandInlineEmojiAndBulletsWithMeta(rawLine) {
  const original = String(rawLine || '');
  const s = original
    .replace(KEYCAP_EMOJI_RE, '\n__BULLET__\n')
    .replace(EMOJI_SEPARATOR_RE, '\n__BULLET__\n')
    .replace(BULLET_SEPARATOR_RE, '\n__BULLET__\n');

  const out = [];
  let nextHasBullet = LEADING_BULLET_MARKER_RE.test(original);
  for (const part of s.split('\n')) {
    const trimmedPart = part.trim();
    if (!trimmedPart) continue;
    if (trimmedPart === '__BULLET__') {
      nextHasBullet = true;
      continue;
    }
    const subItems = splitInlineDashStarBulletsWithMeta(trimmedPart);
    for (const sub of subItems) {
      const subText = sub.text;
      const startsWithBullet = LEADING_BULLET_MARKER_RE.test(subText);
      const isBullet = Boolean(nextHasBullet || sub.hadBullet || startsWithBullet);
      nextHasBullet = false;

      let cleaned = subText.replace(LEADING_DECORATION_RE, '').trim();
      cleaned = cleaned.replace(/^(\d+(?:[.,/]\d+)?)\s*[x×]\s+/i, '$1 ');
      cleaned = cleaned.replace(/^\d+\s*[.)]\s+(?=\d|[½¼¾⅓⅔⅛⅜⅝⅞])/, '');
      cleaned = cleaned.replace(/\s+/g, ' ').trim();
      if (cleaned) out.push({ text: cleaned, hadBullet: isBullet });
    }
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
  if (/^\d+(?:[.,/]\d+)?$/.test(line.trim())) return true;
  if (SOCIAL_FILLER_RE.test(line)) return true;
  if (SERIES_OR_PROMO_LINE_RE.test(line)) return true;
  if (BARE_SERVINGS_LINE_RE.test(line)) return true;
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

export function cleanSocialTitle(rawTitle) {
  let s = String(rawTitle || '').trim();
  if (!s) return '';
  s = s.replace(URL_IN_TEXT_RE, ' ');
  s = s.replace(/(?:^|\s)#[A-Za-zÄÖÜäöüß0-9_]+/g, ' ');
  s = s.replace(/(?:^|\s)@[A-Za-z0-9._-]+/g, ' ');
  s = s.replace(EMOJI_SEPARATOR_RE, ' ');
  s = s.replace(/^(?:rezept|recipe)\s*:\s*/i, '');
  s = s.replace(/^(?:teil|part|folge|episode)\s*#?\d+\s*[:|\-–—]\s*/i, '');
  s = s.replace(/\s*[|•\-–—]\s*(?:teil|part|folge|episode)\s*#?\d+.*$/i, '');
  s = s.replace(/\s+\|\s+[^|]*(?:rezepte|kochkanal|cooking|kitchen|food)[^|]*$/i, '');
  s = s.replace(/\s+/g, ' ').replace(/^[:\-–—!?. |]+|[:\-–—!?. |]+$/g, '');
  return s;
}

function deriveRecipeTitle(cleanedLines, defaultTitle = 'Importiertes Rezept', fallbackTitle = '') {
  for (const line of cleanedLines) {
    if (INGREDIENT_HEADER_RE.test(line) || PREP_HEADER_RE.test(line) || SUB_INGREDIENT_HEADER_RE.test(line)) {
      break;
    }
    if (/^(?:Portion(?:en)?|Personen|Servings|Zeit|Arbeitszeit|Zubereitungszeit|Kochzeit|Backzeit|Gesamtzeit|Schwierigkeit|Aufwand|Nährwerte)\s*:/i.test(line)) {
      continue;
    }
    if (SOCIAL_FILLER_RE.test(line) || SERIES_OR_PROMO_LINE_RE.test(line) || BARE_SERVINGS_LINE_RE.test(line)) {
      continue;
    }
    if (LEADING_QUANTITY_RE.test(line)) continue;
    const candidate = cleanSocialTitle(line);
    if (candidate.length >= 3 && candidate.length <= 80 && !SERIES_OR_PROMO_LINE_RE.test(candidate)) {
      return candidate;
    }
  }
  const fb = cleanSocialTitle(fallbackTitle);
  if (fb.length >= 3 && fb.length <= 80 && !SERIES_OR_PROMO_LINE_RE.test(fb) && !SOCIAL_FILLER_RE.test(fb)) {
    return fb;
  }
  return defaultTitle;
}

function splitAlternativeEntries(rawBody) {
  let s = String(rawBody || '').trim();
  if (!s) return [];
  s = s.replace(/^(?:oder\s+)?alternativ\s*:\s*/i, '').trim();
  s = s.replace(/\b(?:etc\.?|usw\.?|u\.?\s*ä\.?|und\s+so\s+weiter)\s*$/i, '').trim();

  const out = [];
  const commaParts = s.split(/(?:(?<!\d),|,(?!\d))/).map(p => p.trim()).filter(Boolean);
  for (const part of commaParts) {
    const pairParts = part.split(/\s*(?:&|\bund\b|\boder\b)\s*/i).map(p => p.trim()).filter(Boolean);
    for (const p of pairParts) {
      const cleaned = p.replace(LEADING_DECORATION_RE, '').replace(/[.!?;]+$/, '').trim();
      if (cleaned) out.push(cleaned);
    }
  }
  return out;
}

function isCleanExplicitBulletIngredient(text) {
  const s = String(text || '').trim();
  if (!s || s.length < 2 || s.length > 55) return false;
  if (s.includes(':')) return false;
  if (/^\d+(?:[.,/]\d+)?$/.test(s)) return false;
  if (PREP_MODIFIER_ONLY_RE.test(s)) return false;
  if (SERIES_OR_PROMO_LINE_RE.test(s) || BARE_SERVINGS_LINE_RE.test(s) || SOCIAL_FILLER_RE.test(s)) return false;
  if (/^(?:oder|und|mit|ohne|für|zum|zur|im|in|auf|aus|bei|nach)$/i.test(s)) return false;
  if (isInstructionOrProse(s, false)) return false;
  return true;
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
  if (ALTERNATIVE_PREFIX_RE.test(line)) return false;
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
    defaultTitle = 'Importiertes Rezept',
    fallbackTitle = ''
  } = {}
) {
  const rawText = String(rawCaption || '').trim();
  if (!rawText) return { title: cleanSocialTitle(fallbackTitle) || defaultTitle, servings: 4, lines: [], items: [] };

  const stripped = splitCollapsedSections(stripSocialTokens(rawText));
  const expandedMeta = [];
  for (const rawL of stripped.split('\n')) {
    expandedMeta.push(...expandInlineEmojiAndBulletsWithMeta(rawL));
  }

  const expandedLines = expandedMeta.map(x => x.text);
  const servings = detectServingsFromText(expandedLines.join('\n'));
  const title = deriveRecipeTitle(expandedLines, defaultTitle, fallbackTitle);

  const hasExplicitIngredientHeader = expandedLines.some(l => INGREDIENT_HEADER_RE.test(l));
  let inIngredientSection = !hasExplicitIngredientHeader;
  let inPrepSection = false;

  const sectionFiltered = [];
  for (const entry of expandedMeta) {
    const line = entry.text;
    const ingMatch = line.match(INGREDIENT_HEADER_RE);
    if (ingMatch) {
      inIngredientSection = true;
      inPrepSection = false;
      const trailing = (ingMatch[1] || '').trim();
      if (trailing) {
        for (const tEntry of expandInlineEmojiAndBulletsWithMeta(trailing)) {
          sectionFiltered.push({
            text: tEntry.text,
            hadBullet: Boolean(tEntry.hadBullet || entry.hadBullet),
            isAlternative: false
          });
        }
      }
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
      sectionFiltered.push({ text: line, hadBullet: entry.hadBullet, isAlternative: false });
      continue;
    }

    if (inPrepSection) continue;
    if (hasExplicitIngredientHeader && !inIngredientSection) continue;

    sectionFiltered.push({ text: line, hadBullet: entry.hadBullet, isAlternative: false });
  }

  const sentenceSplitLines = [];
  for (const item of sectionFiltered) {
    const parts = splitSentenceBeforeImplicitPrep(item.text);
    parts.forEach((p, idx) => {
      sentenceSplitLines.push({
        text: p,
        hadBullet: idx === 0 ? item.hadBullet : false,
        isAlternative: false
      });
    });
  }

  const prepTrimmedLines = [];
  let seenIngCandidates = 0;
  let inImplicitPrep = false;
  for (const item of sentenceSplitLines) {
    if (SUB_INGREDIENT_HEADER_RE.test(item.text)) {
      inImplicitPrep = false;
      prepTrimmedLines.push(item);
      continue;
    }
    if (inImplicitPrep) continue;
    if (isImplicitPrepLine(item.text, seenIngCandidates, hasExplicitIngredientHeader)) {
      inImplicitPrep = true;
      continue;
    }
    seenIngCandidates += 1;
    prepTrimmedLines.push(item);
  }

  const altAndCollapsedExpanded = [];
  for (const item of prepTrimmedLines) {
    const altMatch = item.text.match(ALTERNATIVE_PREFIX_RE);
    if (altMatch) {
      for (const altEntry of splitAlternativeEntries(altMatch[1])) {
        altAndCollapsedExpanded.push({
          text: altEntry,
          hadBullet: true,
          isAlternative: true
        });
      }
      continue;
    }
    if (hasExplicitIngredientHeader) {
      const splitSegs = splitCollapsedIngredientLine(item.text);
      splitSegs.forEach((seg, idx) => {
        altAndCollapsedExpanded.push({
          text: seg,
          hadBullet: idx === 0 ? item.hadBullet : false,
          isAlternative: item.isAlternative
        });
      });
    } else {
      altAndCollapsedExpanded.push(item);
    }
  }

  const splitCandidates = [];
  for (const item of altAndCollapsedExpanded) {
    if (item.isAlternative) {
      splitCandidates.push(item);
      continue;
    }
    const splitParts = splitInlineCommasAndPairs(item.text, hasExplicitIngredientHeader, matchFn);
    splitParts.forEach((part, idx) => {
      splitCandidates.push({
        text: part,
        hadBullet: splitParts.length === 1 ? item.hadBullet : (idx === 0 ? item.hadBullet : true),
        isAlternative: false
      });
    });
  }

  const finalItems = [];
  for (const cand of splitCandidates) {
    const c = cand.text.replace(LEADING_DECORATION_RE, '').replace(/\s+/g, ' ').trim();
    if (!c) continue;
    if (isSectionHeaderFn && isSectionHeaderFn(c)) continue;

    const hasQty = LEADING_QUANTITY_RE.test(c);
    if (isInstructionOrProse(c, hasQty)) continue;

    if (hasQty) {
      finalItems.push({ text: c, isAlternative: Boolean(cand.isAlternative) });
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

    if (!matchedOk && hasExplicitIngredientHeader) {
      if ((cand.isAlternative || cand.hadBullet || UNCOUNTED_QTY_WORD_RE.test(c)) && isCleanExplicitBulletIngredient(c)) {
        matchedOk = true;
      }
    }

    if (matchedOk) {
      finalItems.push({ text: c, isAlternative: Boolean(cand.isAlternative) });
    }
  }

  return {
    title,
    servings,
    lines: finalItems.map(x => x.text),
    items: finalItems
  };
}
