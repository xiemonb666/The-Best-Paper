"""L1-L5 Citation Closure, Real Metadata Verification, and Scientific Support Gate (v11.0)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import Field

from paperstudio.guard._syntax import visible
from paperstudio.ingest.common import Manuscript, bib_keys as parse_bib_keys
from paperstudio.models import Schema

L2Status = Literal["VERIFIED_REAL", "CONFIRMED_FABRICATED", "METADATA_CONFLICT", "NETWORK_UNAVAILABLE", "NOT_CHECKED"]
L3SupportStatus = Literal["SUPPORTED", "CONTRADICTED", "DISTORTED_SCOPE", "UNVERIFIED_FULLTEXT", "NOT_CHECKED"]

_CITE_CMD_RE = re.compile(r"\\(?!nocite\b)[a-zA-Z]*cite[a-zA-Z]*\*?(?:\s*\[[^\]]*\])*\s*\{([^{}]+)\}", re.I)
_BIBITEM_RE = re.compile(r"\\bibitem\s*(?:\[[^\]]*\])?\s*\{([^{}]+)\}")
_INPUT_RE = re.compile(r"\\(input|include|bibliography|addbibresource)\s*(?:\[[^\]]*\]\s*)?\{([^{}]+)\}")
_INPUT_EXTENSIONS = (".tex", ".bbl", ".bib", ".ltx")


def _expand_inputs(
    text: str, project_root: str | Path, bib_keys: set[str], warnings: list[str],
) -> str:
    """Read literal dependencies under an explicitly supplied manuscript root."""
    entry = Path(project_root) / "main.tex"
    project = Manuscript(entry, "latex")
    # Bound both deeply nested inputs and repeated expansion of a shallow tree.
    remaining = 32_000_000
    count = 0

    def expand(source: Path, clean: str, chain: tuple[Path, ...]) -> str:
        def include(match: re.Match[str]) -> str:
            nonlocal remaining, count
            command, argument = match.groups()
            resource = command in {"bibliography", "addbibresource"}
            extensions = (".bib",) if resource else _INPUT_EXTENSIONS
            for raw_name in argument.split(",") if resource else [argument]:
                count += 1
                if count > 1000 or len(chain) >= 32 or remaining <= 0:
                    raise ValueError("local input scan limit reached")
                name = raw_name.strip()
                suffix = Path(name).suffix.lower()
                target = None
                if name and "\\" not in name and (not suffix or suffix in extensions):
                    target = project.resolve(source, name, ("",) if suffix else extensions)
                if target is None:
                    warnings.append(f"Unresolved local {command} file {name!r}.")
                    continue
                try:
                    path = target.resolve(strict=True)
                    if not path.is_relative_to(project.root) or path.suffix.lower() not in extensions:
                        warnings.append(f"Unsafe local {command} file {name!r}.")
                        continue
                    if path in chain:
                        warnings.append(f"Circular input {name!r}.")
                        continue
                    with path.open("rb") as stream:
                        data = stream.read(remaining + 1)
                    remaining -= len(data)
                    if remaining < 0:
                        raise ValueError("local input scan limit reached")
                    if path.suffix.lower() == ".bib":
                        bib_keys.update(parse_bib_keys(data))
                    else:
                        body, _ = visible(data.decode("utf-8-sig"), markdown=False)
                        return "\n" + expand(path, body, (*chain, path)) + "\n"
                except (OSError, UnicodeError, RuntimeError):
                    warnings.append(f"Unreadable local {command} file {name!r}.")
            return "\n"

        return _INPUT_RE.sub(include, clean)

    return expand(entry, text, ())


class CitationSupportRecord(Schema):
    cite_key: str
    l1_in_bib: bool
    l2_metadata_status: L2Status = "NOT_CHECKED"
    l3_claim_support_status: L3SupportStatus = "NOT_CHECKED"
    cited_claim_context: str = ""
    is_load_bearing: bool = False
    note: str = ""


class CitationGateReport(Schema):
    status: Literal["PASS", "FAIL", "UNKNOWN"]
    total_cited_keys: int = 0
    undefined_cite_keys: list[str] = Field(default_factory=list)
    uncited_bib_keys: list[str] = Field(default_factory=list)
    confirmed_fabricated_keys: list[str] = Field(default_factory=list)
    contradicted_or_distorted_keys: list[str] = Field(default_factory=list)
    network_unavailable_keys: list[str] = Field(default_factory=list)
    missing_required_baselines: list[str] = Field(default_factory=list)
    records: list[CitationSupportRecord] = Field(default_factory=list)
    failure_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def evaluate_citation_gate_l1_l5(
    tex_source: str,
    *,
    bib_text: str = "",
    explicit_bib_keys: set[str] | None = None,
    metadata_results: dict[str, L2Status] | None = None,
    support_results: dict[str, L3SupportStatus] | None = None,
    load_bearing_keys: set[str] | None = None,
    required_baseline_keys: set[str] | None = None,
    project_root: str | Path | None = None,
    offline_local_only: bool = False,
) -> CitationGateReport:
    """Evaluate supplied evidence without issuing network requests.

    Pass project_root to read static TeX and bibliography inputs. Unchecked
    metadata prevents PASS unless offline_local_only is explicitly enabled.
    """
    clean, _ = visible(tex_source, markdown=False)
    warnings: list[str] = []
    bib_keys = set(explicit_bib_keys or ())
    if bib_text:
        bib_keys.update(parse_bib_keys(bib_text.encode("utf-8")))
    if project_root is not None:
        try:
            clean = _expand_inputs(clean, project_root, bib_keys, warnings)
        except (OSError, RuntimeError, ValueError) as exc:
            warnings.append(f"Could not complete local input scan ({exc}).")
    elif re.search(r"\\(?:input|include)\s*\{", clean):
        warnings.append("Local inputs were not checked. Supply project_root to resolve them.")
    incomplete_inputs = bool(warnings)
    bib_keys.update(m.group(1).strip() for m in _BIBITEM_RE.finditer(clean))
    cited_order: list[str] = []
    cited_set: set[str] = set()
    cite_contexts: dict[str, str] = {}

    for m in _CITE_CMD_RE.finditer(clean):
        ctx = re.sub(r"\s+", " ", clean[max(0, m.start() - 120) : min(len(clean), m.end() + 120)]).strip()
        for raw_key in m.group(1).split(","):
            k = raw_key.strip()
            if not k:
                continue
            if k not in cited_set:
                cited_set.add(k)
                cited_order.append(k)
                cite_contexts[k] = ctx

    undefined = sorted(cited_set - bib_keys)
    uncited = sorted(bib_keys - cited_set)
    lb_keys = load_bearing_keys or set()
    meta_map = metadata_results or {}
    sup_map = support_results or {}

    records: list[CitationSupportRecord] = []
    fabricated: list[str] = []
    contradicted: list[str] = []
    net_unavail: list[str] = []
    failure_reasons: list[str] = []
    unchecked: list[str] = []

    if undefined:
        failure_reasons.append(f"L1 closure failure: undefined citation keys {undefined[:10]}.")

    for key in cited_order:
        l2 = meta_map.get(key, "NOT_CHECKED")
        l3 = sup_map.get(key, "NOT_CHECKED")
        is_lb = key in lb_keys
        if l2 == "CONFIRMED_FABRICATED":
            fabricated.append(key)
            failure_reasons.append(f"L2 confirmed fabricated citation: '{key}'.")
        elif l2 == "METADATA_CONFLICT":
            warnings.append(f"L2 metadata conflict for '{key}'; verify authors/venue/year.")
        elif l2 == "NETWORK_UNAVAILABLE":
            net_unavail.append(key)
            warnings.append(f"L2 online verification temporarily unavailable for '{key}' (not flagged as fabricated).")
        elif l2 == "NOT_CHECKED":
            unchecked.append(key)
        if l3 in {"CONTRADICTED", "DISTORTED_SCOPE"}:
            contradicted.append(key)
            failure_reasons.append(f"L3/L4 scientific support failure ({l3}) for citation '{key}'.")
        elif is_lb and l3 == "UNVERIFIED_FULLTEXT":
            failure_reasons.append(f"L3 load-bearing citation '{key}' could not be verified against full text.")
        records.append(
            CitationSupportRecord(
                cite_key=key,
                l1_in_bib=key in bib_keys,
                l2_metadata_status=l2,
                l3_claim_support_status=l3,
                cited_claim_context=cite_contexts.get(key, ""),
                is_load_bearing=is_lb,
            )
        )

    missing_baselines = sorted((required_baseline_keys or set()) - cited_set)
    if missing_baselines:
        failure_reasons.append(f"L5 missing required competitive baseline citations: {missing_baselines}.")

    if unchecked:
        scope = " (offline-local-only mode)" if offline_local_only is True else ""
        warnings.append(f"L2 metadata NOT_CHECKED for {len(unchecked)} cited keys{scope}: {unchecked[:10]}.")

    if failure_reasons:
        status: Literal["PASS", "FAIL", "UNKNOWN"] = "FAIL"
    elif incomplete_inputs or (unchecked and offline_local_only is not True):
        status = "UNKNOWN"
    else:
        status = "PASS"

    return CitationGateReport(
        status=status,
        total_cited_keys=len(cited_order),
        undefined_cite_keys=undefined,
        uncited_bib_keys=uncited,
        confirmed_fabricated_keys=fabricated,
        contradicted_or_distorted_keys=contradicted,
        network_unavailable_keys=net_unavail,
        missing_required_baselines=missing_baselines,
        records=records,
        failure_reasons=failure_reasons,
        warnings=warnings,
    )
