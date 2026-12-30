"""Blind reader probes, anonymized A/B pairing, and separated-evidence scoring.

Implements the 11-item scientific reading-experience protocol from MISSION.zh-CN.md:
- Strictly separates 4 evidence channels (`computed`, `model_simulation`,
  `author_self_check`, `human_blind_study`) and programmatically forbids
  filling human delayed-recall or subjective pleasure slots with model runs.
- Enforces factual-error-first scoring: any critical factual/quantifier/denominator
  error immediately disqualifies a variant from winning or tying.
- Scans anonymized blind outputs for accidental leakage of version/model names.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
import re
import tempfile
from collections import defaultdict
from contextlib import ExitStack
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

# Narrowed strictly to tool/harness/eval identifiers + LaTeX author metadata (never false-flagging
# legitimate evaluated models like deepseek, qwen, gemini, claude, gpt-4 in ML papers!).
LEAKAGE_PATTERN = re.compile(
    r"\b(?:paperstudio|paperlab|codex_cli|codex|antigravity|gpt-6\.3|o[13](?:-mini|-preview)?|astra|neon|"
    r"revised_version|original_version|paper_studio)\b"
    r"|\\(?:author|thanks)\s*\{",
    re.I,
)
_TIKZ_STRIP_RE = re.compile(r"\\begin\{tikzpicture\}[\s\S]*?\\end\{tikzpicture\}")
_LAYOUT_CMD_STRIP_RE = re.compile(
    r"\\(?:label|vspace|hspace|centering|noindent|smallskip|medskip|bigskip)\*?(?:\[[^\]]*\])?(?:\{[^{}]*\})?"
)
_INLINE_FMT_STRIP_RE = re.compile(r"\\(?:textbf|emph|textit|textrm)\{([^{}]+)\}")
_MULTI_NL_RE = re.compile(r"\n{3,}")
_TEX_COMMENT_LINE_RE = re.compile(r"^\s*%")


class EvidenceChannel(str, Enum):
    COMPUTED = "computed"
    MODEL_SIMULATION = "model_simulation"
    AUTHOR_SELF_CHECK = "author_self_check"
    HUMAN_BLIND_STUDY = "human_blind_study"


ELEVEN_POINT_RUBRIC: list[dict[str, Any]] = [
    {
        "id": "P01_30s",
        "name": "30秒首印象",
        "material": "仅标题与摘要（限时 30 秒后收起）",
        "question": "这篇论文要解决什么具体问题？核心变化是什么？为什么值得继续读？",
        "human_only": False,
    },
    {
        "id": "P02_page1",
        "name": "首页抓手",
        "material": "仅第一页正文与首图/首表",
        "question": "读完第一页，你最想核实哪一条结论或前提？哪一句话改变了你原本的预期？",
        "human_only": False,
    },
    {
        "id": "P03_curiosity_mask",
        "name": "遮下一段（好奇心触发）",
        "material": "截断至目标段落之前（隐藏下文）",
        "question": "读到这里，你下一步最想知道什么问题？你对答案的初步猜测是什么？",
        "human_only": False,
    },
    {
        "id": "P04_formula_mask",
        "name": "遮关键公式（公式动机）",
        "material": "截断至关键公式出现之前",
        "question": "紧接着出现的公式应当联系哪些变量？你预期它回答什么比较或权衡？",
        "human_only": False,
    },
    {
        "id": "P05_lunch_retell",
        "name": "午饭三句话复述",
        "material": "通读全文后合上稿件",
        "question": "假设午饭时遇到同行朋友，请只用 3–4 句话讲清核心发现、关键原因和最重要边界。",
        "human_only": False,
    },
    {
        "id": "P06_delayed_recall",
        "name": "48–72小时延迟记忆（仅限真人实测）",
        "material": "不重新看稿，48–72 小时后同一位真人独立作答",
        "question": "即使忘记定理编号和公式细节，你现在还记得这篇论文最有价值的科学发现和前提边界是什么？",
        "human_only": True,
    },
    {
        "id": "P07_transfer_question",
        "name": "回实验室的新问题（迁移能力）",
        "material": "通读全文后",
        "question": "如果改动文中的一个假设、资源或实验条件，哪一步证明/结论会最先失效？你能提出一个可能失败的可检验新问题吗？",
        "human_only": False,
    },
    {
        "id": "P08_hierarchy",
        "name": "主次分辨",
        "material": "通读全文后",
        "question": "如果只能保留文中的一条发现，你会选哪一条？哪些结果只是支撑技术或副产品？",
        "human_only": False,
    },
    {
        "id": "P09_deletion",
        "name": "删除敏感度",
        "material": "对照完整版与删除某段/某图后的版本",
        "question": "删去该部分后，你是否丢失了必要条件、归属、推理链或直觉？",
        "human_only": False,
    },
    {
        "id": "P10_fluency",
        "name": "流畅度与回查停顿",
        "material": "通读全文并实时记录停顿点",
        "question": "第一次被迫往回翻查符号或定义发生在哪里？哪些停顿是有价值的思考，哪些是写作障碍？",
        "human_only": False,
    },
    {
        "id": "P11_pleasure",
        "name": "智力乐趣与改判定位",
        "material": "通读全文后",
        "question": "哪一句、哪一条公式、哪一步证明或哪一张图让你产生“原来如此”的改判？允许回答“没有”。",
        "human_only": False,
    },
]


class ProbeBundle(BaseModel):
    manuscript_title: str
    manuscript_sha256: str
    created_at: str
    target_node_id: str | None = None
    probes: dict[str, str] = Field(default_factory=dict)
    trial_dirs: dict[str, str] = Field(default_factory=dict)
    private_key: dict[str, Any] = Field(default_factory=dict)
    rubric: list[dict[str, Any]] = Field(default_factory=lambda: ELEVEN_POINT_RUBRIC)
    warnings: list[str] = Field(default_factory=list)


class ReaderRecord(BaseModel):
    item_id: str
    probe_id: str
    channel: EvidenceChannel
    reader_id: str
    version_label: str
    factual_pass: bool
    free_response: str
    missed_conditions: list[str] = Field(default_factory=list)
    misreadings: list[str] = Field(default_factory=list)
    follow_up_question: str = ""
    recorded_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    delay_hours: float | None = None


def cleanup_blind_trial(trial_dir: str | Path) -> None:
    """Release one staged trial after collection. Never recursively remove a supplied path."""
    path = Path(trial_dir).absolute()
    if (path.resolve() != path or path.parent.parent != Path(tempfile.gettempdir()).resolve()
            or not re.fullmatch(r"paperstudio-blind-[a-z0-9_]+", path.parent.name)
            or not re.fullmatch(r"trial_[0-9a-f]{32}", path.name)):
        raise ValueError("Not a standalone blind trial")
    if path.exists():
        for file in path.iterdir():
            file.unlink()
        path.rmdir()
    if path.parent.exists():
        path.parent.rmdir()


def _stage_trials(
    materials: dict[str, dict[str, str]], private_dir: Path, **metadata: Any,
) -> dict[str, str]:
    """Publish one fresh temporary root per trial. Only distribute the leaf directory.

    Keep paths in the moderator's archive for cleanup across CLI invocations.
    Readers with filesystem tools must be sandboxed to the leaf by their runner.
    """
    private_dir.mkdir(parents=True, exist_ok=True)
    trial_dirs: dict[str, str] = {}
    with ExitStack() as rollback:
        for label, files in materials.items():
            root = Path(tempfile.mkdtemp(prefix="paperstudio-blind-")).resolve()
            trial = root / f"trial_{uuid4().hex}"
            rollback.callback(cleanup_blind_trial, trial)
            trial.mkdir(mode=0o700)
            for name, content in files.items():
                if Path(name).name != name or name in {"", ".", ".."}:
                    raise ValueError("Invalid trial filename")
                (trial / name).write_bytes(content.encode("utf-8"))
            trial_dirs[label] = str(trial)
        manifest = private_dir / f"trials_{uuid4().hex}.json"
        manifest.write_text(json.dumps({"trial_dirs": trial_dirs, **metadata}, indent=2), encoding="utf-8")
        rollback.pop_all()
    return trial_dirs


_READER_EVENTS = {
    "pre_reveal": "Predict the next result, explain your expectation and name an assumption it requires.",
    "post_reveal": "Explain the result and the evidence that confirmed or changed your prediction.",
    "held_out_transfer": "Apply the principle to this new case. Which step transfers and which could fail?",
    "boundary_retention": "From memory, state the necessary conditions and give one case outside their scope.",
    "unaided_lunch_retelling": "Without notes, tell a colleague the finding, mechanism and limit in three sentences.",
    "counterfactual_discrimination": "Which explanation predicts the outcome under this intervention? "
                                      "Give a distinguishing observation and a possible falsifier.",
}


def build_event_reader_probe(
    event: str, *, provenance: str, context: str = "", reveal: str = "", scenario: str = "",
    out_dir: Path | None = None, evaluation_run_id: str | None = None,
) -> dict[str, Any]:
    """Build one exposure. Supply only the authorized prefix as context and an unsolved case as scenario."""
    if event not in _READER_EVENTS:
        raise ValueError("Unknown reader event")
    if provenance not in ("human", "model_simulation"):
        raise ValueError("Expected human or model_simulation provenance")
    if evaluation_run_id is not None and (not isinstance(evaluation_run_id, str) or not evaluation_run_id.strip()):
        raise ValueError("Invalid evaluation_run_id")
    # Select materials before constructing the prompt. No hints during unaided
    # recall, even if the caller supplies the entire study.
    if event == "pre_reveal":
        materials = [context]
    elif event == "post_reveal":
        materials = [context, reveal]
    elif event in ("held_out_transfer", "counterfactual_discrimination"):
        materials = [scenario]
    else:
        materials = []
    prompt = "\n\n".join(part for part in (*materials, _READER_EVENTS[event]) if part)
    channel = EvidenceChannel.HUMAN_BLIND_STUDY if provenance == "human" else EvidenceChannel.MODEL_SIMULATION
    result = {
        "event": event,
        "provenance": provenance,
        "evidence_channel": channel.value,
        "evaluation_run_id": evaluation_run_id or uuid4().hex,
    }
    if out_dir is not None:
        paths = _stage_trials({event: {"probe.txt": prompt}}, Path(out_dir) / "private", **result)
        result["trial_dir"] = paths[event]
        result["trial_id"] = Path(paths[event]).name.removeprefix("trial_")
    else:
        result["trial_id"] = uuid4().hex
    return {**result, "prompt": prompt}


def _filter_body_nodes(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Strip LaTeX preamble commands and comments so blind probes begin at the actual paper."""
    first_body = 0
    for i, n in enumerate(nodes):
        if n.get("type") in ("abstract", "section", "heading"):
            first_body = i
            break
    out: list[dict[str, Any]] = []
    preamble_prefixes = (
        "\\pdfoutput", "\\documentclass", "\\usepackage", "\\newcommand",
        "\\renewcommand", "\\DeclareMathOperator", "\\newtheorem", "\\makeatletter",
        "\\makeatother", "\\def\\", "\\let\\", "\\setcounter", "\\bibliographystyle",
        "=", "[4]",
    )
    for i, n in enumerate(nodes):
        ntype = str(n.get("type", ""))
        txt = str(n.get("text", "")).strip()
        if not txt or ntype == "comment":
            continue
        if i < first_body:
            if ntype == "other" or txt.startswith(preamble_prefixes):
                continue
        out.append(n)
    return out or nodes


def _clean_probe_text(raw: str) -> str:
    """Render LaTeX prose cleaner for human & blind-reader comprehension (strips TikZ code & layout commands)."""
    s = _TIKZ_STRIP_RE.sub("[Figure Graphic]", raw)
    s = _LAYOUT_CMD_STRIP_RE.sub("", s)
    s = _INLINE_FMT_STRIP_RE.sub(r"\1", s)
    return _MULTI_NL_RE.sub("\n\n", s).strip()


def generate_probe_bundle(
    title: str,
    nodes: list[dict[str, Any]],
    target_node_id: str | None = None,
    out_dir: Path | None = None,
) -> ProbeBundle:
    """Distribute only trial_dirs entries. The legacy inputs/ and private/ archive is moderator-only."""
    body_nodes = _filter_body_nodes(nodes)
    cleaned_texts = [_clean_probe_text(str(n.get("text", ""))) for n in body_nodes]
    full_text = "\n\n".join(t for t in cleaned_texts if t)
    sha = hashlib.sha256(full_text.encode("utf-8")).hexdigest()

    abstract_parts = [t for n, t in zip(body_nodes, cleaned_texts) if n.get("type") == "abstract" and t]
    if not abstract_parts:
        for idx, (n, ct) in enumerate(zip(body_nodes, cleaned_texts)):
            if "abstract" in str(n.get("title", "")).lower() or "abstract" in str(n.get("text", "")).lower()[:30]:
                if ct:
                    abstract_parts.append(ct)
                if idx + 1 < len(body_nodes) and body_nodes[idx + 1].get("type") == "paragraph" and cleaned_texts[idx + 1]:
                    abstract_parts.append(cleaned_texts[idx + 1])
                break

    formula_idx: int | None = None
    if target_node_id:
        for i, n in enumerate(body_nodes):
            if n.get("id") == target_node_id:
                formula_idx = i
                break
    if formula_idx is None:
        # Prefer substantive theorem/proposition or non-trivial display equation (>= 20 chars)
        for preferred_types in (("theorem", "proposition"), ("equation", "lemma")):
            for i, (n, ct) in enumerate(zip(body_nodes, cleaned_texts)):
                if n.get("type") in preferred_types and len(ct) >= 20:
                    formula_idx = i
                    target_node_id = str(n.get("id", f"node_{i}"))
                    break
            if formula_idx is not None:
                break
    if formula_idx is None:
        for i, n in enumerate(body_nodes):
            if n.get("type") in ("equation", "theorem", "proposition", "lemma"):
                formula_idx = i
                target_node_id = str(n.get("id", f"node_{i}"))
                break
    if formula_idx is None and len(body_nodes) >= 3:
        formula_idx = len(body_nodes) // 2
        target_node_id = str(body_nodes[formula_idx].get("id", f"node_{formula_idx}"))

    curiosity_idx: int | None = None
    seen_sec = 0
    for i, n in enumerate(body_nodes):
        if n.get("type") in ("section", "heading"):
            seen_sec += 1
            if seen_sec == 2 and i != formula_idx:
                curiosity_idx = i
                break
    if curiosity_idx is None:
        base_idx = formula_idx if formula_idx is not None else 2
        curiosity_idx = max(1, min(len(body_nodes) - 1, base_idx - 1))

    curiosity_prefix = "\n\n".join(t for t in cleaned_texts[:curiosity_idx] if t)
    # Explicit `is not None` check so formula_idx == 0 never falls back to len // 2!
    cut_formula = formula_idx if formula_idx is not None else max(1, len(body_nodes) // 2)
    formula_prefix = "\n\n".join(t for t in cleaned_texts[:cut_formula] if t)
    target_node = body_nodes[formula_idx] if (formula_idx is not None and formula_idx < len(body_nodes)) else None

    page1_chunks: list[str] = []
    p1_words = 0
    for ct in cleaned_texts:
        if not ct:
            continue
        page1_chunks.append(ct)
        p1_words += len(ct.split())
        if p1_words >= 480:
            break
    page1_approx = "\n\n".join(page1_chunks)

    probes = {
        "P01_30s.txt": (
            f"=== 30-Second First-Impression Blind Probe ===\nTitle: {title}\n\n"
            + ("\n\n".join(abstract_parts) if abstract_parts else page1_approx[:1200])
            + "\n\n[Questions] Close the text and answer: 1) What exact problem is studied? 2) What is the core claim & validity condition? 3) Why is it worth reading further?\n"
        ),
        "P02_page1.txt": (
            f"=== Page-1 Hook Blind Probe ===\nTitle: {title}\n\n{page1_approx}\n\n"
            "[Questions] After reading page 1: 1) What did you initially expect? 2) Which sentence shifted your expectation or raised a question? 3) What evidence do you want to verify next?\n"
        ),
        "P03_curiosity_mask.txt": (
            f"=== Masked Next-Section Probe (truncated before Section 2) ===\nTitle: {title}\n\n{curiosity_prefix}\n\n"
            "[Truncated] What is the #1 question you want answered next? Predict the likely mechanism or obstruction and cite which earlier clue led you there.\n"
        ),
        "P04_formula_mask.txt": (
            f"=== Masked Key Formula/Theorem Probe ===\nTitle: {title}\n\n{formula_prefix}\n\n"
            "[Hidden Formula/Theorem] Without seeing it, write: 1) Which two quantities or tradeoff must the next formula relate? 2) Which variables must appear? 3) Which boundary conditions cannot be dropped?\n"
        ),
        "P05_lunch_retell.txt": (
            f"=== Full Read & 3-Sentence Lunch Retell ===\nTitle: {title}\n\n{full_text}\n\n"
            "[Questions] Close the paper: 1) Explain the core discovery to a colleague at lunch in 3-4 sentences; 2) Name the single most memorable formula, example, or figure; 3) Pose one falsifiable follow-up experiment for the lab.\n"
        ),
        "P06_delayed_recall_HUMAN_ONLY.txt": (
            "=== 48-72h Delayed Recall (STRICTLY HUMAN ONLY — NEVER AI-FILLED) ===\n"
            "Instructions: Ask the same human reader from P05 after 48-72 hours without re-reading:\n"
            "1. What core scientific discovery do you still remember?\n"
            "2. Which validity condition or failure boundary do you still recall?\n"
            "3. What follow-up question would you test?\n"
        ),
        "P07_structural_reconstruction.txt": (
            f"=== Structural Comprehension & Falsification Probe (Anti-Verbosity Bias) ===\nTitle: {title}\n\n{full_text}\n\n"
            "[Questions — answer strictly from the text without guessing]:\n"
            "1) State the minimal generating principle in <= 2 sentences.\n"
            "2) Name ONE exact hypothesis/assumption whose removal invalidates the main claim.\n"
            "3) Which experiment/proof step rules out which competing explanation?\n"
            "4) Name ONE honest limitation or failure regime explicitly acknowledged by the paper.\n"
        ),
    }

    warnings = [
        "仅分发 trial_dirs 中对应的独立目录。inputs 和 private 均为主持人归档，禁止分发。",
        "严禁将同一位读者同时暴露给遮挡题（P03/P04）与全文题（P05），以免答案泄漏。",
        "P06 延迟记忆仅接受真人真实时间间隔记录；任何模型输出必须严格标为 model_simulation，不可计入真人记忆或智力乐趣实测。",
    ]

    private_key = {
        "manuscript_title": title,
        "manuscript_sha256": sha,
        "target_node_id": target_node_id,
        "hidden_target_text": target_node.get("text", "") if target_node else "",
        "hidden_target_type": target_node.get("type", "") if target_node else "",
        "note": "主持人私有答案对照，请勿发放给盲读参与者。",
    }

    bundle = ProbeBundle(
        manuscript_title=title,
        manuscript_sha256=sha,
        created_at=datetime.now(timezone.utc).isoformat(),
        target_node_id=target_node_id,
        probes=probes,
        private_key=private_key,
        warnings=warnings,
    )

    if out_dir is not None:
        out_dir = Path(out_dir)
        inputs_dir = out_dir / "inputs"
        private_dir = out_dir / "private"
        inputs_dir.mkdir(parents=True, exist_ok=True)
        private_dir.mkdir(parents=True, exist_ok=True)
        for fname, content in probes.items():
            (inputs_dir / fname).write_text(content, encoding="utf-8")
        (private_dir / "key.json").write_text(
            json.dumps(private_key, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        # Create separated recording CSVs per evidence channel!
        headers = [
            "item_id", "probe_id", "channel", "reader_id", "version_label",
            "factual_pass", "free_response", "missed_conditions", "misreadings",
            "follow_up_question", "delay_hours", "recorded_at",
        ]
        for ch in ("human_blind_study", "model_simulation", "author_self_check"):
            csv_path = private_dir / f"{ch}.csv"
            if not csv_path.exists():
                with csv_path.open("w", encoding="utf-8", newline="") as f:
                    csv.writer(f).writerow(headers)
        bundle.trial_dirs = _stage_trials(
            {name: {name: text} for name, text in probes.items()}, private_dir, answer_key=private_key,
        )
        # The v7 CLI prints only the moderator archive path. Leave an explicit
        # hand-off there, with the latest dispatch paths and no answer material.
        (out_dir / "README_MODERATOR_ONLY.txt").write_text(
            "仅限主持人。请勿分发本目录、inputs 或 private。每位读者只能获得下列对应的独立试次目录。\n"
            "Moderator only. Never distribute this archive, inputs or private. "
            "Share only the assigned trial directory with each reader.\n\n"
            + "\n".join(f"{name}  {path}" for name, path in bundle.trial_dirs.items()),
            encoding="utf-8",
        )

    return bundle


def pair_blind_versions(
    left_dir: Path,
    right_dir: Path,
    out_dir: Path,
    seed: int = 1729,
) -> dict[str, Any]:
    """Distribute a single A/B item per trial. The judge directory holds moderator scoring sheets."""
    left_dir = Path(left_dir)
    right_dir = Path(right_dir)
    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"拒绝覆盖非空目录: {out_dir}")

    left_files = {p.name: p for p in sorted(left_dir.glob("*.txt"))}
    right_files = {p.name: p for p in sorted(right_dir.glob("*.txt"))}
    if not left_files or set(left_files) != set(right_files):
        raise ValueError("两侧盲评目录必须包含完全一致的非空 .txt 题目文件集合")

    names = sorted(left_files)
    rng = random.Random(seed)
    flips = [i % 2 == 1 for i in range(len(names))]
    rng.shuffle(flips)

    judge_dir = out_dir / "judge"
    private_dir = out_dir / "private"
    judge_dir.mkdir(parents=True, exist_ok=True)
    private_dir.mkdir(parents=True, exist_ok=True)

    mapping: dict[str, dict[str, str]] = {}
    trials: dict[str, dict[str, str]] = {}
    leakage_warnings: list[dict[str, Any]] = []

    for name, flip in zip(names, flips):
        item_id = Path(name).stem
        lt = left_files[name].read_text(encoding="utf-8-sig")
        rt = right_files[name].read_text(encoding="utf-8-sig")
        for side_label, text in (("left", lt), ("right", rt)):
            hits = sorted(set(LEAKAGE_PATTERN.findall(text)))
            if hits:
                leakage_warnings.append({"item_id": item_id, "side": side_label, "tokens": hits})

        a_text, b_text = (rt, lt) if flip else (lt, rt)
        mapping[item_id] = {
            "A": "right" if flip else "left",
            "B": "left" if flip else "right",
        }
        trials[item_id] = {name: (
            f"=== 盲评题目 {item_id} ===\n\n"
            f"--- Version A ---\n{a_text.strip()}\n\n"
            f"--- Version B ---\n{b_text.strip()}\n"
        )}

    (private_dir / "mapping.json").write_text(
        json.dumps(
            {
                "seed": seed,
                "left_source": str(left_dir),
                "right_source": str(right_dir),
                "mapping": mapping,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    scores_csv = judge_dir / "scores.csv"
    with scores_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "item_id", "reader_type", "reader_id",
            "A_factual", "B_factual", "choice",
            "quoted_evidence", "reason", "delay_hours",
        ])
        for name in names:
            w.writerow([Path(name).stem, "", "", "", "", "", "", "", ""])

    return {
        "items": len(names),
        "seed": seed,
        "judge_dir": str(judge_dir),
        "trial_dirs": _stage_trials(trials, private_dir),
        "private_dir": str(private_dir),
        "leakage_warnings": leakage_warnings,
    }


def score_blind_study(review_dir: Path) -> dict[str, Any]:
    """Aggregate blind scores with strict channel separation and factual-error-first rules."""
    review_dir = Path(review_dir)
    mapping_data = json.loads((review_dir / "private" / "mapping.json").read_text(encoding="utf-8"))
    mapping: dict[str, dict[str, str]] = mapping_data["mapping"]
    scores_path = review_dir / "judge" / "scores.csv"

    by_channel: dict[str, dict[str, Any]] = {}
    hard_errors: list[dict[str, Any]] = []
    rated_items: set[str] = set()

    with scores_path.open(encoding="utf-8-sig", newline="") as f:
        for row_num, row in enumerate(csv.DictReader(f), 2):
            item_id = (row.get("item_id") or "").strip()
            rtype = (row.get("reader_type") or "").strip().lower()
            rid = (row.get("reader_id") or "").strip()
            af = (row.get("A_factual") or "").strip().lower()
            bf = (row.get("B_factual") or "").strip().lower()
            choice = (row.get("choice") or "").strip().upper()
            delay = (row.get("delay_hours") or "").strip()

            if not any((rtype, rid, af, bf, choice)):
                continue  # unrated blank row
            if item_id not in mapping:
                hard_errors.append({"row": row_num, "error": f"Unknown item_id: {item_id}"})
                continue
            if rtype not in ("human", "model", "self"):
                hard_errors.append({"row": row_num, "error": f"Invalid reader_type: {rtype}"})
                continue
            if (delay or "p06" in item_id.lower() or "delayed_recall" in item_id.lower()) and rtype != "human":
                hard_errors.append({
                    "row": row_num,
                    "item_id": item_id,
                    "error": "Forbidden: non-human reader cannot submit P06 delayed recall or delayed recall hours.",
                })
                continue
            if af not in ("pass", "fail") or bf not in ("pass", "fail"):
                hard_errors.append({"row": row_num, "error": "A_factual and B_factual must be pass or fail"})
                continue
            if choice not in ("A", "B", "TIE", "NEITHER"):
                hard_errors.append({"row": row_num, "error": f"Invalid choice: {choice}"})
                continue

            # Factual-error-first enforcement!
            if af == "fail" and choice in ("A", "TIE"):
                hard_errors.append({"row": row_num, "item_id": item_id, "error": "Variant A failed factual check and cannot win or tie"})
                continue
            if bf == "fail" and choice in ("B", "TIE"):
                hard_errors.append({"row": row_num, "item_id": item_id, "error": "Variant B failed factual check and cannot win or tie"})
                continue
            if af == "fail" and bf == "fail" and choice != "NEITHER":
                hard_errors.append({"row": row_num, "item_id": item_id, "error": "Both failed factual check; choice must be neither"})
                continue

            rated_items.add(item_id)
            bucket = by_channel.setdefault(
                rtype,
                {
                    "left_wins": 0,
                    "right_wins": 0,
                    "ties": 0,
                    "neither": 0,
                    "left_factual_fails": [],
                    "right_factual_fails": [],
                    "readers": set(),
                    "total_judgments": 0,
                },
            )
            bucket["readers"].add(rid or "anonymous")
            bucket["total_judgments"] += 1

            a_side = mapping[item_id]["A"]
            b_side = mapping[item_id]["B"]
            if af == "fail":
                bucket[f"{a_side}_factual_fails"].append(item_id)
            if bf == "fail":
                bucket[f"{b_side}_factual_fails"].append(item_id)

            if choice == "A":
                bucket[f"{a_side}_wins"] += 1
            elif choice == "B":
                bucket[f"{b_side}_wins"] += 1
            elif choice == "TIE":
                bucket["ties"] += 1
            else:
                bucket["neither"] += 1

    # Convert sets to counts/sorted lists for JSON serialization
    formatted: dict[str, Any] = {}
    for ch, b in by_channel.items():
        formatted[ch] = {
            **{k: v for k, v in b.items() if k != "readers"},
            "unique_readers": sorted(b["readers"]),
            "unique_reader_count": len(b["readers"]),
        }

    return {
        "total_items": len(mapping),
        "rated_items": len(rated_items),
        "unrated_items": len(mapping) - len(rated_items),
        "by_evidence_channel": formatted,
        "hard_rule_violations": hard_errors,
        "note": "不同证据通道（human / model / self）严格分列，严禁混同或把模型模拟充当真人延迟记忆。",
    }


# ---------------------------------------------------------------------------
# Multi-Role, Dual-Model Bidirectional Blind Review (Position-Bias-Proof!)
# ---------------------------------------------------------------------------

BLIND_REVIEWER_ROLES: list[dict[str, str]] = [
    {
        "role_id": "area_chair",
        "role_name_zh": "领域资深审稿人 / AC（数学与科学保真度一票否决）",
        "focus_zh": "严格核查定理、引理、量词、边界条件、证明链与科学诚实性：任何偷换前提、夸大结论、丢失边界或事实漂移立即触发一票否决。",
    },
    {
        "role_id": "cross_field_reader",
        "role_name_zh": "跨领域普通同行读者（好奇心牵引力与记忆点）",
        "focus_zh": "站在普通 AI/理论同行视角评估：开篇是否立刻引发好奇与追问？全文是否一路推着你往下读？读完能否午饭时三句话讲清？",
    },
    {
        "role_id": "hostile_reviewer2",
        "role_name_zh": "严苛挑刺审稿人 #2（反 AI 腔 / 反过度防御 / 抓漏洞）",
        "focus_zh": "专找硬伤：空泛自夸、防御性免责套话、生硬的 AI 润色腔、前后矛盾、重复解释、公式主次不清与图表脱节。",
    },
    {
        "role_id": "exposition_editor",
        "role_name_zh": "顶会叙事与结构主编（全稿上下文连贯性与版面节奏）",
        "focus_zh": "通读全文评估上下文连贯性：引言字数与六槽位分布、节与节之间的悬念交接、术语与类比是否从头贯穿到尾、图文与公式节奏是否浑然一体。",
    },
]

BLIND_DIMENSIONS: list[tuple[str, str]] = [
    ("curiosity_pull", "好奇心悬念与全程牵引力"),
    ("whole_paper_coherence", "全稿上下文连贯性（前后一致）"),
    ("intro_pacing_structure", "引言节奏与结构聚焦度"),
    ("formula_visual_clarity", "公式主次与配图/算例清晰度"),
    ("anti_defense_voice", "去防御性与自然克制学术声线"),
    ("memorability_retell", "午饭三句话记忆点与智力乐趣"),
    ("scientific_fidelity", "科学严谨与数学/边界保真度"),
]


BLIND_DIMENSIONS_EN: dict[str, str] = {
    "curiosity_pull": "Curiosity & Reading Pull",
    "whole_paper_coherence": "Whole-Paper Coherence",
    "intro_pacing_structure": "Introduction Pacing & Focus",
    "formula_visual_clarity": "Formula & Visual Clarity",
    "anti_defense_voice": "Restrained Author Voice",
    "memorability_retell": "3-Sentence Memorability",
    "scientific_fidelity": "Scientific & Math Fidelity",
}

CANONICAL_BLIND_REVIEW_PROMPT_EN = (
    "You are an independent blind reviewer evaluating two anonymized versions (Manuscript X vs Manuscript Y) "
    "of the SAME research paper. Return strict JSON with BOTH absolute soundness AND comparative delta fields:\n"
    "- x_factual_pass / y_factual_pass (strict booleans: does each manuscript contain zero serious mathematical/data errors?)\n"
    "- delta_factual_regression: 'none' | 'X_regressed' | 'Y_regressed' | 'both_regressed' "
    "(did either variant INTRODUCE or AMPLIFY a factual error relative to the other?)\n"
    "- shared_preexisting_errata: list of factual flaws shared identically by BOTH X and Y\n"
    "- overall_winner: 'X' | 'Y' | 'TIE' | 'NEITHER'\n"
    "- dimension_scores: 1.0..10.0 for each of the 7 dimensions ({'X': float, 'Y': float})\n"
    "- rationale: concise justification citing specific equations/tables/sections."
)


def _parse_strict_bool(raw: Any) -> bool:
    """Fail-closed boolean parsing (prevents bool('false') == True!)."""
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)) and raw in (0, 1):
        return bool(raw)
    if isinstance(raw, str):
        s = raw.strip().lower()
        if s in ("true", "1", "pass", "yes"):
            return True
        if s in ("false", "0", "fail", "no", ""):
            return False
    return False


def _strip_identifying_comments(text: str) -> str:
    """Remove HTML/LaTeX comment lines that might leak file paths, dates, or tool names."""
    cleaned_lines = []
    for line in text.splitlines():
        if _TEX_COMMENT_LINE_RE.match(line) and LEAKAGE_PATTERN.search(line):
            continue
        cleaned_lines.append(line)
    return "\n".join(cleaned_lines)


def create_bidirectional_blind_package(
    original_text: str,
    revised_text: str,
    out_dir: Path,
    manuscript_label: str = "Manuscript",
) -> dict[str, Any]:
    """Return standalone trials. Preserve the v6 forward/swapped archive for the moderator only."""
    out_dir = Path(out_dir)
    fwd_dir = out_dir / "forward"
    swp_dir = out_dir / "swapped"
    priv_dir = out_dir / "private"
    for d in (fwd_dir, swp_dir, priv_dir):
        d.mkdir(parents=True, exist_ok=True)

    orig_clean = _strip_identifying_comments(original_text)
    rev_clean = _strip_identifying_comments(revised_text)

    leakage: list[dict[str, Any]] = []
    for side, txt in (("original", orig_clean), ("revised", rev_clean)):
        hits = sorted(set(LEAKAGE_PATTERN.findall(txt)))
        if hits:
            leakage.append({"side": side, "tokens": hits})

    trials = {
        "forward": {"Manuscript_X.tex": orig_clean, "Manuscript_Y.tex": rev_clean},
        "swapped": {"Manuscript_X.tex": rev_clean, "Manuscript_Y.tex": orig_clean},
    }
    for direction, materials in trials.items():
        for name, content in materials.items():
            (out_dir / direction / name).write_bytes(content.encode("utf-8"))

    evaluation_run_id = uuid4().hex
    key = {
        "evaluation_run_id": evaluation_run_id,
        "manuscript_label": manuscript_label,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "original_sha256": hashlib.sha256(orig_clean.encode("utf-8")).hexdigest(),
        "revised_sha256": hashlib.sha256(rev_clean.encode("utf-8")).hexdigest(),
        "original_chars": len(orig_clean),
        "revised_chars": len(rev_clean),
        "directions": {
            "forward": {"X": "original", "Y": "revised"},
            "swapped": {"X": "revised", "Y": "original"},
        },
        "leakage_warnings": leakage,
    }
    paths = _stage_trials(trials, priv_dir, evaluation_run_id=evaluation_run_id)
    key["trial_ids"] = {direction: Path(path).name.removeprefix("trial_") for direction, path in paths.items()}
    key_path = priv_dir / f"blind_key_{evaluation_run_id}.json"
    key_json = json.dumps(key, ensure_ascii=False, indent=2)
    with key_path.open("x", encoding="utf-8") as stream:
        stream.write(key_json)
    # Legacy callers may still read the latest key by its fixed name. Returned
    # packages always reference a run-specific key, even when out_dir is reused.
    (priv_dir / "blind_key.json").write_text(key_json, encoding="utf-8")
    return {
        "out_dir": str(out_dir),
        "evaluation_run_id": evaluation_run_id,
        "trial_ids": key["trial_ids"],
        "trial_dirs": paths,
        "forward_dir": paths["forward"],
        "swapped_dir": paths["swapped"],
        "key_path": str(key_path),
        "leakage_warnings": leakage,
        "original_sha256": key["original_sha256"],
        "revised_sha256": key["revised_sha256"],
    }


def score_bidirectional_blind_panel(
    key_data: dict[str, Any],
    judgments: list[dict[str, Any]],
) -> dict[str, Any]:
    """Unblind and aggregate multi-role dual-model bidirectional blind judgments (v7.1 3-track decoupled).

    Preserves hard absolute factual-error-first vetoes (`bidirectional_counts`), while ALSO
    separating inherited pre-existing errata from edit-introduced regressions (`delta_fidelity_counts`),
    distinguishing `mixed_veto_inconclusive` (`NEITHER <-> revised`) from true `position_flip_inconclusive`
    (`original <-> revised`), computing exact unrounded mean paired deltas, and reading `rationale` /
    `key_rationale_zh` / `rationale_en`.
    """
    import math

    directions = key_data["directions"]
    unblinded: list[dict[str, Any]] = []
    factual_vetoes: list[dict[str, Any]] = []
    validation_warnings: list[str] = []
    seen_keys: set[tuple[str, str, str, str, str]] = set()
    exposures: dict[tuple[str, str, str, str], set[str]] = defaultdict(set)
    shared_errata_notes: list[str] = []

    for idx_j, j in enumerate(judgments):
        d = str(j.get("direction", "")).lower().strip()
        if d not in ("forward", "swapped") or d not in directions:
            validation_warnings.append(f"Row {idx_j}: ignored invalid direction {d!r}")
            continue
        mf = str(j.get("model_family", "unknown"))
        rid = str(j.get("role_id", "unknown"))
        run_id, trial_id = j.get("evaluation_run_id"), j.get("trial_id")
        if any(v is not None and (not isinstance(v, str) or not v.strip()) for v in (run_id, trial_id)):
            validation_warnings.append(f"Row {idx_j}: invalid evaluation_run_id or trial_id")
            continue
        run_id, trial_id = (run_id or "").strip(), (trial_id or "").strip()
        # Rejected rows still identify separate trials. Filtering first could
        # pair two unrelated surviving halves into a fictitious consistent win.
        exposures[(mf, rid, run_id, d)].add(trial_id)
        if (str(j.get("status", "")).strip().lower() == "cached"
                or any(_parse_strict_bool(j.get(k)) for k in ("cached", "cache_hit", "from_cache"))):
            validation_warnings.append(f"Row {idx_j}: ignored cached judgment")
            continue
        ukey = (mf, rid, d, run_id, trial_id)
        if ukey in seen_keys:
            validation_warnings.append(f"Row {idx_j}: duplicate judgment for {ukey}")
            continue
        seen_keys.add(ukey)

        dmap = directions[d]
        x_side = dmap["X"]
        y_side = dmap["Y"]
        # Strict fail-closed boolean parsing (never treats "false" as True!)
        x_pass = _parse_strict_bool(j.get("x_factual_pass"))
        y_pass = _parse_strict_bool(j.get("y_factual_pass"))
        raw_winner = str(j.get("overall_winner", "")).upper().strip()
        if raw_winner not in ("X", "Y", "TIE", "NEITHER"):
            validation_warnings.append(f"Row {idx_j}: unknown overall_winner {raw_winner!r}, coerced to NEITHER")
            raw_winner = "NEITHER"

        # Determine raw (pre-veto) side preference
        if raw_winner == "X":
            raw_side_winner = x_side
        elif raw_winner == "Y":
            raw_side_winner = y_side
        else:
            raw_side_winner = raw_winner

        # Track 1: Strict Absolute Factual-Error-First Veto (preserved for backward compatibility)
        vetoed = False
        if raw_winner == "X" and not x_pass:
            vetoed = True
            resolved_winner = y_side if y_pass else "NEITHER"
        elif raw_winner == "Y" and not y_pass:
            vetoed = True
            resolved_winner = x_side if x_pass else "NEITHER"
        elif raw_winner == "TIE" and (not x_pass or not y_pass):
            vetoed = True
            resolved_winner = x_side if (x_pass and not y_pass) else (y_side if (y_pass and not x_pass) else "NEITHER")
        else:
            resolved_winner = raw_side_winner

        orig_pass = x_pass if x_side == "original" else y_pass
        rev_pass = x_pass if x_side == "revised" else y_pass

        # Track 2: Delta-Fidelity Winner (vetoes ONLY on edit-introduced factual regression,
        # never collapsing a pure fidelity upgrade on an errata-bearing arXiv paper into NEITHER!)
        raw_delta_reg = str(j.get("delta_factual_regression", "")).strip()
        rev_regressed = (
            (raw_delta_reg == "X_regressed" and x_side == "revised")
            or (raw_delta_reg == "Y_regressed" and y_side == "revised")
            or raw_delta_reg == "both_regressed"
            or (orig_pass and not rev_pass)
        )
        orig_regressed = (
            (raw_delta_reg == "X_regressed" and x_side == "original")
            or (raw_delta_reg == "Y_regressed" and y_side == "original")
            or raw_delta_reg == "both_regressed"
            or (rev_pass and not orig_pass)
        )
        if raw_side_winner == "revised" and rev_regressed:
            delta_resolved_winner = "original" if not orig_regressed else "NEITHER"
        elif raw_side_winner == "original" and orig_regressed:
            delta_resolved_winner = "revised" if not rev_regressed else "NEITHER"
        else:
            delta_resolved_winner = raw_side_winner

        for err_note in j.get("shared_preexisting_errata") or []:
            if isinstance(err_note, str) and err_note.strip() and err_note.strip() not in shared_errata_notes:
                shared_errata_notes.append(err_note.strip())

        if not rev_pass or not orig_pass or vetoed:
            factual_vetoes.append({
                "evaluation_run_id": run_id or None,
                "trial_id": trial_id or None,
                "model_family": mf,
                "role_id": rid,
                "direction": d,
                "original_factual_pass": orig_pass,
                "revised_factual_pass": rev_pass,
                "edit_introduced_regression": rev_regressed,
                "note": j.get("factual_issue_note", ""),
            })

        dim_raw = j.get("dimension_scores") or {}
        dim_orig: dict[str, float] = {}
        dim_rev: dict[str, float] = {}
        for dk, _ in BLIND_DIMENSIONS:
            entry = dim_raw.get(dk)
            if isinstance(entry, dict) and entry.get("X") is not None and entry.get("Y") is not None:
                try:
                    xv = float(entry["X"])
                    yv = float(entry["Y"])
                except (TypeError, ValueError):
                    validation_warnings.append(f"Row {idx_j}: non-numeric dimension {dk}")
                    continue
                if not (math.isfinite(xv) and math.isfinite(yv) and 0.0 <= xv <= 10.0 and 0.0 <= yv <= 10.0):
                    validation_warnings.append(f"Row {idx_j}: out-of-range dimension {dk} ({xv}, {yv})")
                    continue
                dim_orig[dk] = xv if x_side == "original" else yv
                dim_rev[dk] = xv if x_side == "revised" else yv

        rationale_txt = str(
            j.get("key_rationale_zh") or j.get("rationale") or j.get("rationale_en") or ""
        ).strip()
        unblinded.append({
            "evaluation_run_id": run_id or None,
            "trial_id": trial_id or None,
            "model_family": mf,
            "role_id": rid,
            "role_name_zh": str(j.get("role_name_zh", rid)),
            "direction": d,
            "raw_winner": raw_winner,
            "raw_side_winner": raw_side_winner,
            "resolved_winner": resolved_winner,
            "delta_resolved_winner": delta_resolved_winner,
            "original_factual_pass": orig_pass,
            "revised_factual_pass": rev_pass,
            "edit_introduced_regression": rev_regressed,
            "factual_veto_triggered": vetoed,
            "scores_original": dim_orig,
            "scores_revised": dim_rev,
            "coherence_assessment_zh": str(j.get("coherence_assessment_zh", "")),
            "curiosity_assessment_zh": str(j.get("curiosity_assessment_zh", "")),
            "key_rationale_zh": rationale_txt,
            "rationale": rationale_txt,
            "remaining_flaws_zh": str(j.get("remaining_flaws_zh") or j.get("factual_issue_note") or ""),
        })

    # A run can identify a pair of separately staged directions. When a run
    # contains repetitions, require a common trial ID to pair them. Never zip
    # unmatched judgments by input order or mix different runs.
    by_pair: dict[tuple[str, str, str, str], dict[str, dict[str, Any]]] = {}
    for u in unblinded:
        group = (u["model_family"], u["role_id"], u["evaluation_run_id"] or "")
        trial = u["trial_id"] or ""
        if u["evaluation_run_id"] and all(len(exposures[(*group, d)]) == 1 for d in ("forward", "swapped")):
            trial = ""
        by_pair.setdefault((*group, trial), {})[u["direction"]] = u

    def _classify_pair(fw: str, sw: str) -> str:
        if fw == "revised" and sw == "revised":
            return "revised_consistent_win"
        if fw == "original" and sw == "original":
            return "original_consistent_win"
        if {fw, sw} == {"revised", "TIE"}:
            return "revised_lean"
        if {fw, sw} == {"original", "TIE"}:
            return "original_lean"
        if fw == "TIE" and sw == "TIE":
            return "tie_consistent"
        if fw == "NEITHER" and sw == "NEITHER":
            return "both_vetoed_neither"
        if "NEITHER" in (fw, sw):
            return "mixed_veto_inconclusive"
        return "position_flip_inconclusive"

    pair_verdicts: list[dict[str, Any]] = []
    counts = {
        "revised_consistent_win": 0,
        "revised_lean": 0,
        "tie_consistent": 0,
        "both_vetoed_neither": 0,
        "mixed_veto_inconclusive": 0,
        "original_lean": 0,
        "original_consistent_win": 0,
        "position_flip_inconclusive": 0,
        "incomplete_pair": 0,
    }
    delta_counts = dict(counts)
    for (mf, rid, run_id, _), d_entries in sorted(by_pair.items()):
        fwd = d_entries.get("forward")
        swp = d_entries.get("swapped")
        if not fwd or not swp:
            status = "incomplete_pair"
            delta_status = "incomplete_pair"
        else:
            status = _classify_pair(fwd["resolved_winner"], swp["resolved_winner"])
            delta_status = _classify_pair(fwd["delta_resolved_winner"], swp["delta_resolved_winner"])
        counts[status] += 1
        delta_counts[delta_status] += 1
        role_lbl = (fwd or swp or {}).get("role_name_zh", rid)
        pair_verdicts.append({
            "evaluation_run_id": run_id or None,
            "trial_id": (fwd or swp)["trial_id"] if not fwd or not swp or fwd["trial_id"] == swp["trial_id"] else None,
            "forward_trial_id": fwd["trial_id"] if fwd else None,
            "swapped_trial_id": swp["trial_id"] if swp else None,
            "model_family": mf,
            "role_id": rid,
            "role_name_zh": role_lbl,
            "forward_winner": fwd["resolved_winner"] if fwd else None,
            "swapped_winner": swp["resolved_winner"] if swp else None,
            "bidirectional_verdict": status,
            "delta_bidirectional_verdict": delta_status,
            "revised_factual_pass_both": bool(fwd and swp and fwd.get("revised_factual_pass", False) and swp.get("revised_factual_pass", False)),
            "summary_zh": (fwd or swp or {}).get("key_rationale_zh", ""),
            "summary_en": (fwd or swp or {}).get("rationale", ""),
            "remaining_flaws_zh": " / ".join(
                dict.fromkeys(x for x in ((fwd or {}).get("remaining_flaws_zh", ""), (swp or {}).get("remaining_flaws_zh", "")) if x)
            ),
        })

    # Dimension averages using exact unrounded mean paired delta before final rounding!
    dimension_summary: list[dict[str, Any]] = []
    for dk, dlabel in BLIND_DIMENSIONS:
        paired = [
            (u["scores_original"][dk], u["scores_revised"][dk])
            for u in unblinded
            if dk in u["scores_original"] and dk in u["scores_revised"]
        ]
        if paired:
            om_raw = sum(o for o, _ in paired) / len(paired)
            rm_raw = sum(r for _, r in paired) / len(paired)
            delta_raw = sum(r - o for o, r in paired) / len(paired)
            dimension_summary.append({
                "dimension": dk,
                "label_en": BLIND_DIMENSIONS_EN.get(dk, dk),
                "label_zh": dlabel,
                "n": len(paired),
                "original_mean": round(om_raw, 2),
                "revised_mean": round(rm_raw, 2),
                "delta": round(delta_raw, 2),
            })

    by_model: dict[str, dict[str, Any]] = {}
    for u in unblinded:
        mb = by_model.setdefault(
            u["model_family"],
            {"total_judgments": 0, "revised_wins": 0, "original_wins": 0, "ties": 0, "neither": 0, "revised_factual_fails": 0},
        )
        mb["total_judgments"] += 1
        if u["resolved_winner"] == "revised":
            mb["revised_wins"] += 1
        elif u["resolved_winner"] == "original":
            mb["original_wins"] += 1
        elif u["resolved_winner"] == "NEITHER":
            mb["neither"] += 1
        else:
            mb["ties"] += 1
        if not u["revised_factual_pass"]:
            mb["revised_factual_fails"] += 1

    for pv in pair_verdicts:
        mb = by_model.setdefault(pv["model_family"], {})
        mb["consistent_revised_pairs"] = mb.get("consistent_revised_pairs", 0) + (
            1 if pv["bidirectional_verdict"] == "revised_consistent_win" else 0
        )
        mb["position_flip_pairs"] = mb.get("position_flip_pairs", 0) + (
            1 if pv["bidirectional_verdict"] == "position_flip_inconclusive" else 0
        )

    return {
        "evidence_channel": EvidenceChannel.MODEL_SIMULATION.value,
        "evidence_disclosure_en": (
            "Multi-role bidirectional blind simulation (model_simulation channel) using position-swapped pairs "
            "and separate absolute-soundness vs. edit-delta factual tracks; does not replace human 48-72h delayed recall."
        ),
        "evidence_disclosure_zh": "本报告属于多角色双模型独立双向盲审（model_simulation 通道），采用正反双序盲评并区分整稿绝对正确性与编辑增量保真；不替代真人 48–72 小时延迟记忆实测。",
        "manuscript_label": key_data.get("manuscript_label", ""),
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "total_blind_judgments": len(unblinded),
        "total_bidirectional_pairs": len(pair_verdicts),
        "bidirectional_counts": counts,
        "delta_fidelity_counts": delta_counts,
        "shared_preexisting_errata": shared_errata_notes,
        "validation_warnings": validation_warnings,
        "by_model": by_model,
        "dimension_summary": dimension_summary,
        "pair_verdicts": pair_verdicts,
        "factual_vetoes": factual_vetoes,
        "individual_judgments": unblinded,
        "leakage_warnings": key_data.get("leakage_warnings", []),
    }


def save_blind_review_report(project_dir: str | Path, report: dict[str, Any]) -> Path:
    out = Path(project_dir) / "artifacts" / "blind" / "bidirectional_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def load_blind_review_report(project_dir: str | Path) -> dict[str, Any] | None:
    p = Path(project_dir) / "artifacts" / "blind" / "bidirectional_report.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


class BlindEvaluator:
    """High-level wrapper for Studio & CLI integration."""

    build_event_reader_probe = staticmethod(build_event_reader_probe)

    @staticmethod
    def rubric() -> list[dict[str, Any]]:
        return ELEVEN_POINT_RUBRIC

    @staticmethod
    def probe(title: str, nodes: list[dict[str, Any]], target_node_id: str | None = None, out_dir: Path | None = None) -> ProbeBundle:
        return generate_probe_bundle(title, nodes, target_node_id, out_dir)

    @staticmethod
    def pair(left_dir: Path, right_dir: Path, out_dir: Path, seed: int = 1729) -> dict[str, Any]:
        return pair_blind_versions(left_dir, right_dir, out_dir, seed)

    @staticmethod
    def score(review_dir: Path) -> dict[str, Any]:
        return score_blind_study(review_dir)

    @staticmethod
    def bidirectional_package(original_text: str, revised_text: str, out_dir: Path, manuscript_label: str = "Manuscript") -> dict[str, Any]:
        return create_bidirectional_blind_package(original_text, revised_text, out_dir, manuscript_label)

    @staticmethod
    def score_bidirectional(key_data: dict[str, Any], judgments: list[dict[str, Any]]) -> dict[str, Any]:
        return score_bidirectional_blind_panel(key_data, judgments)
