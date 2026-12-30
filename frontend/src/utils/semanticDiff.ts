/**
 * LaTeX-aware Semantic Sentence Aligner & Focus Diff engine
 * Co-designed by Antigravity + Codex (codex-ux-critic):
 *   Syntax protection -> Stable anchors & move detection -> Local 1:1 / 1:2 / 2:1 / insert / delete DP
 *   -> Low-confidence coarse fallback -> Stable clause-boundary common-context extraction.
 */

export type SemanticChangeKind =
  | 'unchanged'
  | 'rewrite'
  | 'split'       // 1 -> 2+
  | 'merge'       // 2+ -> 1
  | 'insert'      // 0 -> 1+
  | 'delete'      // 1+ -> 0
  | 'move'        // moved unchanged
  | 'move_edit'   // moved + edited
  | 'formula_edit'
  | 'block_rewrite'; // coarse honest fallback when alignment is ambiguous

export interface SemanticSentenceUnit {
  id: string;
  kind: SemanticChangeKind;
  kindLabel: string;
  originalSentences: string[];
  revisedSentences: string[];
  /** Optional shared prefix/suffix for clean local phrase-level red->green replacement (never word confetti!) */
  sharedPrefix?: string;
  changedOriginal?: string;
  changedRevised?: string;
  sharedSuffix?: string;
  /** Optional move metadata (1-indexed original -> revised sentence number) */
  moveFrom?: number;
  moveTo?: number;
  isFormula?: boolean;
}

const ABBREVIATIONS = new Set([
  'e.g.', 'i.e.', 'etc.', 'vs.', 'vs', 'cf.', 'al.', 'dr.', 'prof.', 'mr.', 'ms.',
  'fig.', 'figs.', 'eq.', 'eqs.', 'sec.', 'secs.', 'thm.', 'thms.', 'lem.',
  'prop.', 'cor.', 'def.', 'defs.', 'rem.', 'alg.', 'tab.', 'app.', 'no.', 'nos.',
  'vol.', 'vols.', 'w.r.t.', 'i.i.d.', 's.t.', 'a.k.a.', 'p.', 'pp.', 'ch.', 'chaps.',
  'approx.', 'resp.',
]);

interface ProtectedSpan {
  start: number;
  end: number;
  isDisplayMath: boolean;
  isCodeOrFigure?: boolean;
}

/** Find indivisible LaTeX math, macro-argument, citation, footnote, comment, and environment spans so sentence splitting never breaks syntax. */
function findProtectedSpans(text: string): ProtectedSpan[] {
  const spans: ProtectedSpan[] = [];
  const n = text.length;
  let i = 0;

  while (i < n) {
    // LaTeX line comment % ... (not escaped \%)
    if (text[i] === '%' && (i === 0 || text[i - 1] !== '\\')) {
      const nl = text.indexOf('\n', i);
      const end = nl >= 0 ? nl : n;
      spans.push({ start: i, end, isDisplayMath: false });
      i = end;
      continue;
    }
    // Display environments: distinguish genuine display math vs TikZ/tabular code (NEVER feed TikZ to KaTeX!)
    if (text.startsWith('\\begin{', i)) {
      const envMatch = /^\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|alignat\*?|flalign\*?|displaymath|eqnarray\*?|tikzpicture|tabular\*?)\}/.exec(
        text.slice(i),
      );
      if (envMatch) {
        const envName = envMatch[1];
        const endToken = `\\end{${envName}}`;
        const endIdx = text.indexOf(endToken, i + envMatch[0].length);
        const end = endIdx >= 0 ? endIdx + endToken.length : n;
        const isCodeFig = envName === 'tikzpicture' || envName.startsWith('tabular');
        spans.push({ start: i, end, isDisplayMath: !isCodeFig, isCodeOrFigure: isCodeFig });
        i = end;
        continue;
      }
    }
    // $$ ... $$
    if (text[i] === '$' && text[i + 1] === '$') {
      let j = i + 2;
      while (j < n - 1 && !(text[j] === '$' && text[j + 1] === '$' && text[j - 1] !== '\\')) j++;
      const end = j < n - 1 ? j + 2 : n;
      spans.push({ start: i, end, isDisplayMath: true });
      i = end;
      continue;
    }
    // \[ ... \]
    if (text[i] === '\\' && text[i + 1] === '[') {
      const endIdx = text.indexOf('\\]', i + 2);
      const end = endIdx >= 0 ? endIdx + 2 : n;
      spans.push({ start: i, end, isDisplayMath: true });
      i = end;
      continue;
    }
    // \( ... \)
    if (text[i] === '\\' && text[i + 1] === '(') {
      const endIdx = text.indexOf('\\)', i + 2);
      const end = endIdx >= 0 ? endIdx + 2 : n;
      spans.push({ start: i, end, isDisplayMath: false });
      i = end;
      continue;
    }
    // Inline $ ... $
    if (text[i] === '$' && (i === 0 || text[i - 1] !== '\\')) {
      let j = i + 1;
      while (j < n && !(text[j] === '$' && text[j - 1] !== '\\')) j++;
      const end = j < n ? j + 1 : n;
      spans.push({ start: i, end, isDisplayMath: false });
      i = end;
      continue;
    }
    // Protect \cite{...}, \ref{...}, \footnote{...}, \emph{...}, \textbf{...}, \caption{...}, \url{...}
    if (text[i] === '\\') {
      const cmdMatch =
        /^\\(?:[a-zA-Z]*cite[a-zA-Z]*|(?:eq|c|C|auto|page|name|v)?ref|label|url|href|footnote|emph|textbf|textit|textsc|caption)\*?(?:\[[^\]]*\])*\{/.exec(
          text.slice(i),
        );
      if (cmdMatch) {
        let depth = 1;
        let j = i + cmdMatch[0].length;
        while (j < n && depth > 0) {
          if (text[j] === '\\') {
            j += 2;
            continue;
          }
          if (text[j] === '{') depth++;
          else if (text[j] === '}') depth--;
          j++;
        }
        spans.push({ start: i, end: j, isDisplayMath: false });
        i = j;
        continue;
      }
    }
    i++;
  }
  return spans;
}

/** Split academic English/Chinese + LaTeX text into syntax-safe semantic sentences & display-formula segments. */
export function splitSemanticSentences(raw: string): Array<{ text: string; isDisplayMath: boolean }> {
  const text = raw.trim();
  if (!text) return [];

  const spans = findProtectedSpans(text);
  const insideSpan = (pos: number) => spans.find((s) => pos >= s.start && pos < s.end);
  const segments: Array<{ text: string; isDisplayMath: boolean }> = [];

  let cursor = 0;
  let i = 0;
  const n = text.length;

  const flushProse = (endPos: number) => {
    const piece = text.slice(cursor, endPos).trim();
    if (piece) segments.push({ text: piece, isDisplayMath: false });
    cursor = endPos;
  };

  while (i < n) {
    const sp = insideSpan(i);
    if (sp) {
      if (sp.isDisplayMath || sp.isCodeOrFigure) {
        flushProse(sp.start);
        const piece = text.slice(sp.start, sp.end).trim();
        if (piece) segments.push({ text: piece, isDisplayMath: sp.isDisplayMath });
        cursor = sp.end;
      }
      i = sp.end;
      continue;
    }

    // Blank line paragraph boundary
    if (text[i] === '\n' && text[i + 1] === '\n') {
      flushProse(i);
      while (i < n && (text[i] === '\n' || text[i] === '\r' || text[i] === ' ')) i++;
      cursor = i;
      continue;
    }

    const ch = text[i];
    const isCjkEnd = ch === '。' || ch === '！' || ch === '？';
    const isAsciiEnd = ch === '.' || ch === '!' || ch === '?';

    if (isCjkEnd) {
      let end = i + 1;
      while (end < n && /['"”’）)\]]/.test(text[end])) end++;
      flushProse(end);
      i = end;
      continue;
    }

    if (isAsciiEnd) {
      // Decimal like 3.14 or version 2.0
      if (ch === '.' && i > 0 && /\d/.test(text[i - 1]) && i + 1 < n && /\d/.test(text[i + 1])) {
        i++;
        continue;
      }
      // Check trailing closing quote/paren followed by whitespace or end
      let end = i + 1;
      while (end < n && /['"”’)\]]/.test(text[end])) end++;
      const atBoundary = end >= n || /\s/.test(text[end]);
      if (atBoundary) {
        // Check abbreviations like (Fig. 1), (e.g., foo), (Sec. 2) — strip leading opening parens/brackets!
        const preceding = text.slice(Math.max(cursor, i - 14), i + 1);
        const rawLastToken = preceding.split(/\s+/).pop()?.toLowerCase() ?? '';
        const lastToken = rawLastToken.replace(/^[([{"'“‘]+/, '');
        const isInitial = ch === '.' && /(?:^|[\s([{"'])[A-Z]\.$/.test(preceding);
        const isEllipsis = ch === '.' && text[i + 1] === '.';
        if (!ABBREVIATIONS.has(lastToken) && !isInitial && !isEllipsis) {
          flushProse(end);
          while (end < n && /\s/.test(text[end]) && text[end] !== '\n') end++;
          cursor = end;
          i = end;
          continue;
        }
      }
    }
    i++;
  }

  flushProse(n);
  return segments;
}

function normalizeForCompare(s: string): string {
  return s
    .toLowerCase()
    .replace(/\\[a-zA-Z]+\*?/g, ' ')
    .replace(/[^a-z0-9\u4e00-\u9fff]+/g, ' ')
    .trim();
}

function tokenSet(s: string): Set<string> {
  const norm = normalizeForCompare(s);
  if (!norm) return new Set();
  return new Set(norm.split(' ').filter((w) => w.length >= 2 || /[\u4e00-\u9fff]/.test(w)));
}

interface SentenceFeatures {
  trimmed: string;
  norm: string;
  tokens: Set<string>;
  citeKeys: Set<string>;
  isDisplayMath: boolean;
}

function buildSentenceFeatures(text: string, isDisplayMath: boolean): SentenceFeatures {
  const norm = normalizeForCompare(text);
  const tokens = norm
    ? new Set(norm.split(' ').filter((w) => w.length >= 2 || /[\u4e00-\u9fff]/.test(w)))
    : new Set<string>();
  const citeKeys = new Set(text.match(/\\(?:[a-zA-Z]*cite[a-zA-Z]*|(?:eq|c|C|auto|page)?ref)\*?(?:\[[^\]]*\]){0,2}\{[^}]+\}/g) ?? []);
  return { trimmed: text.trim(), norm, tokens, citeKeys, isDisplayMath };
}

function featureSimilarity(a: SentenceFeatures, b: SentenceFeatures): number {
  if (!a.norm && !b.norm) return 1;
  if (a.norm === b.norm) return 1;
  if (a.tokens.size === 0 || b.tokens.size === 0) return 0;
  let inter = 0;
  for (const w of a.tokens) {
    if (b.tokens.has(w)) inter++;
  }
  const dice = (2 * inter) / (a.tokens.size + b.tokens.size);
  let keyBonus = 0;
  if (a.citeKeys.size > 0 && b.citeKeys.size > 0) {
    let kInter = 0;
    for (const k of a.citeKeys) if (b.citeKeys.has(k)) kInter++;
    keyBonus = 0.15 * (kInter / Math.max(a.citeKeys.size, b.citeKeys.size));
  }
  return Math.min(1, dice + keyBonus);
}

/** Semantic similarity between two sentences (combines token Dice + math/citation key overlap). */
function sentenceSimilarity(a: string, b: string): number {
  return featureSimilarity(buildSentenceFeatures(a, false), buildSentenceFeatures(b, false));
}

/**
 * Extract clean common prefix & suffix for a single 1->1 rewritten sentence ONLY when:
 *   - Split lands on clean word boundaries (never inside LaTeX macros or $...$),
 *   - Shared context is genuinely meaningful (>= 3 words) and avoids creating fragments!
 * Otherwise returns undefined so the UI displays the clean full red -> green sentence pair.
 */
function extractSharedClauseContext(
  orig: string,
  rev: string,
): { prefix: string; changedOrig: string; changedRev: string; suffix: string } | null {
  // Never slice inside formulas or very short sentences
  if (orig.length < 48 || rev.length < 48) return null;

  // Tokenize keeping whitespace chunks AND keeping $...$, \(...\), \citep[...][...]{...} atomic!
  const atomicRe =
    /\$\$[\s\S]*?\$\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]|\$(?:[^$\\]|\\.)+\$|\\[a-zA-Z]+\*?(?:\[[^\]]*\]){0,2}(?:\{(?:[^{}]|\{[^{}]*\})*\})?|\S+|\s+/g;
  const a = orig.match(atomicRe) ?? [];
  const b = rev.match(atomicRe) ?? [];
  if (a.length < 8 || b.length < 8) return null;

  let pre = 0;
  const maxPre = Math.min(a.length, b.length);
  while (pre < maxPre && a[pre] === b[pre]) pre++;

  let suf = 0;
  const maxSuf = Math.min(a.length - pre, b.length - pre);
  while (suf < maxSuf && a[a.length - 1 - suf] === b[b.length - 1 - suf]) suf++;

  const prefix = a.slice(0, pre).join('').trimEnd();
  const suffix = suf > 0 ? a.slice(a.length - suf).join('').trimStart() : '';
  const changedOrig = a.slice(pre, a.length - suf).join('').trim();
  const changedRev = b.slice(pre, b.length - suf).join('').trim();

  if (!changedOrig || !changedRev) return null;
  const sharedLen = prefix.length + suffix.length;
  const minTotal = Math.min(orig.length, rev.length);

  // Only compress when shared context saves at least 28% and has >= 22 chars of real text
  if (sharedLen < 22 || sharedLen / minTotal < 0.28) return null;
  // Require changed span to be a meaningful coherent clause (not a tiny 1-char typo)
  if (changedOrig.length < 4 && changedRev.length < 4) return null;

  return { prefix, changedOrig, changedRev, suffix };
}

/**
 * Align original and revised text into compact, high-confidence Semantic Sentence Units.
 * Supports: unchanged, 1->1 rewrite (with optional clause-level context compression),
 * 1->2 split, 2->1 merge, insert, delete, move / move_edit, formula_edit, and honest block_rewrite fallback.
 */
export function alignSemanticSentenceUnits(original: string, revised: string): SemanticSentenceUnit[] {
  const origSegs = splitSemanticSentences(original);
  const revSegs = splitSemanticSentences(revised);

  if (origSegs.length === 0 && revSegs.length === 0) return [];
  if (origSegs.length === 0) {
    return revSegs.map((s, idx) => ({
      id: `ins-${idx}`,
      kind: 'insert',
      kindLabel: '新增',
      originalSentences: [],
      revisedSentences: [s.text],
      isFormula: s.isDisplayMath,
    }));
  }
  if (revSegs.length === 0) {
    return origSegs.map((s, idx) => ({
      id: `del-${idx}`,
      kind: 'delete',
      kindLabel: '删除',
      originalSentences: [s.text],
      revisedSentences: [],
      isFormula: s.isDisplayMath,
    }));
  }

  const m = origSegs.length;
  const n = revSegs.length;

  // Precompute per-sentence features ONCE (eliminates O(m*n) repeated regex + Set construction)
  const origFeats = origSegs.map((s) => buildSentenceFeatures(s.text, s.isDisplayMath));
  const revFeats = revSegs.map((s) => buildSentenceFeatures(s.text, s.isDisplayMath));

  // Fast bounded path for very large passages (m*n > 4000 -> trim exact prefix/suffix, then banded or coarse fallback)
  if (m * n > 4000) {
    let pre = 0;
    while (pre < m && pre < n && origFeats[pre].trimmed === revFeats[pre].trimmed) pre++;
    let suf = 0;
    while (suf < m - pre && suf < n - pre && origFeats[m - 1 - suf].trimmed === revFeats[n - 1 - suf].trimmed) suf++;
    const out: SemanticSentenceUnit[] = [];
    for (let k = 0; k < pre; k++) {
      out.push({
        id: `pre-${k}`,
        kind: 'unchanged',
        kindLabel: '未改动',
        originalSentences: [origSegs[k].text],
        revisedSentences: [revSegs[k].text],
        isFormula: origSegs[k].isDisplayMath,
      });
    }
    const midOrig = origSegs.slice(pre, m - suf);
    const midRev = revSegs.slice(pre, n - suf);
    if (midOrig.length > 0 || midRev.length > 0) {
      if (midOrig.length * midRev.length <= 4000) {
        const midUnits = alignSemanticSentenceUnits(
          midOrig.map((s) => s.text).join('\n'),
          midRev.map((s) => s.text).join('\n'),
        );
        midUnits.forEach((u, idx) => out.push({ ...u, id: `mid-${idx}` }));
      } else {
        out.push({
          id: 'block-large-0',
          kind: 'block_rewrite',
          kindLabel: '整段重构',
          originalSentences: midOrig.map((s) => s.text),
          revisedSentences: midRev.map((s) => s.text),
        });
      }
    }
    for (let k = m - suf; k < m; k++) {
      const rk = n - suf + (k - (m - suf));
      out.push({
        id: `suf-${k}`,
        kind: 'unchanged',
        kindLabel: '未改动',
        originalSentences: [origSegs[k].text],
        revisedSentences: [revSegs[rk].text],
        isFormula: origSegs[k].isDisplayMath,
      });
    }
    return out;
  }

  // DP alignment supporting:
  //   (1,1) match/rewrite, (1,2) split, (2,1) merge, (1,0) delete, (0,1) insert
  type MoveOp = '1:1' | '1:2' | '2:1' | '1:0' | '0:1';
  const dp: number[][] = Array.from({ length: m + 1 }, () => Array(n + 1).fill(-1e9));
  const bt: (MoveOp | null)[][] = Array.from({ length: m + 1 }, () => Array(n + 1).fill(null));
  dp[0][0] = 0;

  // Precompute pair similarities only once
  const simGrid: Float32Array[] = Array.from({ length: m }, (_, i) => {
    const row = new Float32Array(n);
    for (let j = 0; j < n; j++) {
      row[j] =
        origFeats[i].isDisplayMath !== revFeats[j].isDisplayMath
          ? -0.25
          : featureSimilarity(origFeats[i], revFeats[j]);
    }
    return row;
  });

  const allowUnrelated11 = m === 1 && n === 1;

  for (let i = 0; i <= m; i++) {
    for (let j = 0; j <= n; j++) {
      if (i === 0 && j === 0) continue;

      // 1:0 delete
      if (i > 0) {
        const sc = dp[i - 1][j] - 0.12;
        if (sc > dp[i][j]) {
          dp[i][j] = sc;
          bt[i][j] = '1:0';
        }
      }
      // 0:1 insert
      if (j > 0) {
        const sc = dp[i][j - 1] - 0.12;
        if (sc > dp[i][j]) {
          dp[i][j] = sc;
          bt[i][j] = '0:1';
        }
      }
      // 1:1 align — require minimum similarity >= 0.14 on multi-sentence passages so cross-position moves are NOT masked!
      if (i > 0 && j > 0) {
        const sim = simGrid[i - 1][j - 1];
        if (allowUnrelated11 || sim >= 0.14) {
          const exactBonus = origFeats[i - 1].trimmed === revFeats[j - 1].trimmed ? 0.45 : 0;
          const sc = dp[i - 1][j - 1] + sim + exactBonus - 0.08;
          if (sc > dp[i][j]) {
            dp[i][j] = sc;
            bt[i][j] = '1:1';
          }
        }
      }
      // 1:2 split (1 original -> 2 revised)
      if (i > 0 && j > 1 && !origFeats[i - 1].isDisplayMath && !revFeats[j - 2].isDisplayMath && !revFeats[j - 1].isDisplayMath) {
        if (simGrid[i - 1][j - 2] >= 0.1 || simGrid[i - 1][j - 1] >= 0.1) {
          const combined = `${revSegs[j - 2].text} ${revSegs[j - 1].text}`;
          const sim = featureSimilarity(origFeats[i - 1], buildSentenceFeatures(combined, false));
          if (sim >= 0.34) {
            const sc = dp[i - 1][j - 2] + sim * 1.15 - 0.1;
            if (sc > dp[i][j]) {
              dp[i][j] = sc;
              bt[i][j] = '1:2';
            }
          }
        }
      }
      // 2:1 merge (2 original -> 1 revised)
      if (i > 1 && j > 0 && !origFeats[i - 2].isDisplayMath && !origFeats[i - 1].isDisplayMath && !revFeats[j - 1].isDisplayMath) {
        if (simGrid[i - 2][j - 1] >= 0.1 || simGrid[i - 1][j - 1] >= 0.1) {
          const combined = `${origSegs[i - 2].text} ${origSegs[i - 1].text}`;
          const sim = featureSimilarity(buildSentenceFeatures(combined, false), revFeats[j - 1]);
          if (sim >= 0.34) {
            const sc = dp[i - 2][j - 1] + sim * 1.15 - 0.1;
            if (sc > dp[i][j]) {
              dp[i][j] = sc;
              bt[i][j] = '2:1';
            }
          }
        }
      }
    }
  }

  // Backtrack raw steps
  interface RawStep {
    op: MoveOp;
    origIdx: number[];
    revIdx: number[];
  }
  const steps: RawStep[] = [];
  let ci = m;
  let cj = n;
  while (ci > 0 || cj > 0) {
    const op = bt[ci][cj];
    if (op === '1:1') {
      steps.push({ op, origIdx: [ci - 1], revIdx: [cj - 1] });
      ci -= 1;
      cj -= 1;
    } else if (op === '1:2') {
      steps.push({ op, origIdx: [ci - 1], revIdx: [cj - 2, cj - 1] });
      ci -= 1;
      cj -= 2;
    } else if (op === '2:1') {
      steps.push({ op, origIdx: [ci - 2, ci - 1], revIdx: [cj - 1] });
      ci -= 2;
      cj -= 1;
    } else if (op === '1:0') {
      steps.push({ op, origIdx: [ci - 1], revIdx: [] });
      ci -= 1;
    } else {
      steps.push({ op: '0:1', origIdx: [], revIdx: [cj - 1] });
      cj -= 1;
    }
  }
  steps.reverse();

  // Detect cross-position MOVES: match unmatched deleted original sentence with unmatched inserted revised sentence!
  const delStepIdxs = steps.map((s, idx) => (s.op === '1:0' ? idx : -1)).filter((x) => x >= 0);
  const insStepIdxs = steps.map((s, idx) => (s.op === '0:1' ? idx : -1)).filter((x) => x >= 0);
  const consumedDel = new Set<number>();
  const movedIntoIns = new Map<number, { origIdx: number; sim: number }>();

  for (const di of delStepIdxs) {
    const oIdx = steps[di].origIdx[0];
    let bestIns = -1;
    let bestSim = 0.62;
    for (const ii of insStepIdxs) {
      if (movedIntoIns.has(ii)) continue;
      const rIdx = steps[ii].revIdx[0];
      const sim = sentenceSimilarity(origSegs[oIdx].text, revSegs[rIdx].text);
      if (sim > bestSim) {
        bestSim = sim;
        bestIns = ii;
      }
    }
    if (bestIns >= 0) {
      consumedDel.add(di);
      movedIntoIns.set(bestIns, { origIdx: oIdx, sim: bestSim });
    }
  }

  // Materialize SemanticSentenceUnits
  const units: SemanticSentenceUnit[] = [];
  let matchedStrong = 0;
  let totalChangedPairs = 0;

  steps.forEach((st, idx) => {
    if (consumedDel.has(idx)) return;

    const moveMatch = movedIntoIns.get(idx);
    if (moveMatch) {
      const origTxt = origSegs[moveMatch.origIdx].text;
      const revTxt = revSegs[st.revIdx[0]].text;
      const identical = origTxt.trim() === revTxt.trim();
      units.push({
        id: `u-${idx}`,
        kind: identical ? 'move' : 'move_edit',
        kindLabel: identical ? '移位' : '移位改写',
        originalSentences: [origTxt],
        revisedSentences: [revTxt],
        moveFrom: moveMatch.origIdx + 1,
        moveTo: st.revIdx[0] + 1,
      });
      matchedStrong++;
      totalChangedPairs++;
      return;
    }

    const origTexts = st.origIdx.map((k) => origSegs[k].text);
    const revTexts = st.revIdx.map((k) => revSegs[k].text);
    const isFormula =
      st.origIdx.some((k) => origSegs[k].isDisplayMath) || st.revIdx.some((k) => revSegs[k].isDisplayMath);

    if (st.op === '1:0') {
      units.push({
        id: `u-${idx}`,
        kind: 'delete',
        kindLabel: '删除',
        originalSentences: origTexts,
        revisedSentences: [],
        isFormula,
      });
      totalChangedPairs++;
      return;
    }

    if (st.op === '0:1') {
      units.push({
        id: `u-${idx}`,
        kind: 'insert',
        kindLabel: '新增',
        originalSentences: [],
        revisedSentences: revTexts,
        isFormula,
      });
      totalChangedPairs++;
      return;
    }

    if (st.op === '1:2') {
      units.push({
        id: `u-${idx}`,
        kind: 'split',
        kindLabel: '拆句 1→2',
        originalSentences: origTexts,
        revisedSentences: revTexts,
      });
      matchedStrong++;
      totalChangedPairs++;
      return;
    }

    if (st.op === '2:1') {
      units.push({
        id: `u-${idx}`,
        kind: 'merge',
        kindLabel: '合句 2→1',
        originalSentences: origTexts,
        revisedSentences: revTexts,
      });
      matchedStrong++;
      totalChangedPairs++;
      return;
    }

    // 1:1 case
    const o = origTexts[0];
    const r = revTexts[0];
    if (o.trim() === r.trim()) {
      units.push({
        id: `u-${idx}`,
        kind: 'unchanged',
        kindLabel: '未改动',
        originalSentences: [o],
        revisedSentences: [r],
        isFormula,
      });
      matchedStrong++;
      return;
    }

    const sim = sentenceSimilarity(o, r);
    if (sim >= 0.25) matchedStrong++;
    totalChangedPairs++;

    if (isFormula) {
      units.push({
        id: `u-${idx}`,
        kind: 'formula_edit',
        kindLabel: '公式调整',
        originalSentences: [o],
        revisedSentences: [r],
        isFormula: true,
      });
      return;
    }

    const shared = extractSharedClauseContext(o, r);
    units.push({
      id: `u-${idx}`,
      kind: 'rewrite',
      kindLabel: shared ? '局部改写' : '整句改写',
      originalSentences: [o],
      revisedSentences: [r],
      sharedPrefix: shared?.prefix,
      changedOriginal: shared?.changedOrig,
      changedRevised: shared?.changedRev,
      sharedSuffix: shared?.suffix,
    });
  });

  // Honest low-confidence fallback: if multi-sentence paragraph was completely rewritten from scratch
  // with almost zero sentence-level alignment, avoid misleading fake pairings and show ONE clean block pair!
  const totalSegs = Math.max(m, n);
  if (totalSegs >= 3 && totalChangedPairs >= 3 && matchedStrong === 0) {
    return [
      {
        id: 'block-rewrite-0',
        kind: 'block_rewrite',
        kindLabel: '整段重构',
        originalSentences: origSegs.map((s) => s.text),
        revisedSentences: revSegs.map((s) => s.text),
      },
    ];
  }

  return units;
}
