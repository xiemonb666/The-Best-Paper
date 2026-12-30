"""Vector figure contracts, bounded numerical assertions, SVG/TikZ parsing & multi-axis verification (v10.0)."""

from __future__ import annotations

import ast
import math
import operator
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Literal

from pydantic import StrictFloat, StrictInt

from paperstudio.models import Schema

VisualSemanticRole = Literal[
    "PARADOX_PROOF", "PRIMITIVE_BLUEPRINT", "MECHANISM_VS_BASELINE",
    "CONCEPTUAL_TOY_INTUITION", "RESULT_TEASER_GALLERY", "DECORATIVE_PIPELINE_BOXES",
    "NO_EARLY_FIGURE",
]


class BoundaryAssertion(Schema):
    case_id: str
    description: str
    params: dict[str, StrictInt | StrictFloat]
    expression: str
    expected: bool = True


class MathVisualSpec(Schema):
    figure_id: str
    claim_ids: list[str]
    question_answered: str
    semantic_role: VisualSemanticRole
    visual_kind: str
    source_data_or_formula: str
    variables: dict[str, str] = {}
    boundary_assertions: list[BoundaryAssertion] = []
    tikz_source: str = ""
    svg_source: str = ""
    caption: str = ""
    manuscript_revision_id: str = ""


class BoundaryCheckOutcome(Schema):
    case_id: str
    description: str
    params: dict[str, int | float]
    expression: str
    expected: bool
    actual: bool | None
    passed: bool
    error: str = ""


class VisualVerificationDimensions(Schema):
    """Explicit separation of visual verification dimensions (never conflated into one blind pass!)."""

    contract_complete: bool = False
    formula_verified: bool = False
    data_verified: bool = False
    geometry_verified: bool = False
    compiled: bool = False
    render_inspected: bool = False
    reader_interpretation_verified: bool = False


class VisualVerificationReport(Schema):
    figure_id: str
    passed: bool
    decorative_rejected: bool
    failed_assertions: list[BoundaryCheckOutcome] = []
    passed_assertions: list[BoundaryCheckOutcome] = []
    tikz_syntax_ok: bool
    svg_syntax_ok: bool = True
    compile_status: str
    compile_log: str = ""
    warnings: list[str] = []
    dimensions: VisualVerificationDimensions = VisualVerificationDimensions()


_BINARY = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_COMPARE = {
    ast.Lt: operator.lt, ast.LtE: operator.le, ast.Eq: operator.eq,
    ast.NotEq: operator.ne, ast.GtE: operator.ge, ast.Gt: operator.gt,
}
_FUNCTIONS = {
    "abs": abs, "min": min, "max": max, "sqrt": math.sqrt, "exp": math.exp,
    "log": math.log, "log2": math.log2, "log10": math.log10, "isclose": math.isclose,
    "sin": math.sin, "cos": math.cos, "tan": math.tan, "hypot": math.hypot,
    "floor": math.floor, "ceil": math.ceil,
}
_CONSTANTS = {"pi": math.pi, "e": math.e}
_ALLOWED = {
    ast.Expression, ast.Load, ast.Name, ast.Constant, ast.BinOp, ast.UnaryOp,
    ast.UAdd, ast.USub, ast.Not, ast.Compare, ast.BoolOp, ast.And, ast.Or, ast.Call,
    *_BINARY, *_COMPARE,
}
_IDENT_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9_]*\b")


def _number(value: Any) -> int | float:
    if type(value) is int and value.bit_length() <= 4096:
        return value
    if type(value) is float and math.isfinite(value):
        return value
    raise ValueError("Expected a finite real number of at most 4096 bits")


def _boolean(value: Any) -> bool:
    if type(value) is not bool:
        raise ValueError("Assertion requires a boolean result")
    return value


def _is_tautological_expression(expression: str) -> str | None:
    """Reject trivial identity tautologies such as `x == x`, `1 == 1`, or `True` (Exploit E2)."""
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except (SyntaxError, RecursionError):
        return None
    body = tree.body
    if isinstance(body, ast.Constant) and isinstance(body.value, bool):
        return "Constant boolean tautology"
    if isinstance(body, ast.Compare) and len(body.ops) == 1 and len(body.comparators) == 1:
        op = body.ops[0]
        left_dump = ast.dump(body.left)
        right_dump = ast.dump(body.comparators[0])
        if isinstance(op, (ast.Eq, ast.LtE, ast.GtE)) and left_dump == right_dump:
            return f"Reflexive tautology ({expression.strip()!r})"
    return None


def safe_eval_math_assertion(expression: str, params: dict[str, int | float]) -> bool:
    """Interpret only bounded real arithmetic, comparisons and boolean expressions.

    Validate every branch before applying short-circuit evaluation. Function calls
    can only target the named numerical primitives in _FUNCTIONS.
    """
    if len(expression) > 2048:
        raise ValueError("Expression too long")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except (SyntaxError, RecursionError) as exc:
        raise ValueError("Malformed expression") from exc

    values = {**_CONSTANTS, **{k: _number(v) for k, v in params.items()}}
    for count, node in enumerate(ast.walk(tree), 1):
        if count > 128 or type(node) not in _ALLOWED:
            raise ValueError(f"Unsupported or excessive expression: {type(node).__name__}")
        if isinstance(node, ast.Constant) and type(node.value) is not bool:
            _number(node.value)
        if isinstance(node, ast.Name) and node.id not in values and node.id not in _FUNCTIONS:
            raise ValueError(f"Unknown name: {node.id}")
        if isinstance(node, ast.Call) and (
            not isinstance(node.func, ast.Name) or node.func.id not in _FUNCTIONS or node.keywords
        ):
            raise ValueError("Only whitelisted positional math calls are allowed")

    def visit(node: ast.expr) -> int | float | bool:
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise ValueError("A function name requires a call")
            return values[node.id]
        if isinstance(node, ast.UnaryOp):
            operand = visit(node.operand)
            if isinstance(node.op, ast.Not):
                return not _boolean(operand)
            return -_number(operand) if isinstance(node.op, ast.USub) else _number(operand)
        if isinstance(node, ast.BinOp):
            left, right = _number(visit(node.left)), _number(visit(node.right))
            if isinstance(node.op, ast.Pow) and (
                abs(right) > 1024 or
                (type(left) is int and type(right) is int and left.bit_length() * right > 8192)
            ):
                raise ValueError("Power exceeds computation budget")
            return _number(_BINARY[type(node.op)](left, right))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            result = _FUNCTIONS[node.func.id](*(_number(visit(arg)) for arg in node.args))
            return result if type(result) is bool else _number(result)
        if isinstance(node, ast.Compare):
            left = visit(node.left)
            for op, other in zip(node.ops, node.comparators, strict=True):
                right = visit(other)
                if not _COMPARE[type(op)](left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.BoolOp):
            terms = (_boolean(visit(term)) for term in node.values)
            return all(terms) if isinstance(node.op, ast.And) else any(terms)
        raise ValueError("Unsupported expression")

    try:
        return _boolean(visit(tree.body))
    except (ArithmeticError, TypeError) as exc:
        raise ValueError(f"Invalid arithmetic: {exc}") from exc


_TIKZ_TOKEN = re.compile(r"\\(begin|end)\s*\{tikzpicture\}|\\.|%[^\r\n]*|[{}]")


def _balanced_tikz(source: str) -> bool:
    """Ignore escaped delimiters and TeX comments when balancing groups."""
    stack: list[str] = []
    found = False
    for token in _TIKZ_TOKEN.finditer(source):
        if token[1] == "begin":
            if found:
                return False
            found = True
            stack.append("picture")
        elif token[1] == "end":
            if not stack or stack.pop() != "picture":
                return False
        elif token[0] == "{":
            stack.append("brace")
        elif token[0] == "}" and (not stack or stack.pop() != "brace"):
            return False
    return found and not stack


_SVG_GRAPHIC_TAGS = frozenset({
    "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text", "image", "use",
})
_TIKZ_SUBSTANTIVE_RE = re.compile(
    r"\\(?:draw|fill|filldraw|shade|shadedraw|node|path|addplot|plot|coordinate|matrix|pic|graph)\b"
)


def _valid_svg(source: str) -> bool:
    """Parse SVG strictly as XML, require <svg> root, AND reject blank SVGs with zero graphical primitives."""
    try:
        root = ET.fromstring(source.strip())
    except ET.ParseError:
        return False
    tag = root.tag.split("}")[-1].lower()
    if tag != "svg":
        return False
    return any(elem.tag.split("}")[-1].lower() in _SVG_GRAPHIC_TAGS for elem in root.iter())


def _has_substantive_tikz(source: str) -> bool:
    return bool(_TIKZ_SUBSTANTIVE_RE.search(source))


def _compile_tikz(source: str, out_pdf_path: Path | None) -> tuple[str, str]:
    pdflatex_exe = shutil.which("pdflatex")
    tectonic_exe = None if pdflatex_exe else shutil.which("tectonic")
    if not pdflatex_exe and not tectonic_exe:
        return "unavailable", "pdflatex/tectonic not found"
    if "\\documentclass" in source:
        wrapper = source
    else:
        preamble_lines: list[str] = []
        body_lines: list[str] = []
        in_body = False
        for line in source.splitlines():
            stripped = line.strip()
            if not in_body and stripped.startswith(("\\usepackage", "\\usetikzlibrary", "\\definecolor", "\\pgfplotsset")):
                preamble_lines.append(line)
            else:
                if "\\begin{tikzpicture}" in stripped:
                    in_body = True
                body_lines.append(line)
        preamble = ("\n".join(preamble_lines) + "\n") if preamble_lines else ""
        wrapper = (
            "\\documentclass[tikz]{standalone}\n"
            "\\usepackage{amsmath,amssymb}\n"
            + preamble
            + "\\begin{document}\n"
            + "\n".join(body_lines)
            + "\n\\end{document}\n"
        )
    if pdflatex_exe:
        cmd = [
            pdflatex_exe, "-no-shell-escape", "-halt-on-error", "-interaction=nonstopmode",
            "-file-line-error", "figure.tex",
        ]
    else:
        cmd = [tectonic_exe, "figure.tex"]
    try:
        with TemporaryDirectory(prefix="paperstudio-tikz-") as directory:
            work = Path(directory)
            (work / "figure.tex").write_text(wrapper, encoding="utf-8")
            with (work / "output.txt").open("w+b") as output:
                result = subprocess.run(
                    cmd,
                    cwd=work, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                    timeout=30, check=False, env={**os.environ, "openin_any": "p", "openout_any": "p"},
                )
                output.seek(max(0, output.tell() - 8192))
                log = output.read(8192).decode("utf-8", errors="replace")
            pdf = work / "figure.pdf"
            if result.returncode or not pdf.is_file() or not pdf.stat().st_size:
                return "failed", log or "No PDF produced"
            if out_pdf_path is not None:
                out_pdf_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(pdf, out_pdf_path)
            return "compiled", log
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "failed", str(exc)


def verify_visual_spec(
    spec: MathVisualSpec,
    *,
    compile_tikz: bool = False,
    out_pdf_path: Path | None = None,
    valid_claim_ids: set[str] | None = None,
    require_assertions: bool = False,
) -> VisualVerificationReport:
    """Verify visual contract, SVG/TikZ source, non-tautological assertions, and compilation."""
    decorative = spec.semantic_role == "DECORATIVE_PIPELINE_BOXES"
    warnings: list[str] = []
    if decorative:
        warnings.append("Decorative pipeline boxes do not establish a claim.")
    if not spec.claim_ids or not all(cid.strip() for cid in spec.claim_ids):
        warnings.append("Missing claim_ids")
    elif valid_claim_ids is not None:
        unresolved = [cid for cid in spec.claim_ids if cid not in valid_claim_ids]
        if unresolved:
            warnings.append(f"Unresolved claim_ids not present in manuscript ClaimGraph: {', '.join(unresolved)}")
    if not spec.question_answered.strip():
        warnings.append("Missing question_answered")
    if not spec.source_data_or_formula.strip():
        warnings.append("Missing source_data_or_formula")

    has_tikz = bool(spec.tikz_source.strip())
    has_svg = bool(spec.svg_source.strip())
    # Anti-Exploit E1: A visual specification without ANY visual artifact CANNOT pass!
    if not has_tikz and not has_svg and spec.semantic_role != "NO_EARLY_FIGURE":
        warnings.append("Missing visual source: provide valid tikz_source or svg_source")

    syntax_ok = not has_tikz or _balanced_tikz(spec.tikz_source)
    if not syntax_ok:
        warnings.append("Unbalanced TikZ groups or missing tikzpicture environment")
    elif has_tikz and not _has_substantive_tikz(spec.tikz_source):
        warnings.append("Empty TikZ picture with zero drawing primitives")

    svg_ok = not has_svg or _valid_svg(spec.svg_source)
    if not svg_ok:
        warnings.append("Malformed or blank SVG XML (requires <svg> root with graphical primitives)")

    formula_idents = set(_IDENT_RE.findall(spec.source_data_or_formula)) | set(spec.variables.keys())

    passed: list[BoundaryCheckOutcome] = []
    failed: list[BoundaryCheckOutcome] = []
    if require_assertions and not spec.boundary_assertions:
        warnings.append("Missing mathematical boundary_assertions")

    for case in spec.boundary_assertions:
        actual = None
        error = ""
        tautology = _is_tautological_expression(case.expression)
        if tautology:
            error = f"Rejected tautological assertion: {tautology}"
        else:
            # Verify assertion parameters relate to formula/variables when both define identifiers
            if case.params and formula_idents:
                if not (set(case.params.keys()) & formula_idents):
                    error = (
                        f"Assertion parameters {sorted(case.params.keys())} have zero overlap with "
                        f"source_data_or_formula variables {sorted(formula_idents)[:10]}"
                    )
            if not error:
                try:
                    actual = safe_eval_math_assertion(case.expression, case.params)
                except ValueError as exc:
                    error = str(exc)
        ok = (not error) and (actual is case.expected)
        outcome = BoundaryCheckOutcome(**case.model_dump(), actual=actual, passed=ok, error=error)
        (passed if ok else failed).append(outcome)

    valid_contract = not warnings and not failed
    status, log = "not_requested", ""
    if compile_tikz:
        if not has_tikz:
            status = "no_source"
            warnings.append("TikZ compilation requested but tikz_source is empty")
        elif not valid_contract:
            status = "skipped_invalid"
        else:
            status, log = _compile_tikz(spec.tikz_source, out_pdf_path)
            if status != "compiled":
                warnings.append(log or "TikZ compilation failed")

    # Anti-Exploit E3: When compile_tikz=True, unavailable/no_source/failed MUST NOT pass!
    compiled_ok = status == "compiled"
    final_passed = valid_contract and (compiled_ok if compile_tikz else status != "failed")

    dims = VisualVerificationDimensions(
        contract_complete=not decorative
        and bool(spec.claim_ids)
        and bool(spec.question_answered.strip())
        and bool(spec.source_data_or_formula.strip()),
        formula_verified=bool(passed) and not failed,
        # v11 anti-over-certification: syntax alone NEVER certifies data or geometry!
        data_verified=False,
        geometry_verified=False,
        compiled=compiled_ok,
        render_inspected=False,
        reader_interpretation_verified=False,
    )

    return VisualVerificationReport(
        figure_id=spec.figure_id,
        passed=final_passed,
        decorative_rejected=decorative,
        failed_assertions=failed,
        passed_assertions=passed,
        tikz_syntax_ok=syntax_ok,
        svg_syntax_ok=svg_ok,
        compile_status=status,
        compile_log=log,
        warnings=warnings,
        dimensions=dims,
    )
