"""Shared, non-mutating boundaries for profile, diagnostics and sentence evidence."""

from __future__ import annotations

import re
from typing import Any

from paperstudio.models import StructuralNode


_NON_BODY_ROLES = {
    "title", "author", "authors", "author_line", "author_block", "affiliation",
    "affiliations", "header", "running_header", "footer", "running_footer",
    "footnote", "page_number", "line_number", "margin_line_number", "margin",
    "figure_label", "panel_label", "figure_text", "figure_math", "table_cell",
    "equation_number", "discard", "discarded",
}
_BOILERPLATE = re.compile(
    r"^(?:[\d*†‡¹²³⁴⁵⁶⁷⁸⁹, ]*(?:anonymous\s+(?:authors?|institut(?:e|ion))[\d¹²³⁴⁵⁶⁷⁸⁹]*\b"
    r"|(?:department|school|faculty|university|institute)\s+of\s+\w+)"
    r"|(?:correspondence\s+to|corresponding\s+author|equal\s+contribution)\b"
    r"|(?:preliminary\s+work\.?\s*)?under\s+review\s+(?:by|at|as)\b"
    r"|(?:preliminary\s+work|do\s+not\s+distribute)\.?\s*$"
    r"|(?:copyright|©)\s*(?:by\s+)?(?:19|20)\d\d\b"
    r"|<?[\w.+-]+@[\w.-]+\.\w+>?\s*\.?$"
    r"|\\(?:author|affiliation|institute|thanks|email|address)\s*\{)",
    re.I,
)
_SECTION_NUMBER = re.compile(
    r"^\s*(?:#+\s*)?(?:\d+(?:\.\d+)*[.)]?\s+\S|[IVXLCDM]+(?:[.)]\s+\S|\s+[A-Z]))"
)
_BAD_HEADING = re.compile(r"^(?:[+=≤≥≈×−→∑√∫,;]|(?:fig(?:ure)?|table)\.?\s+\d+[.:])", re.I)
_SECTION_SYNTAX = re.compile(r"^\s*(?:#+\s|\\(?:sub)*section\*?\s*[\[{])")
_CAPTION_CMD = re.compile(r"\\caption\*?(?:\[[^\]]*\])?\s*\{")
_PDF_CAPTION = re.compile(
    r"^(?:figure|fig|table|tab)\.?\s*(?:[A-Z]?\d+(?:\.\d+)*[a-z]?|[IVXLCDM]+)"
    r"(?:\s*[.:|–—-]\s*|\s+(?=(?-i:[A-Z])))", re.I,
)
_COMMENT = re.compile(r"(?<!\\)%[^\n]*")
_MARKDOWN_CAPTION = re.compile(r"^\s*!\[((?:\\.|[^\\\]])*)\]\s*[\[(]", re.S)
_END_COMMAND = re.compile(
    r"^\\(?P<refs>EndOfMain\b|printbibliography\b|bibliography\s*\{|begin\s*\{thebibliography\})"
    r"|^\\(?:appendix\b|begin\s*\{(?:appendix|appendices)\})"
)
_BACK_HEADING = re.compile(
    r"(?:(?:\d+(?:\.\d+)*|[IVXLCDM]+)[.)]?\s+)?"
    r"(?:(?P<refs>references|bibliography|literature cited|works cited|参考文献)"
    r"|(?P<ack>acknowledg(?:e)?ments?|致谢)"
    r"|(?P<app>appendix|appendices|supplement(?:ary|al)?(?:\s+(?:materials?|information|"
    r"methods|notes?|text|proofs?))?|extended data|附录|补充材料)"
    r"(?:\s+(?-i:[A-Z0-9]+))?(?:\s*[:：.–—-]\s*.+|\s+(?-i:[A-Z]).*)?)[:：]?", re.I,
)


def back_matter_region(text: str, metadata: dict[str, Any], *, heading: bool = False,
                       source: bool = False) -> str | None:
    """Prefer region evidence to the displayed title, which may be entirely custom."""
    for key in ("tex_region", "boundary", "zone_transition", "zone", "region"):
        value = metadata.get(key)
        if value in ("references", "bibliography", "appendix", "appendices", "supplementary"):
            return "references" if value in ("references", "bibliography") else "appendix"
    if metadata.get("in_appendix"):
        return "appendix"
    if metadata.get("in_references"):
        return "references"
    text = text.strip()
    if source and (match := _END_COMMAND.match(text)):
        return "references" if match["refs"] else "appendix"
    if heading and (match := _BACK_HEADING.fullmatch(text)):
        return "references" if match["refs"] else ("acknowledgements" if match["ack"] else "appendix")
    return None


def _numbered(node: StructuralNode) -> bool:
    return bool(node.section_number or node.metadata.get("section_number") or _SECTION_NUMBER.match(node.text))


def editorial_nodes(nodes: list[StructuralNode]) -> list[StructuralNode]:
    """Keep primary prose and structural objects, retaining original character indices.

    Provenance wins over the legacy PDF heuristic that promoted any bold span to
    a heading. In a numbered PDF, an unnumbered heading needs structural evidence.
    """
    numbered_pdf = any(
        n.type in ("section", "heading") and n.anchor.pdf_page and _numbered(n)
        for n in nodes
    )
    result = []
    previous_body = None
    for n in nodes:
        meta = n.metadata
        role = str(meta.get("docgraph_role") or meta.get("role") or meta.get("kind") or "").lower()
        if (meta.get("pdf_role") == "comparison" or role in _NON_BODY_ROLES
                or meta.get("data_only") or meta.get("inference_frozen")):
            continue
        if n.type in ("section", "heading"):
            title = (n.title or n.text).strip()
            if (_BOILERPLATE.match(title) or _BAD_HEADING.match(title)
                    or not any(c.isalpha() for c in title)):
                continue
            if (numbered_pdf and n.anchor.pdf_page and not _numbered(n)
                    and not _SECTION_SYNTAX.match(n.text)
                    and role not in {"section", "subsection", "heading", "section_heading"}
                    and not (back_matter_region(title, meta, heading=True) or meta.get("bookmark") or meta.get("run_in"))
                    and not re.match(r"^(?:introduction|references|bibliography|appendi[xc]|acknowledg|引言|参考文献|附录)", title, re.I)):
                continue
        if n.type in ("paragraph", "abstract", "list"):
            lines = n.text.splitlines(keepends=True)
            clean = "".join(
                re.sub(r"[^\r\n]", " ", line)
                if _BOILERPLATE.match(line.strip()) or re.fullmatch(r"\d{1,5}", line.strip())
                else line
                for line in lines
            )
            if not clean.strip():
                continue
            if clean != n.text:
                n = n.model_copy(update={"text": clean})
        # A float can intervene between the bottom of one column and the
        # continuation at the top of the next. Record this relationship before
        # splitting into intro/body subsets, while section boundaries are visible.
        if n.type in ("section", "heading", "equation"):
            previous_body = None
        elif n.type == "paragraph" and role == "body" and meta.get("docgraph_object_id"):
            if previous_body is not None:
                left = result[previous_body]
                prev = left.metadata
                if (left.anchor.pdf_page == n.anchor.pdf_page and n.anchor.pdf_page
                        and prev.get("column") != meta.get("column")
                        and prev.get("bbox_pt") and meta.get("bbox_pt")
                        and re.search(r"[A-Za-z][,;]?\s*$", left.text)
                        and re.match(r"\s*[a-z]{2,}\b", n.text)):
                    continuation = {
                        "from_id": prev["docgraph_object_id"], "to_id": meta["docgraph_object_id"],
                        "from_page": left.anchor.pdf_page, "to_page": n.anchor.pdf_page,
                        "from_bbox": prev["bbox_pt"], "to_bbox": meta["bbox_pt"],
                    }
                    result[previous_body] = left.model_copy(update={
                        "metadata": {**prev, "prose_continuation": continuation},
                    })
            previous_body = len(result)
        result.append(n)
    return result


def live_caption(node: StructuralNode) -> str:
    """Read the whole caption from the current artifact, including internal blank lines."""
    return caption_text(node.text, node.metadata.get("caption") or "")


def caption_text(text: str, fallback: str = "") -> str:
    """Parse an editable float without relying on its previously saved metadata."""
    text = text.strip()
    if "\\caption" in text:
        # Mask comments so a brace in a comment cannot end the live argument.
        cleaned = _COMMENT.sub("", text)
        if match := _CAPTION_CMD.search(cleaned):
            depth = 1
            for token in re.finditer(r"\\.|[{}]", cleaned[match.end():], re.S):
                if token[0] == "{":
                    depth += 1
                elif token[0] == "}":
                    depth -= 1
                    if depth == 0:
                        return cleaned[match.end():match.end() + token.start()].strip()
    if match := _MARKDOWN_CAPTION.match(text):
        return match[1].strip()
    if match := _PDF_CAPTION.match(text):
        return text[match.end():].strip()
    return fallback.strip()


def caption_needs_review(caption: str) -> bool:
    """Flag missing captions and generic placeholders, independent of length."""
    return not caption.strip() or bool(re.fullmatch(
        r"(?:overview|orphan|no (?:label|caption)|untitled|placeholder|tbd|todo|"
        r"insert (?:figure|table|caption)(?: here)?|待补充|无标题|占位符)[\s.!。]*",
        caption.strip(), re.I,
    ))
