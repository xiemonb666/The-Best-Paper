/**
 * Shared LaTeX / BibTeX text utilities:
 *  - decodeBibtexLatex: converts TeX diacritics (e.g. B{\'e}zenac -> Bézenac) cleanly
 *  - safeSnippetSlice: truncates strings without chopping inside $...$, \(...\), or \cmd{...}
 */

const ACCENT_MAP: Record<string, Record<string, string>> = {
  "'": { a: 'á', e: 'é', i: 'í', o: 'ó', u: 'ú', y: 'ý', c: 'ć', n: 'ń', s: 'ś', z: 'ź', A: 'Á', E: 'É', I: 'Í', O: 'Ó', U: 'Ú', Y: 'Ý', C: 'Ć', N: 'Ń', S: 'Ś', Z: 'Ź' },
  '`': { a: 'à', e: 'è', i: 'ì', o: 'ò', u: 'ù', A: 'À', E: 'È', I: 'Ì', O: 'Ò', U: 'Ù' },
  '"': { a: 'ä', e: 'ë', i: 'ï', o: 'ö', u: 'ü', y: 'ÿ', A: 'Ä', E: 'Ë', I: 'Ï', O: 'Ö', U: 'Ü', Y: 'Ÿ' },
  '^': { a: 'â', e: 'ê', i: 'î', o: 'ô', u: 'û', A: 'Â', E: 'Ê', I: 'Î', O: 'Ô', U: 'Û' },
  '~': { a: 'ã', n: 'ñ', o: 'õ', A: 'Ã', N: 'Ñ', O: 'Õ' },
  '=': { a: 'ā', e: 'ē', i: 'ī', o: 'ō', u: 'ū', A: 'Ā', E: 'Ē', I: 'Ī', O: 'Ō', U: 'Ū' },
  '.': { z: 'ż', Z: 'Ż', c: 'ċ', C: 'Ċ', g: 'ġ', G: 'Ġ' },
  v: { c: 'č', s: 'š', z: 'ž', r: 'ř', n: 'ň', e: 'ě', C: 'Č', S: 'Š', Z: 'Ž', R: 'Ř', N: 'Ň', E: 'Ě' },
  c: { c: 'ç', C: 'Ç', s: 'ş', S: 'Ş', t: 'ţ', T: 'Ţ' },
  u: { a: 'ă', g: 'ğ', A: 'Ă', G: 'Ğ' },
  H: { o: 'ő', u: 'ű', O: 'Ő', U: 'Ű' },
  r: { a: 'å', u: 'ů', A: 'Å', U: 'Ů' },
};

const SPECIAL_CMD_MAP: Record<string, string> = {
  aa: 'å',
  AA: 'Å',
  ae: 'æ',
  AE: 'Æ',
  oe: 'œ',
  OE: 'Œ',
  o: 'ø',
  O: 'Ø',
  l: 'ł',
  L: 'Ł',
  ss: 'ß',
  i: 'ı',
};

/** Decode BibTeX LaTeX diacritics and protective braces into clean Unicode display text. */
export function decodeBibtexLatex(raw: string): string {
  if (!raw) return '';
  let s = raw;
  // Normalize dotless i/j inside accents: {\'\i} -> {\'i}
  s = s.replace(/\\i\b/g, 'i').replace(/\\j\b/g, 'j');

  // Symbolic accents: {\'e}, {\'{e}}, \'e, \'{e}, {\"u}, etc.
  s = s.replace(/\{?\\(['`"^~=.])\{?([A-Za-z])\}?\}?/g, (m, acc: string, ch: string) => {
    return ACCENT_MAP[acc]?.[ch] ?? m;
  });

  // Letter accents: {\c{c}}, {\v{s}}, \c{c}, \v s, etc.
  s = s.replace(/\{?\\([vcHu r])(?:\{([A-Za-z])\}|\s+([A-Za-z]))\}?/g, (m, acc: string, c1?: string, c2?: string) => {
    const ch = c1 || c2 || '';
    return ACCENT_MAP[acc.trim()]?.[ch] ?? m;
  });

  // Standalone letter commands: {\aa}, {\o}, {\l}, {\ss}, {\ae}, {\oe}
  s = s.replace(/\{?\\(AA|AE|OE|aa|ae|oe|ss|[oOlL])(?:\{\}|\b)\}?/g, (m, cmd: string) => {
    return SPECIAL_CMD_MAP[cmd] ?? m;
  });

  // Common BibTeX punctuation escapes
  s = s
    .replace(/\\&/g, '&')
    .replace(/\\%/g, '%')
    .replace(/\\_/g, '_')
    .replace(/---/g, '—')
    .replace(/--/g, '–')
    .replace(/``/g, '“')
    .replace(/''/g, '”')
    .replace(/~/g, ' ')
    .replace(/[{}]/g, '')
    .replace(/\s{2,}/g, ' ')
    .trim();

  return s;
}

/**
 * Truncate a string containing LaTeX math or commands cleanly without slicing inside
 * `$...$`, `$$...$$`, `\(...\)`, `\[...\]`, or `\cmd{...}` tokens!
 */
export function safeSnippetSlice(text: string, maxLen: number): string {
  if (!text || text.length <= maxLen) return text;
  const atomicRe =
    /\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|(?<!\\)\$(?:[^$\\]|\\.)+?\$|\\[a-zA-Z]+\*?(?:\[[^\]]*\]){0,2}(?:\{(?:[^{}]|\{[^{}]*\})*\})?|\S+|\s+/g;

  let out = '';
  let m: RegExpExecArray | null;
  while ((m = atomicRe.exec(text)) !== null) {
    const tok = m[0];
    if (out.length + tok.length > maxLen) {
      if (out.length === 0) {
        // First token alone exceeds maxLen: keep whole math/command if reasonably short, otherwise hard slice plain word
        if (tok.startsWith('$') || tok.startsWith('\\')) {
          return tok.length <= maxLen * 1.6 ? `${tok}…` : `${text.slice(0, maxLen).replace(/[\$\\{]+$/, '')}…`;
        }
        return `${tok.slice(0, maxLen)}…`;
      }
      break;
    }
    out += tok;
  }
  const trimmed = out.trimEnd();
  return trimmed.length < text.length ? `${trimmed}…` : trimmed;
}
