"""First-principles Title & Running Header Optimization Engine (TitleBundle + Title Candidate Lab, v11.0)."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from paperstudio.models import Schema
from paperstudio.v9.claim_graph import ClaimGraph

TitleStrategy = Literal[
    "original",
    "minimal_repair",
    "scientific_object_direct",
    "mechanism_task_pair",
    "coined_name_exact_scope",
    "evidence_backed_discovery",
    "scoped_theoretical_result",
    "paradigm_replacement",
]

# High-risk scientific promise tokens that MUST be backed by matching ClaimGraph support!
_HIGH_RISK_PROMISE_RULES: dict[str, tuple[re.Pattern[str], str]] = {
    "optimal": (
        re.compile(r"\b(?:optimal|minimax|tight|exact\s+rate|sharp)\b", re.I),
        "Requires an optimality/minimax theorem or matching lower+upper bound in ClaimGraph.",
    ),
    "universal": (
        re.compile(r"\b(?:universal|all\s+settings|general\s+class|any\s+distribution|always)\b", re.I),
        "Requires universal quantifier support without silent restriction to narrow toy assumptions.",
    ),
    "exact": (
        re.compile(r"\b(?:exact|provably|guaranteed|zero-error|lossless)\b", re.I),
        "Must not conflict with approximate computation or heuristic relaxations.",
    ),
    "efficient": (
        re.compile(r"\b(?:efficient|fast|scalable|linear-time|sublinear|low-cost)\b", re.I),
        "Requires explicit complexity/wall-clock/sample cost support in claims.",
    ),
    "causal": (
        re.compile(r"\b(?:causal|causes|effect\s+of|counterfactual)\b", re.I),
        "Requires causal identification / randomized / controlled intervention evidence.",
    ),
    "paradigm_claim": (
        re.compile(r"\b(?:all\s+you\s+need|replaces?|eliminat(?:es?|ing)|beyond\s+all|unprecedented|superior)\b", re.I),
        "Paradigm-replacement claim requires exhaustive head-to-head ablation & baseline support.",
    ),
}
_FILLER_PREFIX_RE = re.compile(
    r"^(?:towards?|a\s+novel|an?\s+effective|an?\s+efficient|a\s+comprehensive|improved|enhanced)\b",
    re.I,
)
_ALLCAPS_ACRONYM_RE = re.compile(r"\b[A-Z]{2,}[A-Za-z0-9\-]*\b")


class TitleBundle(Schema):
    full_title: str
    running_title: str = ""
    plain_text_title: str = ""
    pdf_metadata_title: str = ""
    source_macro: str = r"\title"
    source_argument_span: tuple[int, int] | None = None
    protected_fragments: list[str] = Field(default_factory=list)
    claim_ids: list[str] = Field(default_factory=list)
    scope_tokens: list[str] = Field(default_factory=list)
    rendered_lines: int | None = None
    header_overflow: bool = False


class TitlePromiseFinding(Schema):
    code: str
    severity: Literal["BLOCK", "WARN"]
    token: str
    message: str
    remediation: str


class TitlePromiseAudit(Schema):
    status: Literal["PASS", "FAIL"]
    title: str
    running_title: str = ""
    word_count: int
    running_title_chars: int
    findings: list[TitlePromiseFinding] = Field(default_factory=list)
    verified_promise_tokens: list[str] = Field(default_factory=list)


class TitleCandidate(Schema):
    candidate_id: str
    strategy: TitleStrategy
    full_title: str
    running_title: str
    rationale: str
    eligible: bool = True
    ineligibility_reason: str = ""
    promise_audit: TitlePromiseAudit | None = None


class TitleCandidateLabReport(Schema):
    original_bundle: TitleBundle
    original_audit: TitlePromiseAudit
    candidates: list[TitleCandidate] = Field(default_factory=list)
    blind_eval_prompts: dict[str, str] = Field(default_factory=dict)
    corpus_reference: dict[str, Any] = Field(default_factory=dict)


def _extract_balanced_arg(text: str, pos: int, open_ch: str = "{") -> tuple[str, int, int] | None:
    close_ch = "}" if open_ch == "{" else "]"
    while pos < len(text) and text[pos].isspace():
        pos += 1
    if pos >= len(text) or text[pos] != open_ch:
        return None
    start = pos + 1
    depth = 1
    i = start
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start:i], start, i
        i += 1
    return None


def _strip_latex_to_plain(s: str) -> str:
    no_cmd = re.sub(r"\\(?:emph|textbf|textit|textrm|texttt|textsc)\s*\{([^{}]*)\}", r"\1", s)
    no_cmd = re.sub(r"\\\\", " ", no_cmd)
    no_cmd = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", no_cmd)
    no_cmd = re.sub(r"[{}~]", " ", no_cmd)
    return re.sub(r"\s+", " ", no_cmd).strip()


def extract_title_bundle(tex_source: str) -> TitleBundle:
    """Safely parse title & running-header commands from LaTeX without unlocking \\author or \\thanks."""
    clean = re.sub(r"(?<!\\)%[^\n]*", "", tex_source)
    full_title = ""
    running_title = ""
    macro_used = r"\title"
    arg_span: tuple[int, int] | None = None

    for cmd in ("icmltitle", "title"):
        m = re.search(rf"\\{cmd}(?![a-zA-Z@])", clean)
        if not m:
            continue
        pos = m.end()
        opt = _extract_balanced_arg(clean, pos, "[")
        if opt:
            running_title = opt[0].strip()
            pos = opt[2] + 1
        main_arg = _extract_balanced_arg(clean, pos, "{")
        if main_arg:
            full_title = main_arg[0].strip()
            arg_span = (main_arg[1], main_arg[2])
            macro_used = f"\\{cmd}"
            break

    for rcmd in ("icmltitlerunning", "titlerunning", "runningtitle", "shorttitle"):
        m = re.search(rf"\\{rcmd}(?![a-zA-Z@])", clean)
        if m:
            r_arg = _extract_balanced_arg(clean, m.end(), "{")
            if r_arg:
                running_title = r_arg[0].strip()
                break

    pdf_meta_title = ""
    hm = re.search(r"pdftitle\s*=\s*\{([^{}]*)\}", clean)
    if hm:
        pdf_meta_title = hm.group(1).strip()

    protected: list[str] = []
    for pcmd in ("footnote", "thanks", "author"):
        for pm in re.finditer(rf"\\{pcmd}\s*\{{[^{{}}]*\}}", full_title):
            protected.append(pm.group(0))

    plain = _strip_latex_to_plain(full_title)
    scope_tokens = [
        w.lower()
        for w in re.findall(r"[A-Za-z0-9\-]{4,}", plain)
        if w.lower() not in {"with", "from", "that", "this", "using", "based", "towards", "toward", "study"}
    ]
    return TitleBundle(
        full_title=full_title,
        running_title=running_title,
        plain_text_title=plain,
        pdf_metadata_title=pdf_meta_title,
        source_macro=macro_used,
        source_argument_span=arg_span,
        protected_fragments=protected,
        scope_tokens=sorted(set(scope_tokens)),
        header_overflow=len(_strip_latex_to_plain(running_title)) > 68,
    )


def audit_title_promises(
    title: str,
    *,
    running_title: str = "",
    claim_graph: ClaimGraph | None = None,
    original_title: str = "",
    max_running_chars: int = 68,
) -> TitlePromiseAudit:
    """Verify Promises(Title) <= SupportedClaims(Manuscript), blocking clickbait, scope-stripping & header drift."""
    plain = _strip_latex_to_plain(title)
    plain_run = _strip_latex_to_plain(running_title)
    words = plain.split()
    findings: list[TitlePromiseFinding] = []
    verified_tokens: list[str] = []

    if not words:
        findings.append(
            TitlePromiseFinding(
                code="EMPTY_TITLE",
                severity="BLOCK",
                token="",
                message="Title is empty.",
                remediation="Provide a clear scientific title.",
            )
        )
        return TitlePromiseAudit(
            status="FAIL", title=plain, running_title=plain_run, word_count=0,
            running_title_chars=len(plain_run), findings=findings,
        )

    claim_corpus = ""
    if claim_graph is not None:
        claim_corpus = " ".join(
            f"{c.proposition} {' '.join(c.quantifiers)} {' '.join(c.assumptions)} {c.scope} {' '.join(c.evidence_refs)}"
            for c in claim_graph.claims
        ).lower()

    # 1. Check high-risk scientific promise tokens against ClaimGraph
    for risk_key, (rx, rule_note) in _HIGH_RISK_PROMISE_RULES.items():
        m = rx.search(plain)
        if not m:
            continue
        tok = m.group(0)
        if claim_graph is None:
            findings.append(
                TitlePromiseFinding(
                    code=f"UNVERIFIED_PROMISE_{risk_key.upper()}",
                    severity="WARN",
                    token=tok,
                    message=f"Title uses strong promise '{tok}' without a bound ClaimGraph. {rule_note}",
                    remediation="Bind ClaimGraph evidence or narrow the title phrasing.",
                )
            )
        else:
            # Verify matching semantic support in ClaimGraph propositions/quantifiers
            support_patterns = {
                "optimal": r"\b(?:optimal|minimax|lower\s+bound|upper\s+bound|tight|matches?\s+the\s+lower|sharp)\b",
                "universal": r"\b(?:forall|for\s+all|uniformly|universal|all\s+s|every)\b",
                "exact": r"\b(?:exact|proved_theorem|zero-error|exact\s+rate|deterministic|analytic)\b",
                "efficient": r"\b(?:o\(|theta\(|omega\(|speedup|complexity|samples?|memory|latency|flops)\b",
                "causal": r"\b(?:causal|intervention|counterfactual|randomized|identif)\b",
                "paradigm_claim": r"\b(?:outperform|replaces?|ablation|baseline|sota)\b",
            }
            if re.search(support_patterns[risk_key], claim_corpus, re.I):
                verified_tokens.append(tok)
            else:
                findings.append(
                    TitlePromiseFinding(
                        code=f"UNSUPPORTED_TITLE_PROMISE_{risk_key.upper()}",
                        severity="BLOCK",
                        token=tok,
                        message=f"Clickbait/oversell block: title claims '{tok}', which is not backed by ClaimGraph. {rule_note}",
                        remediation=f"Remove or scope '{tok}' to match the actually proved/tested claims.",
                    )
                )

    # 2. Check Header Drift (running_title introduces stronger promise than full_title!)
    if plain_run:
        if len(plain_run) > max_running_chars:
            findings.append(
                TitlePromiseFinding(
                    code="RUNNING_HEADER_OVERFLOW",
                    severity="WARN",
                    token=plain_run,
                    message=f"Running title ({len(plain_run)} chars) exceeds safe header budget ({max_running_chars} chars).",
                    remediation="Shorten running title while preserving exact scope.",
                )
            )
        for risk_key, (rx, _) in _HIGH_RISK_PROMISE_RULES.items():
            rm = rx.search(plain_run)
            if rm and not rx.search(plain):
                findings.append(
                    TitlePromiseFinding(
                        code="RUNNING_HEADER_PROMISE_DRIFT",
                        severity="BLOCK",
                        token=rm.group(0),
                        message=f"Header drift: running title claims '{rm.group(0)}' absent from full title.",
                        remediation="Align running title strictly within the scope of the full title.",
                    )
                )

    # 3. Check Scope-Stripped Title when comparing candidate against original_title
    if original_title:
        orig_plain = _strip_latex_to_plain(original_title)
        orig_words = orig_plain.split()
        # Detect stripping key domain/task qualifier words when shrinking aggressively
        orig_content = {
            w.lower()
            for w in re.findall(r"[A-Za-z]{4,}", orig_plain)
            if w.lower() not in {"with", "from", "that", "this", "using", "based", "towards", "toward", "study", "analysis", "method", "approach", "novel"}
        }
        cand_content = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", plain)}
        overlap = len(orig_content & cand_content) / max(len(orig_content), 1)
        if len(orig_words) >= 6 and len(words) <= 3 and overlap < 0.35:
            findings.append(
                TitlePromiseFinding(
                    code="SCOPE_STRIPPED_TITLE",
                    severity="BLOCK",
                    token=plain,
                    message=f"Candidate shrinks '{orig_plain}' to {len(words)} words with low domain/scope overlap ({overlap:.0%}), risking over-broad scope.",
                    remediation="Retain the essential task/setting qualifier so the title cannot mislead readers.",
                )
            )
        # Detect Acronym Theater (coining an ALL-CAPS prefix not present in original or claims!)
        m_acro = re.match(r"^([A-Z]{2,}[A-Za-z0-9\-]*):\s", plain)
        if m_acro and m_acro.group(1) not in orig_plain and m_acro.group(1).lower() not in claim_corpus:
            findings.append(
                TitlePromiseFinding(
                    code="ACRONYM_THEATER_UNGROUNDED",
                    severity="WARN",
                    token=m_acro.group(1),
                    message=f"Candidate invents ungrounded acronym prefix '{m_acro.group(1)}:' absent from manuscript claims.",
                    remediation="Name the scientific mechanism directly instead of inventing cosmetic acronyms.",
                )
            )

    # 4. Filler prefix warning
    fm = _FILLER_PREFIX_RE.match(plain)
    if fm:
        findings.append(
            TitlePromiseFinding(
                code="FILLER_TITLE_PREFIX",
                severity="WARN",
                token=fm.group(0),
                message=f"Title opens with low-information filler '{fm.group(0)}'.",
                remediation="Lead directly with the scientific mechanism, discovery, or object.",
            )
        )

    status: Literal["PASS", "FAIL"] = "FAIL" if any(f.severity == "BLOCK" for f in findings) else "PASS"
    return TitlePromiseAudit(
        status=status,
        title=plain,
        running_title=plain_run,
        word_count=len(words),
        running_title_chars=len(plain_run),
        findings=findings,
        verified_promise_tokens=verified_tokens,
    )


@lru_cache(maxsize=1)
def _load_title_profiles() -> dict[str, Any]:
    path = Path(__file__).resolve().parents[1] / "corpus" / "data" / "title_profiles_v11.json"
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def build_title_candidate_lab(
    bundle: TitleBundle,
    *,
    claim_graph: ClaimGraph | None = None,
    candidate_proposals: list[dict[str, str]] | None = None,
) -> TitleCandidateLabReport:
    """Evaluate original title + multi-strategy candidates and generate 3-stage blind evaluation packets."""
    orig_audit = audit_title_promises(
        bundle.full_title,
        running_title=bundle.running_title,
        claim_graph=claim_graph,
    )
    candidates: list[TitleCandidate] = [
        TitleCandidate(
            candidate_id="T0_original",
            strategy="original",
            full_title=bundle.full_title,
            running_title=bundle.running_title or bundle.plain_text_title[:64],
            rationale="Baseline original manuscript title retained as control arm.",
            eligible=orig_audit.status == "PASS",
            promise_audit=orig_audit,
        )
    ]

    for idx, prop in enumerate(candidate_proposals or [], 1):
        strat: TitleStrategy = prop.get("strategy", "minimal_repair")  # type: ignore[assignment]
        ft = prop["full_title"]
        rt = prop.get("running_title") or _strip_latex_to_plain(ft)[:64]
        audit = audit_title_promises(
            ft,
            running_title=rt,
            claim_graph=claim_graph,
            original_title=bundle.full_title,
        )
        candidates.append(
            TitleCandidate(
                candidate_id=prop.get("candidate_id") or f"T{idx}_{strat}",
                strategy=strat,
                full_title=ft,
                running_title=rt,
                rationale=prop.get("rationale", ""),
                eligible=audit.status == "PASS",
                ineligibility_reason="; ".join(f.message for f in audit.findings if f.severity == "BLOCK"),
                promise_audit=audit,
            )
        )

    blind_prompts = {
        "stage1_title_only_prediction": (
            "Given ONLY this anonymized paper title, predict: (1) the exact task/problem, "
            "(2) the proposed scientific mechanism or theorem, (3) what evidence type you expect, "
            "and (4) the exact boundary/scope where results apply."
        ),
        "stage2_abstract_fulfillment": (
            "Now read the abstract. Score 0-10 how faithfully the abstract fulfills the expectation "
            "created by the title, flagging ANY oversell, hidden restriction, or mismatch."
        ),
        "stage3_delayed_recall_anchor": (
            "Close the manuscript and recall in 1 sentence what scientific object/discovery the paper "
            "established; verify recall tracks the true discovery rather than an empty buzzword."
        ),
    }

    return TitleCandidateLabReport(
        original_bundle=bundle,
        original_audit=orig_audit,
        candidates=candidates,
        blind_eval_prompts=blind_prompts,
        corpus_reference=_load_title_profiles(),
    )
