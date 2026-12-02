const STORE_MONOGRAMS = [
  { key: 'edeka', match: n => n.includes('edeka'), letters: 'E', accent: '#eab308', bg: 'rgba(234, 179, 8, 0.16)', fg: '#fde047' },
  { key: 'lidl', match: n => n.includes('lidl'), letters: 'L', accent: '#3b82f6', bg: 'rgba(59, 130, 246, 0.18)', fg: '#93c5fd' },
  { key: 'rewe', match: n => n.includes('rewe'), letters: 'R', accent: '#ef4444', bg: 'rgba(239, 68, 68, 0.18)', fg: '#fca5a5' },
  { key: 'kaufland', match: n => n.includes('kaufland'), letters: 'K', accent: '#dc2626', bg: 'rgba(220, 38, 38, 0.18)', fg: '#fca5a5' },
  { key: 'dm', match: n => /\bdm\b/i.test(n) || (n.includes('dm') && !n.includes('edeka')), letters: 'dm', accent: '#818cf8', bg: 'rgba(129, 140, 248, 0.18)', fg: '#c7d2fe' },
  { key: 'netto', match: n => n.includes('netto'), letters: 'N', accent: '#f59e0b', bg: 'rgba(245, 158, 11, 0.18)', fg: '#fcd34d' },
  { key: 'penny', match: n => n.includes('penny'), letters: 'P', accent: '#f43f5e', bg: 'rgba(244, 63, 94, 0.18)', fg: '#fda4af' },
  { key: 'aldi', match: n => n.includes('aldi'), letters: 'A', accent: '#0ea5e9', bg: 'rgba(14, 165, 233, 0.18)', fg: '#7dd3fc' },
  { key: 'mueller', match: n => n.includes('müller') || n.includes('mueller'), letters: 'M', accent: '#fb923c', bg: 'rgba(251, 146, 60, 0.18)', fg: '#fdba74' },
  { key: 'selgros', match: n => n.includes('selgros'), letters: 'S', accent: '#ef4444', bg: 'rgba(239, 68, 68, 0.18)', fg: '#fca5a5' },
  { key: 'rossmann', match: n => n.includes('rossmann'), letters: 'Ro', accent: '#e11d48', bg: 'rgba(225, 29, 72, 0.18)', fg: '#fda4af' },
  { key: 'metro', match: n => n.includes('metro'), letters: 'Me', accent: '#38bdf8', bg: 'rgba(56, 189, 248, 0.18)', fg: '#bae6fd' },
  { key: 'payback', match: n => n.includes('payback'), letters: 'PB', accent: '#0055a5', bg: 'rgba(0, 85, 165, 0.24)', fg: '#93c5fd' }
];

const CUSTOM_PALETTE = [
  { accent: '#38bdf8', bg: 'rgba(56, 189, 248, 0.18)', fg: '#bae6fd' },
  { accent: '#22c55e', bg: 'rgba(34, 197, 94, 0.18)', fg: '#86efac' },
  { accent: '#a855f7', bg: 'rgba(168, 85, 247, 0.18)', fg: '#d8b4fe' },
  { accent: '#14b8a6', bg: 'rgba(20, 184, 166, 0.18)', fg: '#5eead4' },
  { accent: '#f59e0b', bg: 'rgba(245, 158, 11, 0.18)', fg: '#fcd34d' },
  { accent: '#ec4899', bg: 'rgba(236, 72, 153, 0.18)', fg: '#f9a8d4' }
];

function extractCustomLetters(rawName) {
  const cleaned = String(rawName || '').trim();
  if (!cleaned) return '?';
  const words = cleaned.split(/[\s\-_/]+/).filter(Boolean);
  if (words.length >= 2) {
    const first = Array.from(words[0]).find(ch => /[a-z0-9äöüß]/i.test(ch));
    const second = Array.from(words[1]).find(ch => /[a-z0-9äöüß]/i.test(ch));
    if (first && second) return `${first}${second}`.toUpperCase();
  }
  const alnum = Array.from(cleaned).filter(ch => /[a-z0-9äöüß]/i.test(ch));
  if (alnum.length === 0) return '?';
  if (alnum.length >= 2 && /\d/.test(alnum[0])) {
    return `${alnum[0]}${alnum[1]}`.toUpperCase();
  }
  return alnum[0].toUpperCase();
}

export function getStoreMonogramMeta(name = '') {
  const lower = String(name || '').toLowerCase().trim();
  for (const entry of STORE_MONOGRAMS) {
    if (entry.match(lower)) {
      return {
        key: entry.key,
        letters: entry.letters,
        accent: entry.accent,
        bg: entry.bg,
        fg: entry.fg
      };
    }
  }

  let hash = 0;
  for (let i = 0; i < lower.length; i++) {
    hash = ((hash << 5) - hash + lower.charCodeAt(i)) | 0;
  }
  const pal = CUSTOM_PALETTE[Math.abs(hash) % CUSTOM_PALETTE.length];
  return {
    key: 'custom',
    letters: extractCustomLetters(name),
    accent: pal.accent,
    bg: pal.bg,
    fg: pal.fg
  };
}
