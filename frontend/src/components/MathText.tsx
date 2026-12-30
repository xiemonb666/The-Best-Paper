import React, { createContext, useContext, useMemo } from 'react';
import katex from 'katex';

export const LatexMacroContext = createContext<Record<string, string>>({});

interface MathTextProps {
  text: string;
  renderMath: boolean;
  displayBlock?: boolean;
  /** When true (default), turns raw LaTeX text commands (\emph, \textbf, \cite, \cref, etc.) into clean readable typography. */
  beautifyLatex?: boolean;
}

const DISPLAY_MATH_ENVS = new Set([
  'equation',
  'equation*',
  'align',
  'align*',
  'gather',
  'gather*',
  'multline',
  'multline*',
  'alignat',
  'alignat*',
  'xalignat',
  'xalignat*',
  'xxalignat',
  'flalign',
  'flalign*',
  'eqnarray',
  'eqnarray*',
]);

function renderKatexSafe(tex: string, displayMode: boolean, macros: Record<string, string>): string | null {
  try {
    return katex.renderToString(tex, {
      displayMode,
      throwOnError: true,
      strict: false,
      trust: false,
      macros: { ...macros },
    });
  } catch {
    return null;
  }
}

/** Read a balanced delimited group starting at `start` (where `src[start] === open`). Returns end index (exclusive) or -1. */
function readBalanced(src: string, start: number, open: string, close: string): number {
  if (start >= src.length || src[start] !== open) return -1;
  let depth = 0;
  let i = start;
  while (i < src.length) {
    const ch = src[i];
    if (ch === '\\' && i + 1 < src.length) {
      i += 2;
      continue;
    }
    if (ch === open) depth++;
    else if (ch === close) {
      depth--;
      if (depth === 0) return i + 1;
    }
    i++;
  }
  return -1;
}

/** Skip optional spaces/tabs (not double newlines). */
function skipSpaces(src: string, pos: number): number {
  let i = pos;
  while (i < src.length && (src[i] === ' ' || src[i] === '\t')) i++;
  return i;
}

/** Normalize LaTeX display environments so KaTeX renders multi-line align/alignat/gather cleanly without leaking column counts or \label{}. */
export function prepareDisplayMathForKatex(raw: string): string {
  const cleaned = raw.replace(/\\label\{[^{}]*\}/g, '').trim();
  const alignatM = cleaned.match(
    /^\\begin\{(alignat|xalignat|xxalignat)\*?\}\s*(?:\{[^{}]*\})\s*([\s\S]*?)\\end\{\1\*?\}$/,
  );
  if (alignatM) {
    return `\\begin{aligned}${alignatM[2].trim()}\\end{aligned}`;
  }
  const alignM = cleaned.match(/^\\begin\{(align|flalign|eqnarray)\*?\}([\s\S]*?)\\end\{\1\*?\}$/);
  if (alignM) {
    return `\\begin{aligned}${alignM[2].trim()}\\end{aligned}`;
  }
  const gatherM = cleaned.match(/^\\begin\{(gather|multline)\*?\}([\s\S]*?)\\end\{\1\*?\}$/);
  if (gatherM) {
    return `\\begin{gathered}${gatherM[2].trim()}\\end{gathered}`;
  }
  return cleaned
    .replace(/^\s*\$\$|\$\$\s*$/g, '')
    .replace(/^\s*\\\[|\\\]\s*$/g, '')
    .replace(/^\\begin\{equation\*?\}|\\end\{equation\*?\}$/g, '')
    .trim();
}

/** Strip balanced `\parbox[pos]{width}{body}` -> `body` without greedy over-matching! */
function unwrapParboxes(src: string): string {
  let out = '';
  let i = 0;
  while (i < src.length) {
    if (src.startsWith('\\parbox', i) && !/[a-zA-Z]/.test(src[i + 7] || '')) {
      let cur = skipSpaces(src, i + 7);
      // Optional [pos][height][inner-pos]
      while (cur < src.length && src[cur] === '[') {
        const endOpt = readBalanced(src, cur, '[', ']');
        if (endOpt < 0) break;
        cur = skipSpaces(src, endOpt);
      }
      // Required {width}
      const endWidth = readBalanced(src, cur, '{', '}');
      if (endWidth > 0) {
        const bodyStart = skipSpaces(src, endWidth);
        const endBody = readBalanced(src, bodyStart, '{', '}');
        if (endBody > 0) {
          out += unwrapParboxes(src.slice(bodyStart + 1, endBody - 1));
          i = endBody;
          continue;
        }
      }
    }
    out += src[i];
    i++;
  }
  return out;
}

/** Strip outer LaTeX layout noise while preserving exact numeric prose like `$p$ = 0.05` and replacing `Fig.~\ref{}` ties! */
function cleanPlainTextChunk(raw: string): string {
  let s = raw;
  s = s.replace(/\\begin\{(?:abstract|quote|quotation|center|itemize|enumerate)\}(?:\[[^\]]*\])?\s*/g, '');
  s = s.replace(/\s*\\end\{(?:abstract|quote|quotation|center|itemize|enumerate)\}/g, '');
  s = s.replace(
    /\\begin\{(?:theorem|lemma|proposition|corollary|definition|assumption|remark|proof|example|claim)\*?\}(?:\[([^\]]*)\])?\s*/g,
    (_, opt) => (opt ? `[${opt}] ` : ''),
  );
  s = s.replace(/\s*\\end\{(?:theorem|lemma|proposition|corollary|definition|assumption|remark|proof|example|claim)\*?\}/g, '');
  s = s.replace(/\\(?:centering|noindent|smallskip|medskip|bigskip|hfill|vfill|quad|qquad)\b\s*/g, ' ');
  s = s.replace(/\\(?:section|subsection|subsubsection|paragraph)\*?\{([^{}]*)\}/g, '$1');
  s = s.replace(/\\item(?:\[[^\]]*\])?\s+/g, '• ');
  s = s
    .replace(/``/g, '“')
    .replace(/''/g, '”')
    // Non-breaking tie ~ after word, dot, or closing paren and before word or backslash (e.g., Fig.~\ref{...}, Eq.~(1)), NOT ~50%!
    .replace(/(?<=[\w.)])~(?=[\w\\(])/g, '\u00A0')
    .replace(/\\%/g, '%')
    .replace(/\\&/g, '&')
    .replace(/\\\$/g, '$');
  return s;
}

/** Strip simple LaTeX formatting inside citation pre/post notes (e.g. `\emph{see}` -> `see`). */
function stripInlineCmdsForNote(note: string): string {
  let s = note.trim();
  for (let pass = 0; pass < 3; pass++) {
    const next = s.replace(/\\(?:emph|textit|textbf|text|textsc|texttt)\{([^{}]*)\}/g, '$1');
    if (next === s) break;
    s = next;
  }
  return s.replace(/(?<=[\w.)])~(?=[\w\\(])/g, '\u00A0').trim();
}

function renderInlineRichNodes(
  source: string,
  keyPrefix: string,
  macros: Record<string, string>,
  beautifyLatex: boolean,
  depth = 0,
): React.ReactNode[] {
  if (!source) return [];
  if (depth >= 6) {
    return [<React.Fragment key={`${keyPrefix}-d`}>{source}</React.Fragment>];
  }

  const text = beautifyLatex ? unwrapParboxes(source) : source;
  const out: React.ReactNode[] = [];
  let textBuf = '';
  let i = 0;
  let k = 0;

  const flushText = (followedByToken = false) => {
    if (!textBuf) return;
    let rawChunk = textBuf;
    if (beautifyLatex && followedByToken && /[\w.)]~$/.test(rawChunk)) {
      rawChunk = rawChunk.slice(0, -1) + '\u00A0';
    }
    const cleaned = beautifyLatex ? cleanPlainTextChunk(rawChunk) : rawChunk;
    if (cleaned) out.push(<React.Fragment key={`${keyPrefix}-t-${k++}`}>{cleaned}</React.Fragment>);
    textBuf = '';
  };

  const n = text.length;
  while (i < n) {
    const ch = text[i];

    // 1. Display math $$...$$
    if (ch === '$' && text[i + 1] === '$' && (i === 0 || text[i - 1] !== '\\')) {
      let j = i + 2;
      while (j < n - 1 && !(text[j] === '$' && text[j + 1] === '$' && text[j - 1] !== '\\')) j++;
      if (j < n - 1) {
        flushText();
        const raw = text.slice(i, j + 2);
        const tex = prepareDisplayMathForKatex(raw);
        const html = renderKatexSafe(tex, true, macros);
        out.push(
          html ? (
            <span key={`${keyPrefix}-dm-${k++}`} className="katex-inline-display" dangerouslySetInnerHTML={{ __html: html }} />
          ) : (
            <code key={`${keyPrefix}-dmf-${k++}`} className="math-inline-fallback">
              {raw}
            </code>
          ),
        );
        i = j + 2;
        continue;
      }
    }

    // 2. Inline math $...$ (respecting escaped \$ and not opening on whitespace)
    if (ch === '$' && (i === 0 || text[i - 1] !== '\\') && text[i + 1] !== '$' && text[i + 1] !== ' ' && text[i + 1] !== '\t') {
      let j = i + 1;
      while (j < n) {
        if (text[j] === '\\' && j + 1 < n) {
          j += 2;
          continue;
        }
        if (text[j] === '$') break;
        j++;
      }
      if (j < n && j > i + 1 && !/\s/.test(text[j - 1])) {
        flushText(true);
        const raw = text.slice(i, j + 1);
        const inner = text.slice(i + 1, j).replace(/\\label\{[^{}]*\}/g, '').trim();
        const html = renderKatexSafe(inner, false, macros);
        out.push(
          html ? (
            <span key={`${keyPrefix}-im-${k++}`} className="katex-inline" dangerouslySetInnerHTML={{ __html: html }} />
          ) : (
            <code key={`${keyPrefix}-imf-${k++}`} className="math-inline-fallback">
              {raw}
            </code>
          ),
        );
        i = j + 1;
        continue;
      }
    }

    // 3. Backslash constructs: \[...\], \(...\), \begin{mathEnv}, \\, and inline LaTeX commands
    if (ch === '\\') {
      // Display \[ ... \]
      if (text[i + 1] === '[') {
        const endIdx = text.indexOf('\\]', i + 2);
        if (endIdx > i) {
          flushText();
          const raw = text.slice(i, endIdx + 2);
          const tex = prepareDisplayMathForKatex(raw);
          const html = renderKatexSafe(tex, true, macros);
          out.push(
            html ? (
              <span key={`${keyPrefix}-brdm-${k++}`} className="katex-inline-display" dangerouslySetInnerHTML={{ __html: html }} />
            ) : (
              <code key={`${keyPrefix}-brdmf-${k++}`} className="math-inline-fallback">
                {raw}
              </code>
            ),
          );
          i = endIdx + 2;
          continue;
        }
      }

      // Inline \( ... \)
      if (text[i + 1] === '(') {
        const endIdx = text.indexOf('\\)', i + 2);
        if (endIdx > i) {
          flushText();
          const raw = text.slice(i, endIdx + 2);
          const inner = text.slice(i + 2, endIdx).replace(/\\label\{[^{}]*\}/g, '').trim();
          const html = renderKatexSafe(inner, false, macros);
          out.push(
            html ? (
              <span key={`${keyPrefix}-pim-${k++}`} className="katex-inline" dangerouslySetInnerHTML={{ __html: html }} />
            ) : (
              <code key={`${keyPrefix}-pimf-${k++}`} className="math-inline-fallback">
                {raw}
              </code>
            ),
          );
          i = endIdx + 2;
          continue;
        }
      }

      // Linebreak \\
      if (beautifyLatex && text[i + 1] === '\\') {
        flushText();
        out.push(<br key={`${keyPrefix}-br-${k++}`} />);
        i += 2;
        continue;
      }

      // Escaped literal characters (\%, \&, \$, \_, \#)
      if (i + 1 < n && /[%&$#_{}]/.test(text[i + 1])) {
        textBuf += text.slice(i, i + 2);
        i += 2;
        continue;
      }

      // Display math environment \begin{alignat*}{2} ... \end{alignat*}
      if (text.startsWith('\\begin{', i)) {
        const envClose = text.indexOf('}', i + 7);
        if (envClose > i + 7) {
          const envName = text.slice(i + 7, envClose);
          if (DISPLAY_MATH_ENVS.has(envName)) {
            const endToken = `\\end{${envName}}`;
            const endPos = text.indexOf(endToken, envClose + 1);
            if (endPos > envClose) {
              flushText();
              const raw = text.slice(i, endPos + endToken.length);
              const tex = prepareDisplayMathForKatex(raw);
              const html = renderKatexSafe(tex, true, macros);
              out.push(
                html ? (
                  <span key={`${keyPrefix}-env-${k++}`} className="katex-inline-display" dangerouslySetInnerHTML={{ __html: html }} />
                ) : (
                  <code key={`${keyPrefix}-envf-${k++}`} className="math-inline-fallback">
                    {raw}
                  </code>
                ),
              );
              i = endPos + endToken.length;
              continue;
            }
          }
        }
      }

      // Inline LaTeX text / citation / ref commands (when beautifyLatex is true)
      if (beautifyLatex) {
        const cmdM = /^\\([a-zA-Z]+)(\*?)/.exec(text.slice(i));
        if (cmdM) {
          const cmd = cmdM[1];
          const afterCmd = i + cmdM[0].length;

          // \label{...} -> hide
          if (cmd === 'label' && text[afterCmd] === '{') {
            const endArg = readBalanced(text, afterCmd, '{', '}');
            if (endArg > 0) {
              flushText();
              i = endArg;
              continue;
            }
          }

          // Formatting commands that may wrap nested math (e.g. \textbf{Strong $x_i$})
          if (cmd === 'textbf' || cmd === 'emph' || cmd === 'textit' || cmd === 'textsc' || cmd === 'texttt' || cmd === 'url' || cmd === 'text') {
            const argStart = skipSpaces(text, afterCmd);
            if (text[argStart] === '{') {
              const endArg = readBalanced(text, argStart, '{', '}');
              if (endArg > 0) {
                flushText();
                const inner = text.slice(argStart + 1, endArg - 1);
                if (cmd === 'textbf') {
                  out.push(
                    <strong key={`${keyPrefix}-b-${k++}`}>
                      {renderInlineRichNodes(inner, `${keyPrefix}-b${k}`, macros, true, depth + 1)}
                    </strong>,
                  );
                } else if (cmd === 'emph' || cmd === 'textit') {
                  out.push(
                    <em key={`${keyPrefix}-em-${k++}`}>
                      {renderInlineRichNodes(inner, `${keyPrefix}-em${k}`, macros, true, depth + 1)}
                    </em>,
                  );
                } else if (cmd === 'textsc') {
                  out.push(
                    <span key={`${keyPrefix}-sc-${k++}`} style={{ fontVariant: 'small-caps' }}>
                      {renderInlineRichNodes(inner, `${keyPrefix}-sc${k}`, macros, true, depth + 1)}
                    </span>,
                  );
                } else if (cmd === 'texttt' || cmd === 'url') {
                  out.push(
                    <code key={`${keyPrefix}-tt-${k++}`} className="prose-code">
                      {inner}
                    </code>,
                  );
                } else {
                  out.push(
                    <React.Fragment key={`${keyPrefix}-tx-${k++}`}>
                      {renderInlineRichNodes(inner, `${keyPrefix}-tx${k}`, macros, true, depth + 1)}
                    </React.Fragment>,
                  );
                }
                i = endArg;
                continue;
              }
            }
          }

          // Citations with balanced [pre][post]{keys} (fixes \citep[\emph{see}][p. 7]{abc}!)
          if (/^(?:cite|citet|citep|citealp|citeauthor|citeyear|autocite|textcite|parencite)$/.test(cmd)) {
            let cur = afterCmd;
            const opts: string[] = [];
            for (let oi = 0; oi < 2; oi++) {
              const sPos = skipSpaces(text, cur);
              if (text[sPos] === '[') {
                const endOpt = readBalanced(text, sPos, '[', ']');
                if (endOpt > 0) {
                  opts.push(stripInlineCmdsForNote(text.slice(sPos + 1, endOpt - 1)));
                  cur = endOpt;
                  continue;
                }
              }
              break;
            }
            const keyStart = skipSpaces(text, cur);
            if (text[keyStart] === '{') {
              const endKey = readBalanced(text, keyStart, '{', '}');
              if (endKey > 0) {
                flushText(true);
                const tok = text.slice(i, endKey);
                const keys = text
                  .slice(keyStart + 1, endKey - 1)
                  .replace(/\s*,\s*/g, ', ')
                  .trim();
                let renderedCite = keys;
                if (opts.length === 1 && opts[0]) {
                  renderedCite = `${keys}, ${opts[0]}`;
                } else if (opts.length >= 2) {
                  const pre = opts[0] ? `${opts[0]} ` : '';
                  const post = opts[1] ? `, ${opts[1]}` : '';
                  renderedCite = `${pre}${keys}${post}`;
                }
                out.push(
                  <span key={`${keyPrefix}-c-${k++}`} className="cite-chip" title={tok}>
                    [{renderedCite}]
                  </span>,
                );
                i = endKey;
                continue;
              }
            }
          }

          // Cross-references (\ref, \eqref, \cref, \Cref, \autoref, \pageref)
          if (/^(?:cref|Cref|ref|eqref|autoref|pageref)$/.test(cmd)) {
            const keyStart = skipSpaces(text, afterCmd);
            if (text[keyStart] === '{') {
              const endKey = readBalanced(text, keyStart, '{', '}');
              if (endKey > 0) {
                const precedingText = text.slice(Math.max(0, i - 24), i);
                flushText(true);
                const tok = text.slice(i, endKey);
                const rawKey = text.slice(keyStart + 1, endKey - 1).trim();
                const alreadyPrefixed =
                  /\b(?:Theorem|Lemma|Proposition|Corollary|Definition|Figure|Fig\.|Table|Section|Sec\.|Equation|Eq\.|Appendix)[\s~]*$/i.test(
                    precedingText,
                  );
                const isPlainRef = cmd === 'ref' || cmd === 'eqref';
                const pretty =
                  alreadyPrefixed || isPlainRef
                    ? rawKey.replace(/^(?:eq|fig|tab|sec|thm|lem|prop|def|app):/i, '')
                    : rawKey
                        .replace(/^eq:/i, 'Eq. ')
                        .replace(/^fig:/i, 'Fig. ')
                        .replace(/^tab:/i, 'Table ')
                        .replace(/^sec:/i, 'Sec. ')
                        .replace(/^thm:/i, 'Thm. ')
                        .replace(/^lem:/i, 'Lem. ')
                        .replace(/^app:/i, 'App. ');
                out.push(
                  <span key={`${keyPrefix}-r-${k++}`} className="ref-chip" title={tok}>
                    {cmd === 'eqref' ? `(${pretty})` : pretty}
                  </span>,
                );
                i = endKey;
                continue;
              }
            }
          }
        }
      }
    }

    textBuf += ch;
    i++;
  }

  flushText();
  return out;
}

/**
 * Renders inline ($...$, \(...\)) and display ($$...$$, \[...\], equation/align/alignat env)
 * math using locally bundled KaTeX + author LaTeX macros, using a balanced-brace scanner that
 * preserves `\textbf{Strong $x_i$}`, strips `\begin{alignat}{2}` column counts, decodes nested
 * `\citep[\emph{see}][p. 7]{abc}`, handles `Fig.~\ref{...}`, and keeps `$p$ = 0.05` exact.
 */
export const MathText: React.FC<MathTextProps> = ({
  text,
  renderMath,
  displayBlock = false,
  beautifyLatex = true,
}) => {
  const macros = useContext(LatexMacroContext);

  const rendered = useMemo(() => {
    if (!renderMath || !text) return null;

    if (displayBlock) {
      if (/\\parbox\b/.test(text)) {
        const inner = unwrapParboxes(
          text
            .replace(/^\\begin\{(?:equation|align|gather|multline)\*?\}|\\end\{(?:equation|align|gather|multline)\*?\}$/g, '')
            .replace(/\\label\{[^{}]*\}/g, '')
            .trim(),
        );
        return <div className="equation-prose-callout">{renderInlineRichNodes(inner, 'eqp', macros, true)}</div>;
      }

      const stripped = prepareDisplayMathForKatex(text);
      const html = renderKatexSafe(stripped, true, macros);
      if (html) {
        return <div className="katex-display-wrap" dangerouslySetInnerHTML={{ __html: html }} />;
      }
      return <pre className="math-fallback">{text}</pre>;
    }

    return renderInlineRichNodes(text, 'm', macros, beautifyLatex);
  }, [text, renderMath, displayBlock, beautifyLatex, macros]);

  if (!renderMath) {
    return <span className="raw-source-text">{text}</span>;
  }
  return <>{rendered}</>;
};
