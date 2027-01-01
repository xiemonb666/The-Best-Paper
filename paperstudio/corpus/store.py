"""Curated exemplar corpus with SQLite FTS5 + structured problem-driven retrieval.

Maintains strict separation between:
- `curated_v4`: Primary-source verified cross-domain masterpieces (explicitly tracking
  single-harness `candidate_primary_verified` vs dual-harness `dual_verified` status).
- `legacy_v3_reading`: The 15 close-reading classics carried over from v3 (`reading-cases.csv`).
- `legacy_v3_award`: The 45 theory award/comparable/author/mixed cases from v3 (`cases.csv`).

Retrieval is driven by *reader bottleneck* + paper type + domain + venue + FTS5 query,
and returns an empty hit list cleanly when no high-quality exemplar genuinely applies—
never forcing ResNet/GAN/Attention onto unrelated manuscripts.
"""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

DATA_DIR = Path(__file__).resolve().parent / "data"


DeepReadStatus = Literal[
    "PRIMARY_PAGE_VERIFIED_4TESTS",
    "V8_DOSSIER_EXTRACTED",
    "PRIMARY_EXCERPT_VERIFIED",
    "SHA_IDENTITY_ONLY",
    "COLLECTED_STATS_ONLY",
    "LEGACY_UNREVIEWED",
]


class ExemplarRecord(BaseModel):
    id: str
    code: str = ""
    tier: Literal["curated_v4", "curated_v7_batch", "legacy_v3_reading", "legacy_v3_award"]
    status: Literal["dual_verified", "candidate_primary_verified", "sha_identity_verified", "legacy_v3_unreviewed"]
    deep_read_status: DeepReadStatus = "LEGACY_UNREVIEWED"
    title: str
    authors: str = ""
    venue: str
    year: int | None = None
    award_status: str = ""
    paper_types: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)
    bottleneck_tags: list[str] = Field(default_factory=list)
    source_url: str = ""
    pdf_sha256: str = ""
    pdf_pages: int | None = None
    version_note: str = ""
    verified_quote: str = ""
    quote_page: int | None = None
    opening_move: str = ""
    turning_point: str = ""
    formula_craft: str = ""
    figure_craft: str = ""
    limitations_and_honesty: str = ""
    transferable_move: str = ""
    when_it_fails: str = ""
    details: dict[str, Any] = Field(default_factory=dict)


class RetrievalQuery(BaseModel):
    bottleneck_tags: list[str] = Field(default_factory=list)
    query_text: str = ""
    paper_type: str | None = None
    domain: str | None = None
    venue: str | None = None
    tiers: list[str] | None = None
    verified_only: bool = False
    limit: int = 5
    min_score: float = 0.5


class RetrievalHit(BaseModel):
    exemplar: ExemplarRecord
    score: float
    matched_reasons: list[str] = Field(default_factory=list)


class RetrievalResult(BaseModel):
    query: RetrievalQuery
    total_candidates: int
    hits: list[RetrievalHit]
    empty_reason: str | None = None


def _parse_int(val: Any) -> int | None:
    try:
        s = str(val).strip()
        if not s:
            return None
        return int(s)
    except (ValueError, TypeError):
        return None


def _infer_v3_reading_tags(row: dict[str, str]) -> tuple[list[str], list[str], list[str]]:
    """Map v3 reading-cases.csv move/title into structured problem tags & domains."""
    move = row.get("move", "")
    cid = row.get("id", "")
    mapping: dict[str, tuple[list[str], list[str], list[str]]] = {
        "G01": (["mechanism", "generative"], ["generative"], ["role_analogy", "unmotivated_equation", "memorability_anchor"]),
        "G02": (["architecture", "mechanism"], ["vision", "optimization"], ["missing_expectation_gap", "existence_vs_reachability", "proxy_vs_real_metric"]),
        "G03": (["architecture", "systems"], ["language", "general"], ["remove_inductive_bias", "honest_baseline_comparison", "figure_before_formalism"]),
        "G04": (["mechanism", "empirical", "theory"], ["vision", "statistics"], ["counterexample_design", "intervention_experiment", "missing_expectation_gap"]),
        "G05": (["mechanism", "empirical"], ["vision", "general"], ["falsifiable_hypothesis", "honest_baseline_comparison", "memorability_anchor"]),
        "G06": (["theory"], ["statistics", "optimization"], ["minimal_model_reduction", "unmotivated_definition", "quiet_theoretical_clarity"]),
        "G07": (["mechanism", "generative", "theory"], ["generative", "vision"], ["figure_before_formalism", "geometry_to_compute", "unmotivated_equation"]),
        "G08": (["theory", "algorithm"], ["optimization", "statistics"], ["synchronized_coupling", "algorithm_before_after", "honest_rate_and_scope"]),
        "G09": (["empirical", "mechanism"], ["statistics", "general"], ["extend_domain_axis", "reconciling_contradiction", "honest_negative_result"]),
        "G10": (["algorithm"], ["optimization"], ["first_step_hand_calc", "algorithm_before_after", "unmotivated_equation"]),
        "G11": (["theory"], ["statistics", "optimization"], ["quiet_theoretical_clarity", "aligned_equations_no_figure", "unmotivated_definition"]),
        "G12": (["theory"], ["statistics", "optimization"], ["same_solution_different_objective", "quiet_theoretical_clarity", "counterexample_design"]),
        "G13": (["theory", "mechanism"], ["optimization", "general"], ["invariance_counterexample", "proxy_vs_real_metric", "counterexample_design"]),
        "G14": (["mechanism", "empirical"], ["vision", "optimization"], ["intervention_experiment", "competing_explanations", "honest_negative_result"]),
        "G15": (["empirical", "mechanism"], ["vision", "language"], ["extend_domain_axis", "reconciling_contradiction", "honest_negative_result"]),
    }
    return mapping.get(cid, (["theory"], ["general"], [move] if move else []))


def _infer_v3_award_tags(row: dict[str, str]) -> list[str]:
    task = row.get("题型", "")
    tags: list[str] = ["quiet_theoretical_clarity"]
    if "下界" in task:
        tags.extend(["lower_bound_quantifiers", "counterexample_design"])
    if "公式分解" in task:
        tags.append("equation_decomposition")
    if "对照" in task or "特例" in task:
        tags.append("minimal_model_reduction")
    if "成本" in task:
        tags.append("proxy_vs_real_metric")
    if "图注" in task or "表格" in task:
        tags.append("honest_baseline_comparison")
    if "概率" in task or "估计" in task:
        tags.append("unmotivated_equation")
    if "引言" in task:
        tags.append("missing_expectation_gap")
    return list(dict.fromkeys(tags))


_TRACK_TO_TYPES: dict[str, list[str]] = {
    "theory": ["theory"],
    "architecture_mechanism": ["architecture", "mechanism", "systems"],
    "generative_vision": ["architecture", "mechanism", "empirical"],
    "llm_rl_empirical": ["empirical", "algorithm"],
    "nature_science_ai4s": ["nature_science_ai4s", "empirical", "mechanism"],
}

_TRACK_TO_DOMAINS: dict[str, list[str]] = {
    "theory": ["optimization", "statistics"],
    "architecture_mechanism": ["general", "systems", "language", "vision"],
    "generative_vision": ["generative", "vision", "multimodal"],
    "llm_rl_empirical": ["language", "rl"],
    "nature_science_ai4s": ["ai_for_science"],
}


class ExemplarCorpus:
    """In-memory SQLite FTS5 + structured index over curated & legacy exemplars."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = data_dir or DATA_DIR
        self._records: dict[str, ExemplarRecord] = {}
        self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._load_all()
        self._build_fts_index()

    def close(self) -> None:
        conn = getattr(self, "_conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            self._conn = None

    def __del__(self) -> None:
        self.close()

    def _load_all(self) -> None:
        # 1. Load curated_v4 primary-source close readings (both Antigravity & Codex files + peer review upgrades)
        peer_verdicts: dict[str, dict[str, Any]] = {}
        peer_path = self.data_dir / "peer_review_e01_e16.json"
        if peer_path.is_file():
            try:
                peer_raw = json.loads(peer_path.read_text(encoding="utf-8"))
                items = peer_raw if isinstance(peer_raw, list) else peer_raw.get("reviews", peer_raw.get("items", []))
                if isinstance(items, list):
                    for rv in items:
                        if isinstance(rv, dict) and rv.get("id"):
                            peer_verdicts[str(rv["id"])] = rv
            except Exception:
                peer_verdicts = {}

        # Also read v8.0 dual-model adjudicated close-read dossiers & operators if present
        v8_dossiers_by_id: dict[str, dict[str, Any]] = {}
        v8_ops_by_id: dict[str, dict[str, Any]] = {}
        v8_dossiers_path = self.data_dir / "deep_craft_dossiers_v8.json"
        if v8_dossiers_path.is_file():
            try:
                v8_raw = json.loads(v8_dossiers_path.read_text(encoding="utf-8"))
                for d_item in v8_raw.get("dossiers", []) if isinstance(v8_raw, dict) else []:
                    if isinstance(d_item, dict) and d_item.get("adjudication_status") == "dual_model_independent_adjudicated":
                        wid_k = str(d_item.get("work_id", ""))
                        if wid_k:
                            v8_dossiers_by_id[wid_k] = d_item
            except Exception:
                v8_dossiers_by_id = {}
        v8_ops_path = self.data_dir / "transferable_operators_v8.json"
        if v8_ops_path.is_file():
            try:
                ops_raw = json.loads(v8_ops_path.read_text(encoding="utf-8"))
                for op_item in ops_raw.get("operators", []) if isinstance(ops_raw, dict) else []:
                    if isinstance(op_item, dict) and op_item.get("operator_id"):
                        v8_ops_by_id[str(op_item["operator_id"])] = op_item
            except Exception:
                v8_ops_by_id = {}
        v8_dual_ids: set[str] = set(v8_dossiers_by_id)

        # v16 honest provenance: PRIMARY_PAGE_VERIFIED_4TESTS MUST come strictly from
        # primary_deep_reads_v15.json with exact edition verification (SHA-256 or exact ID + page match).
        v15_primary_records: list[dict[str, Any]] = []
        v15_primary_by_sha: dict[str, dict[str, Any]] = {}
        v15_primary_by_id: dict[str, dict[str, Any]] = {}
        v15_primary_by_prefix: dict[str, list[dict[str, Any]]] = {}
        v15_primary_path = self.data_dir / "primary_deep_reads_v15.json"
        self._primary_4test_registry_present = v15_primary_path.is_file()
        def _valid_4test_record(rec15: dict[str, Any]) -> bool:
            return (
                isinstance(rec15, dict)
                and bool(rec15.get("paper_id"))
                and rec15.get("deep_read_status") == "PRIMARY_PAGE_VERIFIED_4TESTS"
                and isinstance(rec15.get("artifact_ablation"), dict)
                and isinstance(rec15.get("assumption_perturbation"), dict)
                and bool(rec15.get("key_object_locators"))
                and bool(rec15.get("pivotal_evidence"))
            )

        if v15_primary_path.is_file():
            try:
                p15_raw = json.loads(v15_primary_path.read_text(encoding="utf-8"))
                for rec15 in p15_raw.get("records", []) if isinstance(p15_raw, dict) else []:
                    if _valid_4test_record(rec15):
                        v15_primary_records.append(rec15)
                        pid15 = str(rec15["paper_id"])
                        v15_primary_by_id[pid15] = rec15
                        sha15 = str(rec15.get("pdf_sha256") or "").strip().lower()
                        if sha15:
                            v15_primary_by_sha[sha15] = rec15
                        prefix15 = pid15.split("_", 1)[0]
                        if prefix15 and prefix15.startswith("M"):
                            v15_primary_by_prefix.setdefault(prefix15, []).append(rec15)
            except Exception:
                v15_primary_records = []
                v15_primary_by_sha = {}
                v15_primary_by_id = {}
                v15_primary_by_prefix = {}
        matched_v15_paper_ids: set[str] = set()
        self._primary_4test_registry_count = len(v15_primary_records)

        def _match_v15_edition(eid_key: str, item_sha: str, item_pages: int | None) -> dict[str, Any] | None:
            sha_norm = (item_sha or "").strip().lower()
            if sha_norm and sha_norm in v15_primary_by_sha:
                rec15 = v15_primary_by_sha[sha_norm]
                rec_pages = _parse_int(rec15.get("pdf_pages"))
                if rec_pages is not None and item_pages is not None and rec_pages != item_pages:
                    return None
                return rec15
            # Exact ID match requires compatible page count and no SHA conflict; never match by prefix without SHA!
            cand = v15_primary_by_id.get(eid_key)
            if cand is None:
                return None
            rec_sha = str(cand.get("pdf_sha256") or "").strip().lower()
            if sha_norm and rec_sha and sha_norm != rec_sha:
                return None
            rec_pages = _parse_int(cand.get("pdf_pages"))
            if rec_pages is not None and item_pages is not None and rec_pages != item_pages:
                return None
            return cand

        for fname in (
            "exemplars_v4.json",
            "exemplars_codex_v4.json",
            "exemplars_latest_2025_2026.json",
            "exemplars_v8_awards_nature.json",
            "exemplars_landmarks_v5.json",
            "exemplars_batch100_v6.json",
        ):
            v4_path = self.data_dir / fname
            if not v4_path.is_file():
                continue
            is_batch_catalog = fname == "exemplars_batch100_v6.json"
            raw_list = json.loads(v4_path.read_text(encoding="utf-8"))
            if isinstance(raw_list, dict):
                raw_list = raw_list.get("exemplars", raw_list.get("items", []))
            for item in raw_list:
                eid = item["id"]
                if eid in self._records:
                    continue
                intro = item.get("intro_arc", {})
                formula = item.get("formula_craft", {})
                fig = item.get("figure_craft", {})
                # Honest verification provenance: batch100_v6 entries verified PDF SHA-256 & title page
                # unless upgraded by independent dual-model v8.0 close-reading adjudication!
                if is_batch_catalog:
                    if item.get("status") not in ("dual_verified", "sha_identity_verified", "candidate_primary_verified"):
                        continue
                    if eid in v8_dual_ids:
                        status = "dual_verified"
                        tier = "curated_v4"
                    else:
                        has_close_read = bool(item.get("transferable_move") or intro.get("verified_quote"))
                        status = "candidate_primary_verified" if has_close_read else "sha_identity_verified"
                        tier = "curated_v7_batch"
                else:
                    status = item.get("status", "candidate_primary_verified")
                    if eid in v8_dual_ids or (eid in peer_verdicts and peer_verdicts[eid].get("verdict") == "dual_verified"):
                        status = "dual_verified"
                    if status not in ("dual_verified", "candidate_primary_verified", "sha_identity_verified", "legacy_v3_unreviewed"):
                        status = "candidate_primary_verified"
                    tier = "curated_v4"
                group_slug = str(item.get("group") or "")
                mapped_types = item.get("paper_types") or _TRACK_TO_TYPES.get(group_slug) or ([group_slug] if group_slug else [])
                mapped_domains = item.get("domains") or _TRACK_TO_DOMAINS.get(group_slug) or ([group_slug] if group_slug else [])
                if isinstance(formula, dict):
                    f_loc = str(formula.get("key_location", "")).strip()
                    f_body = f"{formula.get('pre_formula_question', '')} {formula.get('post_formula_insight', '')}".strip()
                    formula_craft_str = f"{f_loc}: {f_body}".strip(": ") if (f_loc or f_body) else ""
                else:
                    formula_craft_str = str(formula or "").strip()
                if isinstance(fig, dict):
                    fig_loc = str(fig.get("key_location", "")).strip()
                    fig_body = str(fig.get("first_focal_point", "")).strip()
                    figure_craft_str = f"{fig_loc}: {fig_body}".strip(": ") if (fig_loc or fig_body) else ""
                else:
                    figure_craft_str = str(fig or "").strip()
                intro_d = intro if isinstance(intro, dict) else {}
                dos = v8_dossiers_by_id.get(eid) or {}
                d_layers = dos.get("layers") if isinstance(dos.get("layers"), dict) else {}
                d_obs = d_layers.get("1_observed") if isinstance(d_layers.get("1_observed"), dict) else {}
                d_est = d_layers.get("2_scientifically_established") if isinstance(d_layers.get("2_scientifically_established"), dict) else {}
                d_ed = d_layers.get("4_editorial_interpretation") if isinstance(d_layers.get("4_editorial_interpretation"), dict) else {}
                d_op_ids = d_layers.get("5_transferable_operator_ids") or []
                d_first_op = v8_ops_by_id.get(str(d_op_ids[0])) if d_op_ids else None
                d_counter = dos.get("verified_counter_quote") if isinstance(dos.get("verified_counter_quote"), dict) else {}

                v_quote = str(
                    intro_d.get("verified_quote")
                    or item.get("verified_quote")
                    or d_obs.get("verified_verbatim_quote")
                    or d_counter.get("quote")
                    or ""
                )
                v_qpage = _parse_int(
                    intro_d.get("quote_page")
                    or item.get("quote_page")
                    or d_obs.get("quote_page")
                    or d_counter.get("page")
                )
                v_open = str(intro_d.get("opening_hook") or item.get("opening_move") or d_obs.get("opening_hook_with_page") or "")
                v_turn = str(intro_d.get("turning_point") or item.get("turning_point") or d_ed.get("decisive_belief_update_moment") or "")
                v_form = formula_craft_str or str(d_obs.get("first_key_equation_location_and_framing") or "")
                v_fig = figure_craft_str or str(d_obs.get("figure1_location_visual_role_and_caption_craft") or "")
                v_lim = str(item.get("limitations_and_honesty") or d_est.get("explicit_scope_and_limitations_with_pages") or "")
                v_move = str(
                    item.get("transferable_move")
                    or ("; ".join(str(x) for x in (d_first_op.get("editorial_action") or [])[:3]) if isinstance(d_first_op, dict) else "")
                )
                v_fail = str(
                    item.get("when_it_fails")
                    or ("; ".join(str(x) for x in (d_first_op.get("failure_conditions") or [])[:2]) if isinstance(d_first_op, dict) else "")
                )
                v_tags = list(item.get("bottleneck_tags") or [])
                if not v_tags and isinstance(d_first_op, dict):
                    v_tags = list(d_first_op.get("bottleneck_tags") or [])[:5]

                item_pdf_pages = _parse_int(item.get("pdf_pages"))
                v15_match = _match_v15_edition(eid, str(item.get("pdf_sha256", "")), item_pdf_pages)
                if v15_match is not None:
                    matched_v15_paper_ids.add(str(v15_match["paper_id"]))
                    deep_status: DeepReadStatus = "PRIMARY_PAGE_VERIFIED_4TESTS"
                elif eid in v8_dual_ids and bool(v_quote and v_open and v_turn and v_fail):
                    deep_status = "V8_DOSSIER_EXTRACTED"
                elif status in ("dual_verified", "candidate_primary_verified") and bool(v_quote):
                    deep_status = "PRIMARY_EXCERPT_VERIFIED"
                elif status == "sha_identity_verified":
                    deep_status = "SHA_IDENTITY_ONLY"
                elif status in ("dual_verified", "candidate_primary_verified"):
                    deep_status = "COLLECTED_STATS_ONLY"
                else:
                    deep_status = "LEGACY_UNREVIEWED"

                rec = ExemplarRecord(
                    id=eid,
                    code=item.get("code", eid),
                    tier=tier,
                    status=status,
                    deep_read_status=deep_status,
                    title=item["title"],
                    authors=item.get("authors", ""),
                    venue=item.get("venue") or item.get("group", "verified_corpus"),
                    year=_parse_int(item.get("year")),
                    award_status=item.get("award_status", ""),
                    paper_types=mapped_types,
                    domains=mapped_domains,
                    bottleneck_tags=v_tags,
                    source_url=item.get("source_url", ""),
                    pdf_sha256=item.get("pdf_sha256", ""),
                    pdf_pages=_parse_int(item.get("pdf_pages")),
                    version_note=item.get("version_note", ""),
                    verified_quote=v_quote,
                    quote_page=v_qpage,
                    opening_move=v_open,
                    turning_point=v_turn,
                    formula_craft=v_form,
                    figure_craft=v_fig,
                    limitations_and_honesty=v_lim,
                    transferable_move=v_move,
                    when_it_fails=v_fail,
                    details={
                        **item,
                        **({"peer_review": peer_verdicts[eid]} if eid in peer_verdicts else {}),
                        **({"primary_deep_read_v15": v15_match} if v15_match is not None else {}),
                    },
                )
                self._records[rec.id] = rec

        # 2. Load legacy v3 reading cases (G01-G15)
        legacy_dir = self.data_dir / "legacy_v3"
        reading_csv = legacy_dir / "reading-cases.csv"
        if reading_csv.is_file():
            with reading_csv.open(encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    ptypes, doms, tags = _infer_v3_reading_tags(row)
                    rec = ExemplarRecord(
                        id=row["id"],
                        code=f"{row['id']}_{row.get('move', '')}",
                        tier="legacy_v3_reading",
                        status="legacy_v3_unreviewed",
                        title=row["title"],
                        venue=row["venue"],
                        paper_types=ptypes,
                        domains=doms,
                        bottleneck_tags=tags,
                        source_url=row.get("url", ""),
                        pdf_sha256=row.get("sha256", ""),
                        pdf_pages=_parse_int(row.get("pdf_pages")),
                        verified_quote=row.get("phrase", ""),
                        quote_page=_parse_int(row.get("page")),
                        opening_move=row.get("first", ""),
                        turning_point=row.get("turn", ""),
                        formula_craft=row.get("math", ""),
                        figure_craft=row.get("visual", ""),
                        limitations_and_honesty=row.get("limit", ""),
                        transferable_move=row.get("imitate", ""),
                        when_it_fails=row.get("limit", ""),
                        details=dict(row),
                    )
                    self._records[rec.id] = rec

        # 3. Load legacy v3 theory award cases (45 rows); never overwrite curated_v4 IDs
        cases_csv = legacy_dir / "cases.csv"
        if cases_csv.is_file():
            with cases_csv.open(encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    raw_cid = row["编号"]
                    cid = f"V3_{raw_cid}" if raw_cid in self._records else raw_cid
                    tags = _infer_v3_award_tags(row)
                    rec = ExemplarRecord(
                        id=cid,
                        code=raw_cid,
                        tier="legacy_v3_award",
                        status="legacy_v3_unreviewed",
                        title=row["标题"],
                        venue=f"{row['会议']} {row['年份']}",
                        year=_parse_int(row.get("年份")),
                        award_status=row.get("获奖来源", ""),
                        paper_types=["theory"],
                        domains=["optimization", "statistics", "general"],
                        bottleneck_tags=tags,
                        source_url=row.get("所读PDF", ""),
                        verified_quote=row.get("原文短语", ""),
                        quote_page=_parse_int(row.get("短语页")),
                        opening_move=row.get("起点", ""),
                        turning_point=row.get("转折", ""),
                        formula_craft=f"{row.get('形式', '')}: {row.get('读式', '')} {row.get('前后文', '')}".strip(),
                        figure_craft=row.get("呈现手法", ""),
                        limitations_and_honesty=row.get("边界", ""),
                        transferable_move=row.get("迁移动作", ""),
                        when_it_fails=row.get("边界", ""),
                        details=dict(row),
                    )
                    self._records[rec.id] = rec

    def _build_fts_index(self) -> None:
        cur = self._conn.cursor()
        cur.execute(
            """
            CREATE VIRTUAL TABLE exemplars_fts USING fts5(
                id UNINDEXED,
                title,
                venue,
                tags,
                opening_move,
                turning_point,
                formula_craft,
                figure_craft,
                transferable_move,
                when_it_fails,
                verified_quote
            )
            """
        )
        for rec in self._records.values():
            cur.execute(
                """
                INSERT INTO exemplars_fts (
                    id, title, venue, tags, opening_move, turning_point,
                    formula_craft, figure_craft, transferable_move, when_it_fails, verified_quote
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec.id,
                    rec.title,
                    rec.venue,
                    " ".join(rec.bottleneck_tags + rec.paper_types + rec.domains),
                    rec.opening_move,
                    rec.turning_point,
                    rec.formula_craft,
                    rec.figure_craft,
                    rec.transferable_move,
                    rec.when_it_fails,
                    rec.verified_quote,
                ),
            )
        self._conn.commit()

    def get(self, exemplar_id: str) -> ExemplarRecord | None:
        return self._records.get(exemplar_id)

    def get_many(self, exemplar_ids: list[str]) -> dict[str, ExemplarRecord]:
        return {eid: rec for eid in exemplar_ids if (rec := self._records.get(eid)) is not None}

    def list_all(self, tier: str | None = None) -> list[ExemplarRecord]:
        items = list(self._records.values())
        if tier:
            items = [x for x in items if x.tier == tier]
        return items

    def stats(self) -> dict[str, Any]:
        by_tier: dict[str, int] = {}
        by_status: dict[str, int] = {}
        by_deep_read_status: dict[str, int] = {}
        by_domain: dict[str, int] = {}
        by_type: dict[str, int] = {}
        for r in self._records.values():
            by_tier[r.tier] = by_tier.get(r.tier, 0) + 1
            by_status[r.status] = by_status.get(r.status, 0) + 1
            by_deep_read_status[r.deep_read_status] = by_deep_read_status.get(r.deep_read_status, 0) + 1
            for d in r.domains:
                by_domain[d] = by_domain.get(d, 0) + 1
            for t in r.paper_types:
                by_type[t] = by_type.get(t, 0) + 1
        return {
            "total": len(self._records),
            "by_tier": by_tier,
            "by_status": by_status,
            "by_deep_read_status": by_deep_read_status,
            "primary_4test_deep_read_count": getattr(self, "_primary_4test_registry_count", 0),
            "primary_4test_catalog_matched_count": by_deep_read_status.get("PRIMARY_PAGE_VERIFIED_4TESTS", 0),
            "v8_dossier_count": by_deep_read_status.get("V8_DOSSIER_EXTRACTED", 0),
            "primary_4test_registry_present": getattr(self, "_primary_4test_registry_present", False),
            "by_domain": by_domain,
            "by_paper_type": by_type,
        }

    def retrieve(self, query: RetrievalQuery) -> RetrievalResult:
        """Problem-driven structured + FTS5 retrieval.

        Returns an empty list cleanly if no exemplar clears `min_score` so the
        editorial engine never forces an irrelevant classic onto a paper.
        """
        fts_ranks: dict[str, float] = {}
        if query.query_text.strip() and self._conn is not None:
            # Build safe FTS5 OR query sanitizing internal quotes & operators
            tokens = []
            for raw_tok in query.query_text.replace("/", " ").replace("-", " ").split():
                cleaned = raw_tok.replace('"', "").replace("'", "").strip("()*:^")
                if len(cleaned) >= 2 and cleaned.upper() not in ("AND", "OR", "NOT", "NEAR"):
                    tokens.append(cleaned)
            if tokens:
                fts_expr = " OR ".join(f'"{t}"' for t in tokens[:12])
                try:
                    rows = self._conn.execute(
                        "SELECT id, bm25(exemplars_fts) AS rank FROM exemplars_fts "
                        "WHERE exemplars_fts MATCH ? ORDER BY rank LIMIT 40",
                        (fts_expr,),
                    ).fetchall()
                    for r in rows:
                        # bm25 returns negative values (more negative = better)
                        fts_ranks[r["id"]] = min(4.0, max(0.5, -float(r["rank"]) * 0.5 + 1.0))
                except sqlite3.OperationalError:
                    fts_ranks = {}

        hits: list[RetrievalHit] = []
        target_tags = {t.lower().strip() for t in query.bottleneck_tags if t.strip()}
        target_type = query.paper_type.lower().strip() if query.paper_type else None
        target_domain = query.domain.lower().strip() if query.domain else None
        target_venue = query.venue.lower().strip().replace("nips", "neurips") if query.venue else None

        candidates = list(self._records.values())
        if query.tiers:
            allowed_tiers = set(query.tiers)
            candidates = [c for c in candidates if c.tier in allowed_tiers]
        if query.verified_only:
            # Prefer close-read verified exemplars when bottleneck tags are targeted; keep sha_identity_verified visible for general browsing
            allowed_statuses = (
                ("dual_verified", "candidate_primary_verified")
                if query.bottleneck_tags
                else ("dual_verified", "candidate_primary_verified", "sha_identity_verified")
            )
            candidates = [c for c in candidates if c.status in allowed_statuses]

        for rec in candidates:
            score = 0.0
            reasons: list[str] = []

            # 1. Bottleneck tag match (primary driver!)
            rec_tags = {t.lower() for t in rec.bottleneck_tags}
            overlap = sorted(target_tags & rec_tags)
            if overlap:
                score += 3.0 * len(overlap)
                reasons.append(f"难点匹配: {', '.join(overlap)}")

            # 2. FTS5 text match
            if rec.id in fts_ranks:
                score += fts_ranks[rec.id]
                reasons.append("文本/动作语义命中")

            # 3. Paper type & domain affinity (boost, never standalone if tags/query didn't match at all unless neither provided)
            has_signal = bool(overlap or rec.id in fts_ranks or (not target_tags and not query.query_text.strip()))
            if has_signal:
                if target_type and target_type in [t.lower() for t in rec.paper_types]:
                    score += 1.2
                    reasons.append(f"论文类型匹配: {target_type}")
                if target_domain and target_domain in [d.lower() for d in rec.domains]:
                    score += 1.0
                    reasons.append(f"研究领域匹配: {target_domain}")
                if target_venue and target_venue in rec.venue.lower().replace("nips", "neurips"):
                    score += 0.6
                    reasons.append(f"目标会刊参考: {rec.venue}")
                # Slight quality preference for primary-source curated_v4 records
                if rec.tier == "curated_v4" and score > 0:
                    score += 0.4

            if score >= query.min_score:
                hits.append(RetrievalHit(exemplar=rec, score=round(score, 3), matched_reasons=reasons))

        hits.sort(key=lambda h: (-h.score, 0 if h.exemplar.tier == "curated_v4" else 1, h.exemplar.id))
        top_hits = hits[: query.limit]
        empty_reason = None
        if not top_hits:
            empty_reason = "当前难点与限定条件下未找到高相关精选范例，请直接依据本稿科学事实与清晰度写作，勿强套经典模板。"
        return RetrievalResult(
            query=query,
            total_candidates=len(candidates),
            hits=top_hits,
            empty_reason=empty_reason,
        )


_DEFAULT_CORPUS: ExemplarCorpus | None = None


def get_default_corpus() -> ExemplarCorpus:
    """Return a shared read-only default ExemplarCorpus (avoids repeated FTS5 rebuilds & connection leaks)."""
    global _DEFAULT_CORPUS
    if _DEFAULT_CORPUS is None:
        _DEFAULT_CORPUS = ExemplarCorpus()
    return _DEFAULT_CORPUS
