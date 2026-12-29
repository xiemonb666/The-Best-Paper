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

/**
 * Matches display math ($$...$$, \[...\], \begin{equation|align|gather|multline}...\end{...})
 * and inline math (\(...\), $...$ including multiline wrapped inline math, strictly respecting escaped \$).
 */
const MATH_TOKEN_RE =
  /(\\begin\{(?:equation|align|gather|multline|alignat)\*?\}[\s\S]+?\\end\{(?:equation|align|gather|multline|alignat)\*?\}|\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\\)\$(?!\s)((?:[^$\\]|\\.)+?)(?<!\s)(?<!\\)\$)/g;

const INLINE_LATEX_RE =
  /(\\emph\{(?:[^{}]|\{[^{}]*\})*\}|\\textit\{(?:[^{}]|\{[^{}]*\})*\}|\\textbf\{(?:[^{}]|\{[^{}]*\})*\}|\\textsc\{(?:[^{}]|\{[^{}]*\})*\}|\\texttt\{(?:[^{}]|\{[^{}]*\})*\}|\\url\{[^{}]*\}|\\text\{(?:[^{}]|\{[^{}]*\})*\}|\\(?:cite|citet|citep|citealp|citeauthor|citeyear)\*?(?:\[[^\]]*\]){0,2}\{[^{}]*\}|\\(?:cref|Cref|ref|eqref|autoref|pageref)\*?\{[^{}]*\}|\\label\{[^{}]*\}|\\\\)/g;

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

/** Normalize LaTeX display environments so KaTeX renders multi-line align/gather cleanly instead of failing on &. */
function prepareDisplayMathForKatex(raw: string): string {
  const cleaned = raw.replace(/\\label\{[^}]*\}/g, '').trim();
  const alignM = cleaned.match(/^\\begin\{(align|alignat|flalign|eqnarray)\*?\}([\s\S]*?)\\end\{\1\*?\}$/);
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

/** Strip outer LaTeX environment wrappers & layout noise in human reading view (source bytes stay untouched!).
 *  v7.0 P0 FIX: NEVER strip `=integer` after inline math (which corrupted `$p$ = 0.05` into `p.05`!).
 */
function cleanOuterLatexNoise(raw: string): string {
  let s = raw;
  s = s.replace(/\\begin\{(?:abstract|quote|quotation|center|itemize|enumerate)\}(?:\[[^\]]*\])?\s*/g, '');
  s = s.replace(/\s*\\end\{(?:abstract|quote|quotation|center|itemize|enumerate)\}/g, '');
  s = s.replace(
    /\\begin\{(?:theorem|lemma|proposition|corollary|definition|assumption|remark|proof|example|claim)\*?\}(?:\[([^\]]*)\])?\s*/g,
    (_, opt) => (opt ? `[${opt}] ` : ''),
  );
  s = s.replace(/\s*\\end\{(?:theorem|lemma|proposition|corollary|definition|assumption|remark|proof|example|claim)\*?\}/g, '');
  s = s.replace(/\\parbox(?:\[[^\]]*\])?\{[^{}]*\}\s*\{([\s\S]*)\}/g, '$1');
  s = s.replace(/\\(?:centering|noindent|smallskip|medskip|bigskip|hfill|vfill|quad|qquad)\b\s*/g, ' ');
  s = s.replace(/\\(?:section|subsection|subsubsection|paragraph)\*?\{([^{}]*)\}/g, '$1');
  s = s.replace(/\\item(?:\[[^\]]*\])?\s+/g, '• ');
  // Typographic quotes, LaTeX non-breaking tie (ONLY between word/ref tokens, NOT ~50%!), escaped %, &, $
  s = s
    .replace(/``/g, '“')
    .replace(/''/g, '”')
    .replace(/(?<=\w)~(?=\w|\\)/g, '\u00A0')
    .replace(/\\%/g, '%')
    .replace(/\\&/g, '&')
    .replace(/\\\$/g, '$');
  return s;
}

function renderInlineNested(inner: string, keyPrefix: string, macros: Record<string, string>, depth: number): React.ReactNode {
  if (depth >= 4) {
    return <>{inner}</>;
  }
  if (inner.includes('$') || inner.includes('\\(')) {
    return <MathText text={inner} renderMath={true} beautifyLatex={true} />;
  }
  return <>{renderBeautifiedProse(inner, keyPrefix, macros, depth + 1)}</>;
}

function renderBeautifiedProse(
  segment: string,
  keyPrefix: string,
  macros: Record<string, string>,
  depth = 0,
): React.ReactNode[] {
  const cleaned = cleanOuterLatexNoise(segment);
  const out: React.ReactNode[] = [];
  let last = 0;
  let m: RegExpExecArray | null;
  // Fresh per-call RegExp avoids shared .lastIndex corruption during recursive \textbf/\emph nesting!
  const inlineRe = new RegExp(INLINE_LATEX_RE.source, 'g');
  let idx = 0;

  while ((m = inlineRe.exec(cleaned)) !== null) {
    if (m.index > last) {
      out.push(<React.Fragment key={`${keyPrefix}-t-${idx++}`}>{cleaned.slice(last, m.index)}</React.Fragment>);
    }
    const tok = m[0];
    const precedingText = cleaned.slice(Math.max(0, m.index - 20), m.index);

    if (tok === '\\\\') {
      out.push(<br key={`${keyPrefix}-br-${idx++}`} />);
    } else if (tok.startsWith('\\label{')) {
      // Hide raw \label{...} in human reading mode
    } else if (tok.startsWith('\\emph{') || tok.startsWith('\\textit{')) {
      const inner = tok.slice(tok.indexOf('{') + 1, -1);
      out.push(<em key={`${keyPrefix}-em-${idx++}`}>{renderInlineNested(inner, `${keyPrefix}-em${idx}`, macros, depth)}</em>);
    } else if (tok.startsWith('\\textbf{')) {
      const inner = tok.slice(8, -1);
      out.push(<strong key={`${keyPrefix}-b-${idx++}`}>{renderInlineNested(inner, `${keyPrefix}-b${idx}`, macros, depth)}</strong>);
    } else if (tok.startsWith('\\textsc{')) {
      const inner = tok.slice(8, -1);
      out.push(
        <span key={`${keyPrefix}-sc-${idx++}`} style={{ fontVariant: 'small-caps' }}>
          {inner}
        </span>,
      );
    } else if (tok.startsWith('\\texttt{') || tok.startsWith('\\url{')) {
      const inner = tok.slice(tok.indexOf('{') + 1, -1);
      out.push(
        <code key={`${keyPrefix}-tt-${idx++}`} className="prose-code">
          {inner}
        </code>,
      );
    } else if (tok.startsWith('\\text{')) {
      const inner = tok.slice(6, -1);
      out.push(<React.Fragment key={`${keyPrefix}-tx-${idx++}`}>{inner}</React.Fragment>);
    } else if (/^\\(?:cite|citet|citep|citealp|citeauthor|citeyear)/.test(tok)) {
      // Preserve BOTH pre-note and post-note optional args: \citep[see][p. 7]{abc} -> [see abc, p. 7]
      const opts = [...tok.matchAll(/\[([^\]]*)\]/g)].map((x) => x[1].trim());
      const keysMatch = tok.match(/\{([^{}]*)\}/);
      const keys = keysMatch ? keysMatch[1].replace(/\s*,\s*/g, ', ') : '';
      let renderedCite = keys;
      if (opts.length === 1 && opts[0]) {
        renderedCite = `${keys}, ${opts[0]}`;
      } else if (opts.length >= 2) {
        const pre = opts[0] ? `${opts[0]} ` : '';
        const post = opts[1] ? `, ${opts[1]}` : '';
        renderedCite = `${pre}${keys}${post}`;
      }
      out.push(
        <span key={`${keyPrefix}-c-${idx++}`} className="cite-chip" title={tok}>
          [{renderedCite}]
        </span>,
      );
    } else if (/^\\(?:cref|Cref|ref|eqref|autoref|pageref)/.test(tok)) {
      const keysMatch = tok.match(/\{([^{}]*)\}/);
      const rawKey = keysMatch ? keysMatch[1] : '';
      // Avoid duplicate "Theorem Thm. cost" when author already wrote "Theorem~\ref{thm:cost}"!
      const alreadyPrefixed = /\b(?:Theorem|Lemma|Proposition|Corollary|Definition|Figure|Fig\.|Table|Section|Sec\.|Equation|Eq\.|Appendix)\s*$/i.test(
        precedingText,
      );
      const isPlainRef = tok.startsWith('\\ref') || tok.startsWith('\\eqref');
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
        <span key={`${keyPrefix}-r-${idx++}`} className="ref-chip" title={tok}>
          {tok.startsWith('\\eqref') ? `(${pretty})` : pretty}
        </span>,
      );
    } else {
      out.push(<React.Fragment key={`${keyPrefix}-u-${idx++}`}>{tok}</React.Fragment>);
    }
    last = m.index + tok.length;
  }
  if (last < cleaned.length) {
    out.push(<React.Fragment key={`${keyPrefix}-e-${idx++}`}>{cleaned.slice(last)}</React.Fragment>);
  }
  return out;
}

/**
 * Renders inline ($...$, \(...\)) and display ($$...$$, \[...\], equation/align env)
 * math using locally bundled KaTeX + author LaTeX macros, preserving nested commands
 * like \textbf{Strong $x$} and exact numeric expressions like `$p$ = 0.05`.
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
      if (/\\parbox/.test(text)) {
        const inner = text
          .replace(/^\\begin\{(?:equation|align|gather|multline)\*?\}|\\end\{(?:equation|align|gather|multline)\*?\}$/g, '')
          .replace(/\\label\{[^}]*\}/g, '')
          .trim();
        return <div className="equation-prose-callout">{renderBeautifiedProse(inner, 'eqp', macros)}</div>;
      }

      const stripped = prepareDisplayMathForKatex(text);
      const html = renderKatexSafe(stripped, true, macros);
      if (html) {
        return <div className="katex-display-wrap" dangerouslySetInnerHTML={{ __html: html }} />;
      }
      return <pre className="math-fallback">{text}</pre>;
    }

    // Handle outer formatting wrappers containing math like \textbf{Strong $x$} before splitting by math!
    const preUnwrapped = beautifyLatex
      ? text
          .replace(/\\textbf\{([^{}]*\$[^{}]*)\}/g, '$1')
          .replace(/\\emph\{([^{}]*\$[^{}]*)\}/g, '$1')
          .replace(/\\textit\{([^{}]*\$[^{}]*)\}/g, '$1')
      : text;

    const parts: React.ReactNode[] = [];
    let last = 0;
    let match: RegExpExecArray | null;
    const mathRe = new RegExp(MATH_TOKEN_RE.source, 'g');
    let key = 0;
    while ((match = mathRe.exec(preUnwrapped)) !== null) {
      if (match.index > last) {
        const prose = preUnwrapped.slice(last, match.index);
        if (beautifyLatex) {
          parts.push(...renderBeautifiedProse(prose, `p${key++}`, macros));
        } else {
          parts.push(<React.Fragment key={key++}>{prose}</React.Fragment>);
        }
      }
      const raw = match[0];
      const isDisp = raw.startsWith('$$') || raw.startsWith('\\[') || raw.startsWith('\\begin{');
      let inner = raw;
      if (raw.startsWith('\\begin{')) inner = prepareDisplayMathForKatex(raw);
      else if (raw.startsWith('$$') || raw.startsWith('\\[') || raw.startsWith('\\(')) inner = raw.slice(2, -2);
      else if (raw.startsWith('$')) inner = raw.slice(1, -1);

      const html = renderKatexSafe(inner.trim(), isDisp, macros);
      if (html) {
        parts.push(
          <span
            key={key++}
            className={isDisp ? 'katex-inline-display' : 'katex-inline'}
            dangerouslySetInnerHTML={{ __html: html }}
          />,
        );
      } else {
        parts.push(
          <code key={key++} className="math-inline-fallback" title="Unrecognized macro shown as LaTeX source">
            {raw}
          </code>,
        );
      }
      last = match.index + raw.length;
    }
    if (last < preUnwrapped.length) {
      const tail = preUnwrapped.slice(last);
      if (beautifyLatex) {
        parts.push(...renderBeautifiedProse(tail, `t${key++}`, macros));
      } else {
        parts.push(<React.Fragment key={key++}>{tail}</React.Fragment>);
      }
    }
    return parts;
  }, [text, renderMath, displayBlock, beautifyLatex, macros]);

  if (!renderMath) {
    return <span className="raw-source-text">{text}</span>;
  }
  return <>{rendered}</>;
};
