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

const MATH_TOKEN_RE = /(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|\$(?!\s)([^$\n]+?)(?<!\s)\$)/g;

const INLINE_LATEX_RE =
  /(\\emph\{[^{}]*\}|\\textit\{[^{}]*\}|\\textbf\{[^{}]*\}|\\texttt\{[^{}]*\}|\\text\{[^{}]*\}|\\(?:cite|citet|citep|citealp|citeauthor|citeyear)\*?(?:\[[^\]]*\]){0,2}\{[^{}]*\}|\\(?:cref|Cref|ref|eqref|autoref|pageref)\*?\{[^{}]*\}|\\label\{[^{}]*\}|\\\\)/g;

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

/** Strip outer LaTeX environment wrappers & layout noise in human reading view (source bytes stay untouched!). */
function cleanOuterLatexNoise(raw: string): string {
  let s = raw;
  // Unwrap \begin{abstract}...\end{abstract}, \begin{theorem}[Title]...\end{theorem}, \parbox{...}{...}
  s = s.replace(/\\begin\{(?:abstract|quote|quotation|center|itemize|enumerate)\}\s*/g, '');
  s = s.replace(/\s*\\end\{(?:abstract|quote|quotation|center|itemize|enumerate)\}/g, '');
  s = s.replace(/\\begin\{(?:theorem|lemma|proposition|corollary|definition|assumption|remark|proof|example|claim)\*?\}(?:\[([^\]]*)\])?\s*/g, (_, opt) =>
    opt ? `【${opt}】 ` : '',
  );
  s = s.replace(/\s*\\end\{(?:theorem|lemma|proposition|corollary|definition|assumption|remark|proof|example|claim)\*?\}/g, '');
  s = s.replace(/\\parbox(?:\[[^\]]*\])?\{[^{}]*\}\s*\{([\s\S]*)\}/g, '$1');
  s = s.replace(/\\(?:centering|noindent|smallskip|medskip|bigskip|hfill|vfill|quad|qquad)\b\s*/g, ' ');
  s = s.replace(/\\(?:section|subsection|subsubsection|paragraph)\*?\{([^{}]*)\}/g, '$1');
  s = s.replace(/\\item\s+/g, '• ');
  // Remove stray TeX register assignments like "=-1" or "=10000"
  s = s.replace(/^\s*=\s*-?\d+\s*/g, '');
  // Typographic quotes, non-breaking spaces, escaped percent/ampersand
  s = s.replace(/``/g, '“').replace(/''/g, '”').replace(/~/g, '\u00A0').replace(/\\%/g, '%').replace(/\\&/g, '&');
  return s;
}

function renderBeautifiedProse(segment: string, keyPrefix: string): React.ReactNode[] {
  const cleaned = cleanOuterLatexNoise(segment);
  const out: React.ReactNode[] = [];
  let last = 0;
  let m: RegExpExecArray | null;
  INLINE_LATEX_RE.lastIndex = 0;
  let idx = 0;

  while ((m = INLINE_LATEX_RE.exec(cleaned)) !== null) {
    if (m.index > last) {
      out.push(<React.Fragment key={`${keyPrefix}-t-${idx++}`}>{cleaned.slice(last, m.index)}</React.Fragment>);
    }
    const tok = m[0];
    if (tok === '\\\\') {
      out.push(<br key={`${keyPrefix}-br-${idx++}`} />);
    } else if (tok.startsWith('\\label{')) {
      // Hide raw \label{...} in human reading mode
    } else if (tok.startsWith('\\emph{') || tok.startsWith('\\textit{')) {
      const inner = tok.slice(tok.indexOf('{') + 1, -1);
      out.push(<em key={`${keyPrefix}-em-${idx++}`}>{inner}</em>);
    } else if (tok.startsWith('\\textbf{')) {
      const inner = tok.slice(8, -1);
      out.push(<strong key={`${keyPrefix}-b-${idx++}`}>{inner}</strong>);
    } else if (tok.startsWith('\\texttt{')) {
      const inner = tok.slice(8, -1);
      out.push(
        <code key={`${keyPrefix}-tt-${idx++}`} className="prose-code">
          {inner}
        </code>,
      );
    } else if (tok.startsWith('\\text{')) {
      const inner = tok.slice(6, -1);
      out.push(<React.Fragment key={`${keyPrefix}-tx-${idx++}`}>{inner}</React.Fragment>);
    } else if (/^\\(?:cite|citet|citep|citealp|citeauthor|citeyear)/.test(tok)) {
      const optMatch = tok.match(/\[([^\]]*)\]/);
      const keysMatch = tok.match(/\{([^{}]*)\}/);
      const keys = keysMatch ? keysMatch[1].replace(/\s*,\s*/g, ', ') : '';
      const note = optMatch && optMatch[1].trim() ? `, ${optMatch[1].trim()}` : '';
      out.push(
        <span key={`${keyPrefix}-c-${idx++}`} className="cite-chip" title={tok}>
          [{keys}
          {note}]
        </span>,
      );
    } else if (/^\\(?:cref|Cref|ref|eqref|autoref|pageref)/.test(tok)) {
      const keysMatch = tok.match(/\{([^{}]*)\}/);
      const rawKey = keysMatch ? keysMatch[1] : '';
      const pretty = rawKey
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
 * Renders inline ($...$, \(...\)) and display ($$...$$, \[...\], equation env)
 * math using locally bundled KaTeX + author LaTeX macros, AND cleans raw LaTeX
 * prose commands (\emph, \textbf, \cite, \cref, \parbox) into publication-grade typography.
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
      // Handle prose-inside-\parbox equations (e.g. \begin{equation}\parbox{0.8\linewidth}{...}\end{equation})
      if (/\\parbox/.test(text)) {
        const inner = text
          .replace(/^\\begin\{(?:equation|align|gather|multline)\*?\}|\\end\{(?:equation|align|gather|multline)\*?\}$/g, '')
          .replace(/\\label\{[^}]*\}/g, '')
          .trim();
        return <div className="equation-prose-callout">{renderBeautifiedProse(inner, 'eqp')}</div>;
      }

      const stripped = text
        .replace(/^\s*\$\$|\$\$\s*$/g, '')
        .replace(/^\s*\\\[|\\\]\s*$/g, '')
        .replace(/^\\begin\{(?:equation|align|gather|multline)\*?\}|\\end\{(?:equation|align|gather|multline)\*?\}$/g, '')
        .replace(/\\label\{[^}]*\}/g, '')
        .trim();
      const html = renderKatexSafe(stripped, true, macros);
      if (html) {
        return <div className="katex-display-wrap" dangerouslySetInnerHTML={{ __html: html }} />;
      }
      return <pre className="math-fallback">{text}</pre>;
    }

    const parts: React.ReactNode[] = [];
    let last = 0;
    let match: RegExpExecArray | null;
    MATH_TOKEN_RE.lastIndex = 0;
    let key = 0;
    while ((match = MATH_TOKEN_RE.exec(text)) !== null) {
      if (match.index > last) {
        const prose = text.slice(last, match.index);
        if (beautifyLatex) {
          parts.push(...renderBeautifiedProse(prose, `p${key++}`));
        } else {
          parts.push(<React.Fragment key={key++}>{prose}</React.Fragment>);
        }
      }
      const raw = match[0];
      const isDisp = raw.startsWith('$$') || raw.startsWith('\\[');
      let inner = raw;
      if (raw.startsWith('$$')) inner = raw.slice(2, -2);
      else if (raw.startsWith('\\[') || raw.startsWith('\\(')) inner = raw.slice(2, -2);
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
          <code key={key++} className="math-inline-fallback" title="未识别宏已自动回退源码">
            {raw}
          </code>,
        );
      }
      last = match.index + raw.length;
    }
    if (last < text.length) {
      const tail = text.slice(last);
      if (beautifyLatex) {
        parts.push(...renderBeautifiedProse(tail, `t${key++}`));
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
